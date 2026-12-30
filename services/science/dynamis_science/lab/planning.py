"""Decisions under uncertainty from imported or simulated scenarios: a timetable that keeps every rule, cheap runs corrected by accurate ones, inputs that move together, and what is worth finding out."""
from __future__ import annotations

from itertools import combinations
from math import factorial
from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field
from scipy import optimize, sparse, stats

from .response import Refusal
from .sheets import Ref
from .squad import Request

Label = Annotated[str, Field(min_length=1, max_length=80)]
Count = Annotated[int, Field(ge=0, le=366)]


class Timetable(Request):
    """Choose sessions for several persons over days. Every rule is kept, bad scenarios can weigh more than average ones, and the chosen plan is judged on scenarios that did not help to choose it. Places per day apply per session, shared places across all sessions. Rest separates hard sessions unless complete rest is selected."""
    method: Literal["timetable"] = "timetable"
    session: Ref
    scenario: Ref
    gain: Ref                              # predicted gain of that session, person and day in that scenario
    load: Ref
    caution: Annotated[float, Field(ge=0, le=1)] = .5              # 0 looks at the average scenario, 1 only at the bad ones
    bad_share: Annotated[float, Field(ge=.05, le=.5)] = .2         # the worst share of scenarios that counts as bad
    fewest_per_person: Count = 0
    most_per_person: Count = 7
    hard_sessions: Annotated[list[Label], Field(max_length=20)] = []
    rest_days_after_hard: Count = 1
    complete_rest_after_hard: bool = Field(default=False, strict=True)
    shared_places_per_day: Annotated[int, Field(ge=1, le=1500)] | None = None
    closed_days: Annotated[list[int], Field(max_length=366)] = []
    apart: Annotated[list[Label], Field(max_length=2)] = []        # two sessions never on the same or the next day
    everyone_needs: Annotated[list[Label], Field(max_length=10)] = []
    places_per_day: Annotated[int, Field(ge=1, le=500)] | None = None      # persons that fit in one session on one day
    load_limit: Annotated[float, Field(gt=0)] | None = None        # per person, over all days
    load_limit_7_days: Annotated[float, Field(gt=0)] | None = None
    gains_come_from_a_supported_model: bool = False
    confirmation_flag: Ref | None = None
    scenario_gain_floor: float | None = None
    maximum_shortfall_probability: float | None = Field(default=None, gt=0, lt=1)
    independent_worlds_reviewed: bool = Field(default=False, strict=True)


class Multifidelity(Request):
    """Many cheap runs and a few accurate ones: the average of the accurate model, using the cheap runs only as far as they really follow it."""
    method: Literal["multifidelity"] = "multifidelity"
    cheap: Ref
    accurate: Ref                          # empty where only the cheap model was run
    inputs: Annotated[list[Ref], Field(min_length=1, max_length=8)]
    independent_runs: bool = False
    reference_partition: Ref | None = None
    previous_refinement: Ref | None = None
    oldest_refinement: Ref | None = None
    refinement_factor: float | None = Field(default=None, gt=1, le=100)
    minimum_order: float | None = Field(default=None, gt=0, le=12)
    maximum_order: float | None = Field(default=None, gt=0, le=12)
    physical_quantity: Label | None = None
    coordinate_frame: Label | None = None
    load_protocol: Label | None = None
    coarse_method_revision: Label | None = None
    fine_method_revision: Label | None = None
    reference_uncertainty_bound: float | None = Field(default=None, ge=0)
    discrepancy_limit: float | None = Field(default=None, gt=0)
    coarse_cost_seconds: float | None = Field(default=None, gt=0)
    fine_cost_seconds: float | None = Field(default=None, gt=0)


class InputShares(Request):
    """Which inputs drive the outcome when inputs move together? Shares the explained spread fairly over them (Shapley effects of a linear model)."""
    method: Literal["input_shares"] = "input_shares"
    outcome: Ref
    inputs: Annotated[list[Ref], Field(min_length=2, max_length=9)]
    seed: int = Field(default=1, ge=0, le=2147483647)


class InformationValue(Request):
    """One row per simulated world, one column per option. What is it worth to know everything, or one quantity, before choosing?"""
    method: Literal["information_value"] = "information_value"
    options: Annotated[list[Ref], Field(min_length=2, max_length=8)]
    quantities: Annotated[list[Ref], Field(min_length=1, max_length=8)]
    seed: int = Field(default=1, ge=0, le=2147483647)


