"""Find a plan for a fitted model under limits that a person sets.

For one draw of the model's uncertain numbers the outcome is a straight line in the percentages of a plan. So a linear program finds
the exact best plan, also when the aim is to do well in the worst share of possible worlds (Rockafellar and Uryasev's expected shortfall).
Half of the draws choose the plan and the other half judge it, so that the reported gain is not flattered by the choosing.

The same straight line is the method's limit: it cannot know where more becomes too much. Limits must come from the person who asks,
and no plan may leave the range that the records hold.
"""
from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field, model_validator
from scipy import sparse
from scipy.optimize import linprog

from .analyse import _fmt, table
from .models import Fitted, ModelPlan, Panel, Phase, ProjectModel, _chance, _interval, project
from .response import Limit, Refusal
from .sheets import Ref
from .squad import Request

SHORT = 5       # days: the longest start of a fading range that still counts as short tiredness
VERSION = "search@1.3.0"


class Bound(Request):
    """Limits for one exposure, in percent of what each person usually does."""
    exposure: Ref | None = None        # empty: every exposure
    lowest: Annotated[float, Field(ge=0, le=300)] = 50
    highest: Annotated[float, Field(ge=0, le=300)] = 130
    average_from: Annotated[float, Field(ge=0, le=300)] | None = None        # of the whole period
    average_to: Annotated[float, Field(ge=0, le=300)] | None = None
    step: Annotated[float, Field(gt=0, le=300)] | None = None        # largest change from one phase to the next, and from usual to the first

    @model_validator(mode="after")
    def _order(self):
        if self.lowest > self.highest or (self.average_from is not None and self.average_to is not None and self.average_from > self.average_to):
            raise ValueError("the lowest value is above the highest")
        return self


class Guard(Request):
    """Another model that must not suffer: its expected change on the last day stays between these limits, in its own unit."""
    model: Annotated[str, Field(json_schema_extra=dict(ref="model"))]
    least: float | None = None
    most: float | None = None


class SearchPlans(Request):
    """Find the plan that a fitted model expects most of, under limits that you set. It is a question to the model, not a prescription."""
    model: str
    goal: Literal["higher", "lower"] = "higher"
    phases: Annotated[list[Annotated[int, Field(ge=1, le=120)]], Field(min_length=1, max_length=8)] = [7, 7, 7, 7]       # days of each phase
    limits: Annotated[list[Bound], Field(min_length=1, max_length=4)] = [Bound(average_to=100)]
    worlds: Annotated[float, Field(ge=.05, le=1)] = .2        # plan for this worst share of the worlds that fit the data; 1 plans for the average
    guards: Annotated[list[Guard], Field(max_length=3)] = []
    who: list[str] | None = None
    smallest: Annotated[float, Field(gt=0)] | None = None
    accept_exploratory: bool = False
    no_short_tiredness: bool = False       # the person states it; the plan rests on it
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1


def weights(tau: np.ndarray, lengths: list[int], at: int) -> np.ndarray:
    """draws × phases: how much of a phase is still there on the morning after day ``at``, for one unit per day."""
    edge = np.r_[0, np.cumsum(lengths)]
    out = np.zeros((len(tau), len(lengths)))
    for p in range(len(lengths)):
        first, last = edge[p] + 1, min(edge[p + 1], at)
        if last >= first:       # a geometric series over the days of the phase
            out[:, p] = np.exp(-(at + 1 - last - 1) / tau) - np.exp(-(at + 1 - first) / tau)
    return out


def coefficients(f: Fitted, who: list[int], columns: list[str], lengths: list[int], at: int) -> np.ndarray:
    """draws × (phases × exposures): the change of the group's mean for each phase and exposure that goes up by all of its usual amount."""
    out = np.zeros((len(f.sigma), len(lengths), len(columns)))
    for k, e in enumerate(f.exposures):
        slope = np.mean([(f.beta[:, f.shared_n + k] + f.own[:, i, 2 + k]) * f.cut["usual"][i, k] / f.scale[k] for i in who], 0) * f.cut["within"]
        out[:, :, columns.index(e.column)] += slope[:, None] * weights(f.tau[:, k], lengths, at)
    return out.reshape(len(f.sigma), -1)


def _linear_rows(rows: list, n: int):
    return (sparse.csr_matrix(np.array([r[0] for r in rows]).reshape(-1, n)),
            np.array([r[1] for r in rows]))


def _tail_constraints(A: np.ndarray, share: float, rows: list):
    """Shared LP constraints for x, threshold eta and shortfalls u."""
    m, n = A.shape
    G, h = _linear_rows(rows, n)
    ub = sparse.vstack([
        sparse.hstack([-sparse.csr_matrix(A), np.ones((m, 1)), -sparse.eye(m)]),
        sparse.hstack([G, sparse.csr_matrix((len(h), m + 1))]),
    ], format="csr")
    return ub, np.r_[np.zeros(m), h], np.r_[np.zeros(n), -1., np.full(m, 1 / (share * m))]


def _solution(out, n):
    if out.status == 2:
        return None
    if out.status != 0:
        raise Refusal("The search did not finish. Use fewer phases or simpler limits.")
    return out.x[:n]


def _solve(A: np.ndarray, share: float, rows: list, bounds: list, equal: np.ndarray | None = None) -> np.ndarray | None:
    """Plan (as change from usual) with the highest mean of A x over the worst ``share`` of draws. rows: (coefficients, upper limit)."""
    n, m = A.shape[1], len(A)
    if share >= 1:
        ub, lim = _linear_rows(rows, n)
        c, box = -A.mean(0), bounds
        eq = equal
    else:
        ub, lim, c = _tail_constraints(A, share, rows)
        box = [*bounds, (None, None), *[(0, None)] * m]
        eq = None if equal is None else sparse.hstack([sparse.csr_matrix(equal), sparse.csr_matrix((len(equal), m + 1))])
    out = linprog(c, ub if ub.shape[0] else None, lim if ub.shape[0] else None,
                  eq, None if eq is None else np.zeros(len(equal)), box, method="highs")
    return _solution(out, n)


def shortfall(gain: np.ndarray, share: float) -> float:
    """Mean over exactly the requested lower-tail mass, as in the optimiser."""
    ordered = np.sort(gain)
    mass = min(share, 1) * len(ordered)
    whole = int(mass)
    boundary = (mass - whole) * ordered[whole] if whole < len(ordered) else 0.0
    return float((ordered[:whole].sum() + boundary) / mass)


def _range_problem(A: np.ndarray, share: float, rows: list, bounds: list, floor: float):
    """Prepare both coordinate directions with one objective-floor constraint.

    ``floor`` is in outcome units. The robust branch uses the same empirical
    lower-tail mass as ``_solve`` and ``shortfall``.
    """
    m, n = A.shape
    if share >= 1:
        ub, lim = _linear_rows([*rows, (-A.mean(0), -floor)], n)
        box = bounds
    else:
        ub, lim, cost = _tail_constraints(A, share, rows)
        ub = sparse.vstack([ub, sparse.csr_matrix(cost[None, :])], format="csr")
        lim = np.r_[lim, -floor]
        box = [*bounds, (None, None), *[(0, None)] * m]

    def solve(direction):
        cost = -direction if share >= 1 else np.r_[-direction, 0., np.zeros(m)]
        return _solution(linprog(cost, ub, lim, bounds=box, method="highs"), n)

    return solve