# timetable ---------------------------------------------------------------------------------------------

def tail(gains, share):
    """Average of the worst share of scenarios, the last one counted in part."""
    v, k = np.sort(gains), share * len(gains)
    whole = int(np.floor(k + 1e-9))
    return float((v[:whole].sum() + (k - whole) * (v[whole] if whole < len(v) else 0)) / k)


def rules(options, r):
    """Every rule as (name, rows, low, high). Options: person, day, session, load."""
    n, out = len(options), {}
    person, day, session, load = (np.array([o[i] for o in options]) for i in range(4))

    def add(name, pick, low, high, weight=None):
        row = np.where(pick, 1. if weight is None else weight, 0.)
        if np.isfinite(low) or row.clip(0).sum() > high:
            out.setdefault(name, []).append((row, low, high))
    hard = np.isin(session, r.hard_sessions)
    for p in np.unique(person):
        own = person == p
        add("most and fewest sessions per person", own, r.fewest_per_person or -np.inf, r.most_per_person)
        if r.load_limit:
            add("load limit", own, -np.inf, r.load_limit, load)
        for need in r.everyone_needs:
            add("sessions everyone needs", own & (session == need), 1, np.inf)
        # A rolling upper bound is tightest starting at an offered day.
        for d in np.unique(day[own]):
            add("one session a day", own & (day == d), -np.inf, 1)
            if r.hard_sessions and r.rest_days_after_hard:
                if r.complete_rest_after_hard:
                    today = own & hard & (day == d)
                    if today.any():
                        later = own & (day > d) & (day <= d + r.rest_days_after_hard)
                        # At most one session on each later day, or none if hard today.
                        bound = len(np.unique(day[later]))
                        if bound:
                            add("complete rest after hard sessions", today | later, -np.inf, bound,
                                np.where(today, bound, 1))
                else:
                    add("rest after hard sessions", own & hard & (day >= d) & (day <= d + r.rest_days_after_hard), -np.inf, 1)
            if r.load_limit_7_days:
                add("load limit over 7 days", own & (day >= d) & (day < d + 7), -np.inf, r.load_limit_7_days, load)
            if r.apart:
                a, b = r.apart
                for one, other in ((a, b), (b, a)):
                    # an option of one kind today and any option of the other kind today or tomorrow
                    add("sessions kept apart", own & (((session == one) & (day == d)) | ((session == other) & (day == d + 1))), -np.inf, 1)
    if r.closed_days:
        add("closed days", np.isin(day, r.closed_days), -np.inf, 0)
    if r.shared_places_per_day:
        for d in np.unique(day):
            add("shared places per day", day == d, -np.inf, r.shared_places_per_day)
    if r.places_per_day:
        for d in np.unique(day):
            for k in np.unique(session):
                add("places per session", (day == d) & (session == k), -np.inf, r.places_per_day)
    return out, n


def solve(G, keep, r, extra=(), price=None, seconds=15.):
    """Mixed-integer program (HiGHS). Returns the chosen options, or None when no plan keeps the rules."""
    S, n = G.shape
    size = n + 1 + S
    cost = np.zeros(size)
    if price is None:
        cost[:n] = -(1 - r.caution) * G.mean(0)
        cost[n], cost[n + 1:] = -r.caution, r.caution / (r.bad_share * S)
    else:
        cost[:n] = price
    rows = [q for part in keep.values() for q in part] + list(extra)
    parts, low, high = [], [], []
    if rows:
        parts.append(sparse.hstack([sparse.csr_array(np.array([q[0] for q in rows])), sparse.csr_array((len(rows), S + 1))]))
        low += [q[1] for q in rows]
        high += [q[2] for q in rows]
    parts.append(sparse.hstack([sparse.csr_array(G), sparse.csr_array(-np.ones((S, 1))), sparse.eye_array(S)]))       # shortfall below the tail level
    low += [0.] * S
    high += [np.inf] * S
    reach = np.abs(G).sum(1).max() + 1
    out = optimize.milp(cost, integrality=np.r_[np.ones(n), np.zeros(S + 1)], constraints=optimize.LinearConstraint(sparse.vstack(parts).tocsr(), low, high),
                        bounds=optimize.Bounds(np.r_[np.zeros(n), -reach, np.zeros(S)], np.r_[np.ones(n), reach, np.full(S, np.inf)]), options=dict(time_limit=seconds, mip_rel_gap=1e-7))
    if out.status == 2:
        return None
    if out.x is None:
        raise Refusal("No plan was found in the time allowed. Offer fewer options or scenarios.")
    choice = np.rint(out.x[:n])
    if (out.status not in (0, 1) or not np.isfinite(choice).all() or not np.isin(choice, [0,1]).all()
            or np.max(np.abs(choice-out.x[:n])) > 1e-6 or not kept(choice, {"all": rows})):
        raise Refusal("The solver returned no verified feasible integer schedule.")
    return choice.astype(bool), bool(out.status == 0)