def search(f: Fitted, panel: Panel, body: dict, r: SearchPlans, guards: list = (), tick=lambda s: None) -> dict:
    columns = list(dict.fromkeys(e.column for e in f.exposures))
    if not columns:
        raise Refusal("This model has no exposure, so there is nothing to plan.")
    if not body["usable"]:
        raise Limit("On later dates a simple forecast did better than this model, so a plan made with it would mislead.")
    who = r.who or f.cut["persons"]
    if lost := [w for w in who if w not in f.cut["persons"]]:
        raise Refusal(f"{lost[0]} is not in this model.")
    if lost := [b.exposure for b in r.limits if b.exposure and b.exposure not in columns]:
        raise Refusal(f"{lost[0]} is not an exposure of this model.")
    if len({b.exposure for b in r.limits}) < len(r.limits):
        raise Refusal("Give each exposure one set of limits.")
    # In 30 studies with a short tiredness that the model did not hold, 10 plans were found: 9 claimed a gain, and on average they did harm.
    asked = lambda c: sum(e.column == c for e in f.exposures) > 1 and any(e.column == c and e.fades_from <= SHORT for e in f.exposures)       # noqa: E731  one term cannot hold a gain and a tiredness
    unasked = [c for c in columns if not asked(c)] if len(r.phases) > 1 else []
    if unasked and not r.no_short_tiredness:
        raise Limit(f"The model was never asked whether {' and '.join(unasked)} leaves a short tiredness. If it does, a plan made without it can do harm. Add the same exposure again with a fading time from {SHORT} days or less and fit again, or state that there is none.")
    days, P, C = sum(r.phases), len(r.phases), len(columns)
    if days > 365:
        raise Refusal("The phases together may last a year at most.")
    size, sign, index = np.array(r.phases) / days, 1 if r.goal == "higher" else -1, [f.cut["persons"].index(w) for w in who]
    limit = {c: next((b for b in r.limits if b.exposure == c), next((b for b in r.limits if b.exposure is None), Bound(lowest=100, highest=100))) for c in columns}

    # limits, as (coefficients, upper limit) for the change from usual
    at = lambda p, c: p * C + c       # noqa: E731
    bounds = [((limit[c].lowest - 100) / 100, (limit[c].highest - 100) / 100) for _ in range(P) for c in columns]
    groups: dict[str, list] = {}

    def add(name: str, row: np.ndarray, top: float) -> None:
        groups.setdefault(name, []).append((row, top))

    for j, c in enumerate(columns):
        b, mean = limit[c], np.zeros(P * C)
        mean[[at(p, j) for p in range(P)]] = size
        if b.average_to is not None:
            add(f"the highest average of {c}", mean, (b.average_to - 100) / 100)
        if b.average_from is not None:
            add(f"the lowest average of {c}", -mean, (100 - b.average_from) / 100)
        for p in range(P if b.step is not None else 0):
            row = np.zeros(P * C)
            row[at(p, j)] = 1
            if p:
                row[at(p - 1, j)] = -1
            add(f"the largest step of {c}", row, b.step / 100), add(f"the largest step of {c}", -row, b.step / 100)
    now, ends = panel.end, np.cumsum(r.phases)
    if not r.accept_exploratory:        # the faded exposure of every person stays within what the records hold
        for k, e in enumerate(f.exposures):
            W = [weights(f.tau[:, k], r.phases, int(t)).mean(0) for t in ends]
            for i, w in zip(index, who):
                own = f.cut["events"][k].filter(pl.col("_who") == w)
                usual = f.cut["usual"][i, k]
                base = f.fading(i, k, now + ends + 1., np.r_[own["_t"].to_numpy(), now + np.arange(1, days + 1)], np.r_[own["x"].to_numpy(), np.full(days, usual)]).mean(0) * f.scale[k] / usual
                low, high = (v / 100 - 1 for v in body["support"][str(k)])
                for t in range(P):
                    row = np.zeros(P * C)
                    row[[at(p, columns.index(e.column)) for p in range(P)]] = W[t]
                    add(f"the recorded range of {e.column}", row, max(high, base[t]) - base[t]), add(f"the recorded range of {e.column}", -row, base[t] - min(low, base[t]))
    others = []
    for g, other, _, seen in guards:
        if set(e.column for e in other.exposures) - set(columns):
            raise Refusal(f"{seen['name']} has an exposure that this model does not have.")
        if lost := [w for w in who if w not in other.cut["persons"]]:
            raise Refusal(f"{lost[0]} is not in {seen['name']}.")
        A = coefficients(other, [other.cut["persons"].index(w) for w in who], columns, r.phases, days)
        others.append((g, seen, A))
        if g.most is not None:
            add(f"the limit on {seen['name']}", A.mean(0), g.most)
        if g.least is not None:
            add(f"the limit on {seen['name']}", -A.mean(0), -g.least)
    rows = [q for g in groups.values() for q in g]

    A = sign * coefficients(f, index, columns, r.phases, days)
    draw = np.random.default_rng(r.seed).permutation(len(A))
    choose, check = A[draw[:len(A) // 2]], A[draw[len(A) // 2:]]
    x = _solve(choose, r.worlds, rows, bounds)
    if x is None:
        guilty = [name for name in groups if _solve(choose, 1, [q for n, g in groups.items() if n != name for q in g], bounds) is not None]
        raise Refusal("No plan meets all of these limits." + (f" Without {' or '.join(guilty[:3])} there would be one." if guilty else " Several of them contradict each other."))
    tick(.3)
    same = np.array([[1. if q == at(p, j) else -1. if q == at(0, j) else 0. for q in range(P * C)] for p in range(1, P) for j in range(C)]) if P > 1 else None
    steady = _solve(choose, r.worlds, rows, bounds, same)
    gain = check @ x
    best = shortfall(choose @ x, r.worlds) if r.worlds < 1 else float((choose @ x).mean())

    # how far each phase may move, with the others adapting, before the plan loses something that matters
    loss = r.smallest or max(.1 * abs(best), 1e-9)
    range_solve = _range_problem(choose, r.worlds, rows, bounds, best - loss)
    room = []
    for q in range(P * C):
        c = np.zeros(P * C)
        c[q] = 1
        room.append([100 + 100 * float(v[q]) if v is not None else None for v in (range_solve(-c), range_solve(c))])
        tick(.3 + .2 * (q + 1) / (P * C))

    # what more or less exposure in total would give
    front, spread = [], np.zeros(P * C)
    for j in range(C):
        spread[[at(p, j) for p in range(P)]] = size / C
    free = rows  # the sweep has the same average, guard, step and support limits as the selected plan
    few, most = (_solve(v * spread[None], 1, free, bounds) for v in (-1, 1))
    frontier, best_tail = [], -np.inf
    for total in np.linspace(few @ spread, most @ spread, 7) if few is not None and most is not None and (most - few) @ spread > 1e-6 else []:
        y = _solve(choose, r.worlds, [*free, (spread, total + 1e-9), (-spread, -total + 1e-9)], bounds)
        if y is not None:
            front.append([100 + 100 * float(total), *_interval(sign * check @ y), sign * shortfall(check @ y, r.worlds)])
            # Increasing exposure costs more. Keep only improvements on selection draws.
            tail = shortfall(choose @ y, r.worlds)
            if tail > best_tail + 1e-9:
                frontier.append([*front[-1], *[100 + 100 * float(v) for v in y]])
                best_tail = tail
    tick(.6)

    plan = lambda name, v: ModelPlan(name=name, phases=[Phase(days=d, each={c: float(np.clip(100 + 100 * v[at(p, j)], 0, 300)) for j, c in enumerate(columns)}) for p, d in enumerate(r.phases)])      # noqa: E731
    plans = [plan("As usual", np.zeros(P * C))]
    if steady is not None and P > 1 and min(np.abs(steady - x).max(), np.abs(steady).max()) > .005:
        plans.append(plan("Best steady plan", steady))
    if np.abs(x).max() > .005:
        plans.append(plan("Plan found", x))
    shown = project(f, panel, body, ProjectModel(model=r.model, plans=plans, who=r.who, days=days, smallest=r.smallest, accept_exploratory=r.accept_exploratory, seed=r.seed), lambda s: tick(.6 + .4 * s))

    unit, name = f" {body['unit']}" if body["unit"] else "", panel.r.outcome
    middle, low, high = _interval(sign * gain)
    sure = low > 0 or high < 0
    said = lambda v: ", then ".join(" and ".join(f"{v[at(p, j)] * 100 + 100:.0f}% {c if C > 1 else ''}".strip() for j, c in enumerate(columns)) + f" for {d} days" for p, d in enumerate(r.phases))        # noqa: E731
    lead = "The fitted linear model selected exposure close to usual within these limits." if np.abs(x).max() <= .005 else f"Under the linear model, the selected plan projects {name} {_fmt(abs(middle))}{unit} {'higher' if middle > 0 else 'lower'} than as usual on day {days}, central 95% of model draws {_fmt(low)} to {_fmt(high)}. It is {said(x)}."
    if np.abs(x).max() > .005 and not sure:
        lead = "The selected contrast spans zero in the held-out model draws. " + lead
    timing = None
    if steady is not None and P > 1:
        if np.abs(x - steady).max() > 1e-6:
            timing = _interval(sign * check @ (x - steady))
        if timing is None or abs(timing[0]) < (r.smallest or .1 * abs(middle)):
            lead += " A steady plan does about as well, so the order of the phases hardly matters."
    percent = {c: 100 + 100 * x[[at(p, j) for p in range(P)]] for j, c in enumerate(columns)}
    mean = {c: float(size @ v) for c, v in percent.items()}
    edge = [c for c, b in limit.items() if b.lowest < b.highest and (percent[c].max() > b.highest - .5 or percent[c].min() < b.lowest + .5 or (b.average_to is not None and mean[c] > b.average_to - .5) or (b.average_from is not None and mean[c] < b.average_from + .5))]
    cautions = [f"This plan rests on your statement that {' and '.join(unasked)} leaves no short tiredness. If it does, the plan can do harm."] if unasked else []
    if edge:
        cautions.append(f"The plan goes to the limit you set for {' and '.join(edge)}. The model is a straight line and cannot know where more, or less, becomes too much, so your limit decided this, not the data.")
    if one := [c for j, c in enumerate(columns) if P > 1 and percent[c][-1] > percent[c][0] + 5 and np.ptp(np.sign(np.median(A, 0)[[at(p, j) for p in range(P)]])) == 0]:
        cautions.append(f"This model holds no short tiredness after {' and '.join(one)}, so it always puts most of it last. To let the data show tiredness, add the same exposure again with a short fading time and fit again.")
    cautions += ["Each exposure range varies one phase while the other phases can adapt.",
                 "Half of the draws chose the plan and the other half judged it.", *shown["cautions"]]
    found = [[p + 1, d, c, 100 + 100 * float(x[at(p, j)]), *room[at(p, j)]] for p, d in enumerate(r.phases) for j, c in enumerate(columns)]
    result = [["Against as usual", middle, low, high, _chance(sign * gain > 0)]] + ([["Against the best steady plan", *timing, _chance(sign * check @ (x - steady) > 0)]] if timing else [])
    result += [[f"Mean of the worst {100 * r.worlds:.0f}% of worlds, against as usual", sign * shortfall(gain, r.worlds), None, None, None]] if r.worlds < 1 else []
    tables = [table("The plan found, percent of usual", ["Phase", "Days", "Exposure", "Percent", "Could go down to", "Could go up to"], found), table(f"What it gives on day {days}, {name}{f' ({body["unit"]})' if body['unit'] else ''}", ["Comparison", "Difference", "Low 95%", "High 95%", "Model draws above zero, %"], result)]
    if front:
        tables.append(table("What more or less in total would give", ["Average exposure, % of usual", "Difference", "Low 95%", "High 95%", f"Worst {100 * r.worlds:.0f}% of worlds"], front))
    if others:
        tables.append(table("The other models under this plan", ["Model", "Change", "Low 95%", "High 95%", "Allowed from", "Allowed to"], [[seen["name"], *_interval(B @ x), g.least, g.most] for g, seen, B in others]))
    if frontier:
        tags = [f"Phase {p + 1} {c} (%)" for p in range(P) for c in columns]
        tables.append(table("Sampled Pareto plans by exposure and lower-tail utility",
                            ["Average exposure, %", "Held-out difference", "Low 95%", "High 95%", "Held-out tail", *tags], frontier))
    # No resampling of marginal coefficients. A row is one joint posterior draw.
    sensitivity = [[p + 1, c, *_interval(.01 * sign * check[:, at(p, j)])] for p in range(P) for j, c in enumerate(columns)]
    tables.append(table("Model sensitivity per percentage point, holding other phases fixed",
                        ["Phase", "Exposure", "Change", "Low 95%", "High 95%"], sensitivity))
    cautions.append("These are hypothetical linear model contrasts. Saturation and unmodelled fatigue can reverse the result. The holdout contains model draws, not new observations.")
    cautions.append("Coverage failed with saturation or omitted fatigue. No recommendation, guaranteed gain or calibrated probability follows from this search.")
    return shown | dict(status="EXPLORATORY", reading="Exploratory linear search. " + lead, tables=tables + shown["tables"], cautions=cautions, plan=dict(phases=r.phases, percent={c: v.tolist() for c, v in percent.items()}), gain=[middle, low, high])