def kept(x, keep):
    return all(low - 1e-6 <= row @ x <= high + 1e-6 for part in keep.values() for row, low, high in part)


def risk_upper(failures, count):
    """Exact upper 95% one-sided binomial confidence bound."""
    return 1. if failures == count else float(stats.beta.ppf(.95,failures+1,count-failures))


def timetable(s, r, tick=lambda f: None):
    from .analyse import _done

    if not r.gains_come_from_a_supported_model:
        raise Refusal("Confirm that the gains come from a model that passed its check on later data. A plan cannot be better than its predictions.")
    who = s.person()
    names = [who, s.time, s.category(r.session, 30), s.category(r.scenario, 400), s.number(r.gain), s.number(r.load)]
    if not s.time or s.columns[s.time]["type"] not in ("number", "integer") or len(set(names)) < 6:
        raise Refusal("Say which number column holds the day first, and use each column once.")
    if r.fewest_per_person > r.most_per_person or len(set(r.apart)) == 1:
        raise Refusal("The fewest sessions cannot be more than the most, and two different sessions are needed to keep apart.")
    confirm = None
    flag = r.confirmation_flag
    if any(v is not None for v in (flag,r.scenario_gain_floor,r.maximum_shortfall_probability)) or r.independent_worlds_reviewed:
        if (not r.independent_worlds_reviewed or flag in names or s.columns.get(flag,{}).get("type")!="integer"
                or r.scenario_gain_floor is None or r.maximum_shortfall_probability is None):
            raise Refusal("Use an integer whole-scenario flag, total gain floor, probability limit and reviewed iid worlds together.")
        partition = s.frame.select(pl.col(r.scenario).cast(pl.String),flag).unique()
        if set(partition[flag].to_list())!={0,1} or len(partition)!=partition[r.scenario].n_unique():
            raise Refusal("Assign every whole scenario once to selection (0) or independent confirmation (1).")
        confirm = dict(partition.iter_rows())
    used = s.frame.select(names)
    if used.null_count().sum_horizontal()[0]:
        raise Refusal("Every option needs a person, day, session, scenario, gain and load.")
    used = used.with_columns(pl.col(who, r.session, r.scenario).cast(pl.String), pl.col(r.gain, r.load).cast(pl.Float64))
    if not (used[r.gain].is_finite().all() and used[r.load].is_finite().all() and (used[r.load] >= 0).all()) or (used[s.time] != used[s.time].round()).any():
        raise Refusal("Days must be whole numbers, gains finite, and loads zero or more.")
    if used.is_empty() or not used[s.time].is_finite().all() or (used[s.time].abs() > 2**52).any():
        raise Refusal("Supply finite, exactly distinguishable training days.")
    if r.complete_rest_after_hard and (not r.hard_sessions or not r.rest_days_after_hard):
        raise Refusal("Choose hard session types and a positive rest period.")
    if set(r.closed_days) - set(used[s.time].unique()):
        raise Refusal("Choose closed days from the offered schedule.")
    if used.select(who, s.time, r.session).n_unique() > 1500:
        raise Refusal("At most 1,500 options.")
    known = set(used[r.session].unique())
    if missing := sorted({*r.hard_sessions, *r.apart, *r.everyone_needs} - known):
        raise Refusal(f"No option is called {missing[0]!r}.")
    key = [who, s.time, r.session]
    if set(used[r.scenario].unique()) & set([*key,r.load]):
        raise Refusal("Scenario labels cannot duplicate the person, day, session or load column names.")
    wide = used.pivot(r.scenario, index=[*key, r.load], values=r.gain, aggregate_function="len" if used.select(*key, r.scenario).is_duplicated().any() else None).sort(key)
    worlds = sorted(used[r.scenario].unique())
    if used.select(*key, r.scenario).is_duplicated().any() or wide.select(key).is_duplicated().any() or wide.null_count().sum_horizontal()[0]:
        raise Refusal("Give every option once in every scenario, with the same load in each.")
    G = wide.select(worlds).to_numpy().T
    options = [(str(p), int(d), str(k), float(q)) for p, d, k, q in wide.select(*key, r.load).iter_rows()]
    if len(worlds) < 20 or r.bad_share * (len(worlds) // 2) < 1:
        raise Refusal("At least 20 scenarios are needed, half to choose and half to judge, with at least one bad one in each half.")
    if len(options) > 1500:
        raise Refusal("At most 1,500 options.")
    order = np.random.Generator(np.random.PCG64(0)).permutation(len(worlds))
    choose, judge = G[order[::2]], G[order[1::2]]
    keep, n = rules(options, r)
    if confirm is not None:
        mask = np.array([bool(confirm[w]) for w in worlds])
        choose, judge = G[~mask],G[mask]
        if min(len(choose),len(judge)) < 10 or min(len(choose),len(judge))*r.bad_share < 1:
            raise Refusal("Each partition needs ten or more scenarios and at least one full tail observation.")
        keep["selection gain floor"] = [(world,r.scenario_gain_floor,np.inf) for world in choose]
    best = solve(choose, keep, r)
    if best is None:
        guilty = [name for name in keep if solve(choose, {k: v for k, v in keep.items() if k != name}, r, seconds=5.) is not None]
        raise Refusal("No plan keeps every rule. " + (f"Dropping any one of these would allow one: {', '.join(guilty)}." if guilty else "At least two rules must be relaxed together."))
    tick(.3)
    x, proven = best
    if confirm is not None and (choose @ x < r.scenario_gain_floor).any():
        raise Refusal("The selected schedule fails the strict gain floor at working precision.")
    load = np.array([o[3] for o in options])

    def value(x, worlds):
        total = worlds @ x
        return float(total.mean()), tail(total, r.bad_share)
    aim = lambda v: (1 - r.caution) * v[0] + r.caution * v[1]      # noqa: E731
    # Simple plan: take the best average gain that still fits, one at a time.
    simple, worth = np.zeros(n, bool), choose.mean(0)
    upper = {k: [(row, -np.inf, high) for row, _, high in v] for k, v in keep.items()}
    for i in np.argsort(-worth):
        if worth[i] > 0:
            simple[i] = True
            if not kept(simple, upper):
                simple[i] = False
    plans = [("Chosen plan", x)] + ([("Best average first", simple)] if kept(simple, keep) else [])
    if kept(np.zeros(n), keep):
        plans.append(("Nothing", np.zeros(n, bool)))
    seen, fresh = value(x, choose), value(x, judge)
    rows = [[name, int(v.sum()), float(load @ v), *value(v, choose), *value(v, judge)] for name, v in plans]
    # Trade-off between total load and gain, each point its own optimum.
    lightest = solve(choose, keep, r, price=load, seconds=5.)
    least = float(load @ lightest[0])
    front = []
    for i, cap in enumerate(np.linspace(least, float(load @ x), 6)):
        found = solve(choose, keep, r, extra=[(load, -np.inf, cap + 1e-9)], seconds=5.)
        if found:
            front.append([float(load @ found[0]), int(found[0].sum()), *value(found[0], judge)])
        tick(.35 + .3 * i / 6)
    front = [q for i, q in enumerate(front) if q not in front[:i]]
    # What it would be worth to know the scenario before planning.
    each = []
    for i, world in enumerate(judge[:30]):
        alone = solve(world[None], keep, r.model_copy(update=dict(caution=0.)), seconds=5.)
        each.append(world @ alone[0] - world @ x)
        tick(.65 + .35 * i / 30)
    each = np.array(each)
    unit = s.columns[r.gain]["unit"] or "units"
    gap = judge @ x - judge @ simple if len(plans) > 1 and plans[1][0] == "Best average first" else None
    cautions = ["The plan is only as good as the predicted gains. It is a suggestion to discuss, not a prescription.",
                "Gains of sessions are added up. If one session changes the gain of another, give that as separate options."]
    if confirm is not None:
        cautions[0] = ("The risk check covers one frozen choice under the assumed independent scenario distribution. "
                       "Reusing confirmation for selection invalidates it. Alternatives and load curves are exploratory.")
    if not proven:
        cautions.insert(0, "The search stopped before it could prove that this plan is the best one. It keeps every rule.")
    if fresh[0] < seen[0] - 2 * np.std(judge @ x, ddof=1) / np.sqrt(len(judge)):
        cautions.insert(0, "The plan looks clearly worse on fresh scenarios than on those used to choose it. Use more scenarios.")
    if gap is not None and gap.mean() < 2 * gap.std(ddof=1) / np.sqrt(len(gap)):
        cautions.append("On fresh scenarios the chosen plan is not clearly better on average than simply taking the best average gains.")
    picked = [[*o, float(judge[:, i].mean()), tail(judge[:, i], r.bad_share)] for i, o in enumerate(options) if x[i]]
    worst = f"worst {100 * r.bad_share:.0f}%"
    result = _done(f"{int(x.sum())} sessions keep every rule. On fresh scenarios they give {fresh[0]:.4g} {unit} on average and {fresh[1]:.4g} {unit} in the {worst}.",
                 [_table("Plan", ["Person", "Day", "Session", "Load", f"Average gain ({unit})", f"Gain in its {worst}"], picked),
                  _table("Plans compared", ["Plan", "Sessions", "Load", "Average, choosing", f"{worst.capitalize()}, choosing", "Average, fresh", f"{worst.capitalize()}, fresh"], rows),
                  _table("Load against gain, on fresh scenarios", ["Load", "Sessions", "Average", worst.capitalize()], front),
                  _table("Worth of knowing the scenario first", ["Average", "Low 95%", "High 95%"], [[float(each.mean()), *_span(each)]])],
                 0, cautions, [dict(name="Goal reached while choosing, and on fresh scenarios", rows=[[aim(seen), aim(fresh)]])],
                 proven_optimal=proven, options=n, scenarios=len(worlds), model_version="milp-cvar/1")
    if confirm is not None:
        fresh_totals = judge @ x
        failures = int((fresh_totals < r.scenario_gain_floor).sum())
        upper = risk_upper(failures,len(judge))
        passed = upper <= r.maximum_shortfall_probability
        result.update(model_version="milp-cvar/2",risk_check_passed=passed)
        result["reading"] = (("Confirmation meets the prespecified risk limit. " if passed else
                             "Risk limit not established. Do not use this schedule as a recommendation. ")
                             + f"{failures} of {len(judge)} independent scenarios fell below the gain floor. "
                             + f"One-sided 95% upper probability bound {upper:.3g}.")
        if not x.any():
            result["reading"] = "No sessions selected. The risk check is for doing nothing. " + result["reading"]
        comparisons = []
        for label, plan in plans:
            values = judge @ plan
            delta = fresh_totals-values
            comparisons.append([label,float(values.mean()),float(values.std(ddof=1)/np.sqrt(len(values))),
                                *_span(values),float(delta.mean()),float(delta.std(ddof=1)/np.sqrt(len(delta))),*_span(delta)])
        result["tables"] += [
            _table("Independent confirmation",["Gain floor","Below","Scenarios","Upper probability 95%","Limit"],
                   [[r.scenario_gain_floor,failures,len(judge),upper,r.maximum_shortfall_probability]]),
            _table(f"Confirmation sampling uncertainty ({unit})",
                   ["Plan","Mean","MCSE","Low 95%","High 95%","Chosen minus plan","Paired MCSE","Low paired","High paired"],comparisons),
            _table("Scenario assignments",["Scenario","Partition","Chosen gain","Below floor"],
                   [[w,"Confirmation" if confirm[w] else "Selection",float(v),bool(v<r.scenario_gain_floor)]
                    for w,v in zip(worlds,G @ x)])]
        cautions.append("Mean and paired ranges use approximate t intervals. Tail averages are empirical, without a coverage guarantee.")
    return result


def _table(title, head, rows):
    return dict(title=title, head=head, rows=rows)


def _span(v):
    half = stats.t.ppf(.975, len(v) - 1) * v.std(ddof=1) / np.sqrt(len(v))
    return float(v.mean() - half), float(v.mean() + half)


# cheap and accurate ------------------------------------------------------------------------------------

def multifidelity(s, r, **_):
    from .analyse import _done

    if not r.independent_runs:
        raise Refusal("Confirm that the runs are independent draws of the same inputs, and that the accurate runs were not picked by their result.")
    cheap, accurate, inputs = s.number(r.cheap), s.number(r.accurate), [s.number(c) for c in r.inputs]
    if len({cheap, accurate, *inputs}) < 2 + len(inputs):
        raise Refusal("Use each column once.")
    if s.columns[cheap]["unit"] != s.columns[accurate]["unit"]:
        raise Refusal("Both models need the same unit.")
    if any(v is not None for k,v in r.model_dump().items()
           if k not in {"method","cheap","accurate","inputs","independent_runs"}):
        from .fidelity import split_reference
        return split_reference(s, r)
    used, lost = s.complete(cheap, *inputs)
    data = s.frame.select(cheap, accurate, *inputs).drop_nulls([cheap, *inputs])
    x, y, Z = data[cheap].to_numpy().astype(float), data[accurate].cast(pl.Float64).to_numpy(), data.select(inputs).to_numpy().astype(float)
    both = np.isfinite(y)
    if not (np.isfinite(x).all() and np.isfinite(Z).all()):
        raise Refusal("Runs must be finite.")
    n, N = int(both.sum()), len(x)
    if n < 10 or N < 2 * n:
        raise Refusal(f"At least 10 paired runs and as many cheap runs again are needed; there are {n} of {N}.")
    a, b = x[both], y[both]
    if a.std() <= 0 or b.std() <= 0:
        raise Refusal("Both models must vary.")
    slope = float(np.cov(a, b)[0, 1] / a.var(ddof=1))
    left = b - b.mean() - slope * (a - a.mean())
    s2 = float((left ** 2).sum() / (n - 2))
    if s2 <= 1e-24 * b.var():
        raise Refusal("The cheap model follows the accurate one exactly, so there is no error to judge against.")
    estimate = float(b.mean() + slope * (x.mean() - a.mean()))
    # variance of the regression estimator for a mean with a larger first sample (Cochran 1977, double sampling)
    sxx = ((a - a.mean()) ** 2).sum()
    var = s2 * (1 / n + (x.mean() - a.mean()) ** 2 / sxx) + slope ** 2 * x.var(ddof=1) / N
    half, plain = float(stats.t.ppf(.975, n - 2) * np.sqrt(var)), float(stats.t.ppf(.975, n - 1) * b.std(ddof=1) / np.sqrt(n))
    X = np.column_stack([np.ones(n), a])
    h = np.einsum("ij,ji->i", X, np.linalg.pinv(X))
    loo = left / (1 - h)
    low, high = Z[both].min(0), Z[both].max(0)
    outside = float(((Z < low) | (Z > high)).any(1).mean())
    shape = [stats.spearmanr(np.abs(loo), Z[both][:, j]).pvalue if np.ptp(Z[both][:, j]) > 0 else 1. for j in range(len(inputs))]
    trend = [stats.spearmanr(loo, Z[both][:, j]).pvalue if np.ptp(Z[both][:, j]) > 0 else 1. for j in range(len(inputs))]
    unit = s.columns[accurate]["unit"] or "units"
    r2, saved = float(np.corrcoef(a, b)[0, 1] ** 2), 1 - (half / plain) ** 2
    cautions = ["The answer is about the accurate model, not about real persons.", "The accurate runs must be a random part of all runs."]
    if outside > .05:
        cautions.insert(0, f"{100 * outside:.0f}% of the cheap runs lie outside the inputs where both models were compared. The correction is not checked there.")
    if min([*shape, *trend]) < .01 / (2 * len(inputs)):
        cautions.insert(0, "The gap between the models changes with an input. A constant correction is too simple; compare the models at more inputs.")
    if half >= plain:
        cautions.insert(0, "The cheap runs do not help here. Use the accurate runs alone.")
    return _done(f"Average of the accurate model: {estimate:.4g} {unit}, 95% interval {estimate - half:.4g} to {estimate + half:.4g}, from {n} accurate and {N} cheap runs.",
                 [_table(f"Average of the accurate model ({unit})", ["Method", "Estimate", "Low 95%", "High 95%"],
                         [["Both models", estimate, estimate - half, estimate + half], ["Accurate runs only", float(b.mean()), float(b.mean() - plain), float(b.mean() + plain)],
                          ["Cheap runs only, uncorrected", float(x.mean()), None, None]]),
                  _table("How well the cheap model follows", ["Gain", "Explained, %", f"Left-out error ({unit})", "Average gap", "Uncertainty saved, %"],
                         [[slope, 100 * r2, float(np.sqrt((loo ** 2).mean())), float((b - a).mean()), 100 * saved]]),
                  _table("Inputs compared", ["Input", "Lowest", "Highest"], [[c, float(u), float(v)] for c, u, v in zip(inputs, low, high)])],
                 lost, cautions, outside_share=outside, model_version="control-variate/1")


# inputs that move together -----------------------------------------------------------------------------

def shares(C):
    """Shapley shares of R² from correlation matrices with the outcome last: every order of adding inputs counts equally (Lindeman, Merenda and Gold)."""
    k = C.shape[-1] - 1
    r2 = {(): np.zeros(C.shape[:-2])}
    for size in range(1, k + 1):
        for part in combinations(range(k), size):
            i = list(part)
            c = C[..., i, k]
            r2[part] = (c * np.linalg.solve(C[..., i, :][..., i], c[..., None])[..., 0]).sum(-1)
    out = np.zeros((*C.shape[:-2], k))
    for part, v in r2.items():
        w = factorial(len(part)) * factorial(k - len(part) - 1) / factorial(k) if len(part) < k else 0
        for j in set(range(k)) - set(part):
            out[..., j] += w * (r2[tuple(sorted((*part, j)))] - v)
    return out, r2[tuple(range(k))]


def input_shares(s, r, tick=lambda f: None):
    from .analyse import _done

    names = [s.number(r.outcome), *(s.number(c) for c in r.inputs)]
    if len(set(names)) < len(names):
        raise Refusal("Use each column once.")
    used, lost = s.complete(*names)
    D = used.select(names).to_numpy().astype(float)
    n, k = len(D), len(r.inputs)
    if not np.isfinite(D).all() or n < max(50, 10 * k):
        raise Refusal(f"At least {max(50, 10 * k)} finite runs are needed; there are {n}.")
    y, X = D[:, 0], D[:, 1:]
    if (D.std(0) <= 0).any() or np.linalg.cond(np.corrcoef(X.T)) > 1e8:
        raise Refusal("Every input must vary, and no input may repeat the others.")
    W = np.column_stack([X, y])
    found, r2 = shares(np.corrcoef(W.T))
    r2 = float(r2)
    rng = np.random.Generator(np.random.PCG64(r.seed))
    again = []
    for i in range(500):
        again.append(np.corrcoef(W[rng.integers(0, n, n)].T))
        if i % 25 == 0:
            tick(i / 500)
    boot = shares(np.array(again))[0]
    low, high = np.quantile(boot, [.025, .975], axis=0)
    U = (X - X.mean(0)) / X.std(0)
    more = np.column_stack([np.ones(n), U, *(U[:, i] * U[:, j] for i in range(k) for j in range(i, k))])
    if n > more.shape[1] + 20:
        rss = ((y - more @ np.linalg.lstsq(more, y, rcond=None)[0]) ** 2).sum()
        bent = 1 - rss / (n - more.shape[1]) / (y.var(ddof=1)) - (1 - (1 - r2) * (n - 1) / (n - k - 1))
    else:
        bent = 0.
    alone = [float(np.corrcoef(X[:, j], y)[0, 1] ** 2) for j in range(k)]
    rows = sorted(([c, 100 * float(found[j]), 100 * float(low[j]), 100 * float(high[j]), 100 * alone[j]] for j, c in enumerate(r.inputs)), key=lambda q: -q[1])
    cautions = ["Shares describe these runs. Change the spread of an input and its share changes.", "Inputs that move together share what they explain together. That is a convention, not a cause."]
    if bent > .05:
        cautions.insert(0, f"Curves or joint effects explain another {100 * bent:.0f}% that straight lines miss. These shares are incomplete.")
    return _done(f"{rows[0][0]} accounts for {rows[0][1]:.0f}% of the spread in {r.outcome}. All inputs together explain {100 * r2:.0f}%.",
                 [_table("Share of the spread", ["Input", "Share, %", "Low 95%", "High 95%", "On its own, %"], rows),
                  _table("Total", ["Explained, %", "Not explained, %", "Extra from curves and joint effects, %"], [[100 * r2, 100 * (1 - r2), 100 * float(max(0, bent))]])],
                 lost, cautions, model_version="lmg-shapley/1")


# information -------------------------------------------------------------------------------------------

def basis(x):
    """Cubic spline columns with knots at the 20th to 80th percentiles."""
    u = (x - x.mean()) / x.std()
    knots = np.unique(np.quantile(u, [.2, .4, .6, .8]))
    return np.column_stack([np.ones(len(u)), u, u ** 2, u ** 3, *(np.clip(u - k, 0, None) ** 3 for k in knots)])


def information_value(s, r, tick=lambda f: None):
    from .analyse import _done

    names = [s.number(c) for c in (*r.options, *r.quantities)]
    if len(set(names)) < len(names):
        raise Refusal("Use each column once.")
    if len({s.columns[c]["unit"] for c in r.options}) > 1:
        raise Refusal("Every option needs the same unit.")
    used, lost = s.complete(*names)
    D = used.select(names).to_numpy().astype(float)
    n, k = len(D), len(r.options)
    if n < 500 or not np.isfinite(D).all():
        raise Refusal(f"At least 500 finite worlds are needed; there are {n}.")
    U, Q = D[:, :k], D[:, k:]
    if (Q.std(0) <= 0).any():
        raise Refusal("Every quantity must vary.")
    halves = np.random.Generator(np.random.PCG64(r.seed)).permutation(n) % 10

    def worth(U, Q):
        """Value of knowing all, and each quantity. Choices use curves fitted on other worlds, so noise is not mistaken for value."""
        now = U.mean(0).argmax()
        gain = [U.max(1) - U[:, now]]
        for j in range(Q.shape[1]):
            B, guess = basis(Q[:, j]), np.empty_like(U)
            for h in range(10):
                out = halves == h
                guess[out] = B[out] @ np.linalg.lstsq(B[~out], U[~out], rcond=None)[0]
            gain.append(U[np.arange(n), guess.argmax(1)] - U[:, now])
            tick((j + 1) / Q.shape[1])
        return now, gain
    now, gain = worth(U, Q)
    unit = s.columns[r.options[0]]["unit"] or "units"
    rows = [[name, float(g.mean()), *_span(g)] for name, g in zip(("Everything", *r.quantities), gain)]
    rows[1:] = sorted(rows[1:], key=lambda q: -q[1])
    best = rows[1]
    gap = np.sort(U.mean(0))[-2:]
    close = U[:, now] - np.delete(U, now, 1).T
    unsure = any(d.mean() < 2 * d.std(ddof=1) / np.sqrt(n) for d in close)
    cautions = ["This is the most that perfect knowledge could be worth. A real measurement is worth less.", "It holds for the worlds and options in this sheet only."]
    if unsure:
        cautions.append("The two best options are too close to tell apart with this many worlds. The choice made without information may flip.")
    said = f"Knowing {best[0]} first is worth {best[1]:.3g} {unit}" if best[2] > 0 else "No single quantity is clearly worth finding out first"
    return _done(f"Without more information, choose {r.options[now]}. {said}; knowing everything is worth {rows[0][1]:.3g} {unit}.",
                 [_table(f"Worth of knowing before choosing ({unit})", ["Quantity", "Worth", "Low 95%", "High 95%"], rows),
                  _table(f"Options without more information ({unit})", ["Option", "Average", "Best in, % of worlds"], [[c, float(U[:, j].mean()), float(100 * (U.argmax(1) == j).mean())] for j, c in enumerate(r.options)])],
                 lost, cautions, [dict(name="Lead of the best option over the next", rows=[[float(gap[1] - gap[0])]])], worlds=n, model_version="evppi-crossfit/1")


REQUESTS = Timetable | Multifidelity | InputShares | InformationValue
METHODS = dict(timetable=timetable, multifidelity=multifidelity, input_shares=input_shares, information_value=information_value)
TITLES = dict(timetable="Timetable that keeps every rule", multifidelity="Many cheap runs, few accurate ones", input_shares="What drives the outcome", information_value="What is worth finding out")
