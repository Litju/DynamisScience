"""Model Lab: write a longitudinal model down, fit it, judge it on dates it has not seen, keep every revision, and ask it what if.

Works on any sheet with a subject, a time and an outcome. Training, competition, heat, medication or sleep are all just exposures
that fade. The numbers come from the Julia worker (``workers/src/panel.jl``); this file decides what may be asked and what may be said.
"""
from __future__ import annotations

import io
from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field, model_validator
from scipy import stats

from . import methods
from .analyse import NOT_CAUSAL, _days, _fmt, _normal_p, _serial, table
from .response import Limit, Refusal
from .sheets import Name, Other, Ref, one_protocol, role
from .squad import Request

VERSION = "models@1.1.0"
MIN_PERSONS, MIN_TESTS, DRAWS = 5, 30, 1000
MARGIN = 0.15       # how far outside the recorded exposure a plan may go before it is called exploratory


class Exposure(Request):
    """Something that happens to a person and whose effect fades."""
    column: Ref
    fades_from: Annotated[float, Field(gt=0, le=1000)] = 3      # shortest and longest fading time to consider, in days
    fades_to: Annotated[float, Field(gt=0, le=1000)] = 60
    own_response: bool = True

    @model_validator(mode="after")
    def _order(self):
        if self.fades_to < 1.2 * self.fades_from:
            raise ValueError("give a range of fading times, with the longest clearly above the shortest")
        return self


class FitModel(Request):
    """Fit a model of repeated tests in many persons: own levels, what they were exposed to, and slow drift. It is judged on later dates that it has not seen."""
    sheet: str
    name: Name
    outcome: Ref
    exposures: Annotated[list[Exposure], Field(max_length=3)] = []
    exposure_sheet: Other | None = None      # when exposures are in another sheet with the same subjects
    shared: Annotated[list[Ref], Field(max_length=6)] = []
    trend: bool = False
    drift: bool = True
    hold_out: Annotated[float, Field(ge=.1, le=.5)] = .3       # share of the tests, the latest ones, kept aside for judging
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1


class Phase(Request):
    """Some days at a share of each person's usual exposure."""
    days: Annotated[int, Field(ge=1, le=365)]
    percent: Annotated[float, Field(ge=0, le=300)] = 100
    only: Ref | None = None        # change this exposure and leave the others as usual
    each: dict[Ref, Annotated[float, Field(ge=0, le=300)]] | None = None       # or a percentage for every exposure by name


class ModelPlan(Request):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    phases: Annotated[list[Phase], Field(min_length=1, max_length=12)]


class ProjectModel(Request):
    """What a fitted model expects under different exposure plans, for some or all persons, each compared with the first plan."""
    model: str
    plans: Annotated[list[ModelPlan], Field(min_length=1, max_length=6)]
    who: list[str] | None = None
    days: Annotated[int, Field(ge=1, le=365)] = 28
    smallest: Annotated[float, Field(gt=0)] | None = None
    accept_exploratory: bool = False
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1


class CompareModels(Request):
    """Two revisions of a model: what went in, what changed in the estimates, and how the older one did on tests that came later."""
    older: str
    newer: str


class CheckModel(Request):
    """Whether a model is still current: newer data, newer code, or a newer revision."""
    model: str


# data for a fit --------------------------------------------------------------------------------------

class Panel:
    """Tests and exposures of a sheet in the shape the worker needs. ``until`` leaves out everything later."""

    def __init__(self, tests: tuple, exposures: tuple, r: FitModel):
        frame, columns = tests
        self.who, self.time = role(columns, "subject"), role(columns, "time")
        if not self.who or not self.time:
            raise Refusal("Say which columns hold the subject and the time first.")
        if columns.get(r.outcome, {}).get("type") not in ("number", "integer"):
            raise Refusal(f"{r.outcome} is not a number column.")
        one_protocol(frame, columns, set(r.shared))
        self.r, self.kind = r, columns[self.time]["type"]
        for c in r.shared:
            if c not in columns or c in (r.outcome, self.who, self.time):
                raise Refusal(f"{c} cannot be a shared effect here.")
        used = frame.select(self.who, self.time, r.outcome, *r.shared).drop_nulls([self.who, self.time, r.outcome])
        self.incomplete = len(used) - len(used := used.drop_nulls())
        if not len(used):
            raise Refusal("No row has a subject, a time and an outcome.")
        used = used.with_columns(pl.Series("_t", _days(used, self.time, self.kind)), pl.col(self.who).cast(pl.String).alias("_who"))
        self.repeats = len(used) - len(used := used.group_by("_who", "_t").agg(pl.col(r.outcome).cast(pl.Float64).mean(), pl.col(r.shared).first()).sort("_who", "_t"))
        self.tests, self.columns, self.unit = used, columns, columns[r.outcome]["unit"]
        self.events, self.gaps = [], []
        x, xc = exposures
        xw, xt = role(xc, "subject"), role(xc, "time")
        if r.exposures and (not xw or not xt):
            raise Refusal("The exposure sheet needs a subject and a time column.")
        if r.exposures and (xc[xt]["type"] in ("number", "integer")) != (self.kind in ("number", "integer")):
            raise Refusal("Tests and exposures must use the same kind of time.")
        for e in r.exposures:
            if xc.get(e.column, {}).get("type") not in ("number", "integer") or e.column == r.outcome:
                raise Refusal(f"{e.column} is not a number column that can be an exposure.")
            rows = x.select(xw, xt, e.column).drop_nulls([xw, xt])
            given = rows.drop_nulls()
            if not len(given):
                raise Refusal(f"{e.column} has no values.")
            if (given[e.column] < 0).any():
                raise Refusal(f"{e.column} has negative amounts. An exposure is zero or more.")
            if r.exposure_sheet and len(given) < .8 * len(rows):
                raise Refusal(f"{e.column} is missing in {100 * (1 - len(given) / len(rows)):.0f}% of the rows. A missing amount is not zero, so its effect cannot be estimated.")
            self.gaps.append(len(rows) - len(given))
            self.events.append(pl.DataFrame(dict(_who=given[xw].cast(pl.String), _t=_days(given, xt, xc[xt]["type"]), x=given[e.column].cast(pl.Float64))).group_by("_who", "_t").agg(pl.col("x").sum()).sort("_who", "_t"))
        self.units = [xc[e.column]["unit"] for e in r.exposures]
        self.start = min([used["_t"].min(), *(e["_t"].min() for e in self.events)])
        self.end = max([used["_t"].max(), *(e["_t"].max() for e in self.events)])

    def cut(self, until: float = np.inf, least: int = 3) -> dict:
        """Everything up to a time, as arrays, with what is needed to put results back into units."""
        t = self.tests.filter(pl.col("_t") <= until)
        enough = set(t.group_by("_who").len().filter(pl.col("len") >= least)["_who"])
        usual, begins, kept = [], [], []
        for w in sorted(enough):
            u, b = [], []
            for ev in self.events:
                e = ev.filter((pl.col("_who") == w) & (pl.col("_t") <= until))
                if not len(e) or e["x"].sum() <= 0:
                    break
                b.append(e["_t"].min()), u.append(e["x"].sum() / (min(until, self.end) - e["_t"].min() + 1))
            else:
                kept.append(w), usual.append(u), begins.append(b)
        K, t = len(self.events), t.filter(pl.col("_who").is_in(kept)).sort("_who", "_t")
        if len(kept) < MIN_PERSONS:
            raise Refusal(f"This model needs at least {MIN_PERSONS} persons with {least} or more tests{' and recorded exposure' if K else ''}; there are {len(kept)}. For one person, use the trend method.")
        if len(t) < max(MIN_TESTS, 10 * (1 + K + len(self.r.shared))):
            raise Refusal(f"This model needs at least {max(MIN_TESTS, 10 * (1 + K + len(self.r.shared)))} tests; there are {len(t)}.")
        y = t[self.r.outcome].to_numpy()
        within = np.sqrt(np.mean([np.var(g[self.r.outcome].to_numpy(), ddof=1) for g in t.partition_by("_who")]))
        if within <= 0:
            raise Refusal("The outcome never changes within a person.")
        X, names, coding = [np.ones(len(t))], ["Average level"], []
        for c in self.r.shared:
            if self.columns[c]["type"] in ("number", "integer"):
                v = t[c].to_numpy().astype(float)
                if v.std() == 0:
                    raise Refusal(f"{c} never changes, so its effect cannot be estimated.")
                coding.append((c, "number", float(v.mean()), float(v.std())))
                X.append((v - v.mean()) / v.std())
                names.append(f"{c}, per {_fmt(v.std())} {self.columns[c]['unit'] or ''}".strip())
            else:
                levels = t[c].cast(pl.String).unique().sort().to_list()
                if not 2 <= len(levels) <= 12:
                    raise Refusal(f"{c} must have 2 to 12 different values.")
                coding.append((c, "category", levels, None))
                for v in levels[1:]:
                    X.append((t[c].cast(pl.String) == v).to_numpy().astype(float))
                    names.append(f"{c}: {v} against {levels[0]}")
        if np.linalg.matrix_rank(np.column_stack(X)) < len(X):
            raise Refusal("Some shared effects carry the same information.")
        when = t["_t"].to_numpy()
        middle, span = (when.min() + when.max()) / 2, max(when.max() - when.min(), 1e-9)
        return dict(persons=kept, tests=t, y=y, mean=float(y.mean()), within=float(within), X=np.column_stack(X), names=names, coding=coding, middle=float(middle), span=float(span), until=float(until),
                    usual=np.array(usual, float).reshape(len(kept), K), begins=np.array(begins, float).reshape(len(kept), K), events=[e.filter(pl.col("_who").is_in(kept)) for e in self.events])


def _shared(coding: list, rows: pl.DataFrame) -> np.ndarray:
    X = [np.ones(len(rows))]
    for c, kind, a, b in coding:
        if kind == "number":
            X.append((rows[c].to_numpy().astype(float) - a) / b)
        else:
            if new := set(rows[c].cast(pl.String)) - set(a):
                raise Refusal(f"{c} has the value {sorted(new)[0]!r}, which the model has not seen.")
            X += [(rows[c].cast(pl.String) == v).to_numpy().astype(float) for v in a[1:]]
    return np.column_stack(X)


# fitting ---------------------------------------------------------------------------------------------

class Fitted:
    """Draws of everything uncertain, and the arithmetic that turns them into forecasts."""

    def __init__(self, cut: dict, exposures: list[Exposure], trend: bool, drift: bool, draws: dict):
        self.cut, self.exposures, self.trend, self.drift = cut, exposures, trend, drift
        self.theta, self.beta, self.sigma = draws["theta"], draws["beta"], draws["sigma"]
        self.K = len(exposures)
        self.own = draws["own"].reshape(len(self.sigma), len(cut["persons"]), self.K + 3)      # level, trend, responses, drift at the last test
        self.scale = cut["usual"].mean(0) if self.K else np.zeros(0)
        self.tau = np.exp(self.theta[:, self.theta.shape[1] - self.K:])
        self.last = np.array([g["_t"].max() for g in cut["tests"].partition_by("_who")])
        walk = np.exp(self.theta[:, self.theta.shape[1] - self.K - 1]) if drift else np.zeros(len(self.sigma))
        self.q = walk ** 2 / cut["span"]
        self.shared_n = cut["X"].shape[1]

    def fading(self, i: int, k: int, times: np.ndarray, t: np.ndarray, x: np.ndarray) -> np.ndarray:
        """draws × times: the fading average above usual for one person, from events at ``t`` of size ``x``."""
        tau, usual, begins = self.tau[:, k], self.cut["usual"][i, k], self.cut["begins"][i, k]
        out, S, now, j = np.zeros((len(tau), len(times))), np.zeros(len(tau)), begins, 0
        for a in np.argsort(times, kind="stable"):
            while j < len(t) and t[j] < times[a]:
                S, now, j = S * np.exp(-(t[j] - now) / tau) + x[j], t[j], j + 1
            if times[a] > begins:
                out[:, a] = (np.expm1(1 / tau) * S * np.exp(-(times[a] - now) / tau) + usual * np.expm1(-(times[a] - begins) / tau)) / self.scale[k]
        return out

    def level(self, i: int, times: np.ndarray, X: np.ndarray, events: list[tuple[np.ndarray, np.ndarray]], rng) -> tuple[np.ndarray, np.ndarray]:
        """(draws × times of the underlying level in units, draws × times × exposures of the fading averages)."""
        n, own = self.shared_n, self.own[:, i]
        F = np.stack([self.fading(i, k, times, *events[k]) for k in range(self.K)], 2) if self.K else np.zeros((len(self.sigma), len(times), 0))
        z = (times - self.cut["middle"]) / self.cut["span"]
        out = self.beta[:, :n] @ X.T + own[:, :1] + own[:, 1:2] * z + own[:, -1:]
        if self.trend:
            out += self.beta[:, -1:] * z
        out += np.einsum("dtk,dk->dt", F, self.beta[:, n:n + self.K] + own[:, 2:2 + self.K])
        if self.drift:
            order = np.argsort(times)
            gaps = np.diff(np.maximum(times[order], self.last[i]), prepend=self.last[i])
            steps = rng.standard_normal((len(self.sigma), len(times))) * self.sigma[:, None] * np.sqrt(self.q[:, None] * gaps)
            out[:, order] += np.cumsum(steps, 1)
        return self.cut["mean"] + self.cut["within"] * out, F

    def scatter(self) -> np.ndarray:
        return self.sigma * self.cut["within"]


def fit(cut: dict, exposures: list[Exposure], trend: bool, drift: bool, seed: int, tick=lambda f: None) -> tuple[Fitted, dict, dict]:
    """The worker holds shared effects as: the columns of X, then exposures. A shared trend is one more column of X at the end."""
    K, P, index = len(exposures), len(cut["persons"]), {w: i + 1. for i, w in enumerate(cut["persons"])}
    t = cut["tests"]["_t"].to_numpy()
    z = (t - cut["middle"]) / cut["span"]
    X = np.column_stack([cut["X"], z]) if trend else cut["X"]
    ev = [(np.array([index[w] for w in e["_who"]]), np.full(len(e), k + 1.), e["_t"].to_numpy(), e["x"].to_numpy()) for k, e in enumerate(cut["events"][:K])]
    ev = [np.concatenate(c) for c in zip(*ev)] if ev else [np.zeros(0)] * 4
    order = np.lexsort((ev[2], ev[1], ev[0])) if len(ev[0]) else slice(None)
    numbers = dict(draws=DRAWS, warm=1000, thin=12, span=cut["span"], own_trend=trend, drift=drift)
    arrays = dict(outcome=(cut["y"] - cut["mean"]) / cut["within"], time=t, person=np.array([index[w] for w in cut["tests"]["_who"]]), shared=X, trend=z, event_person=ev[0][order], event_term=ev[1][order], event_time=ev[2][order],
                  event_amount=ev[3][order], usual=cut["usual"][:, :K], begins=cut["begins"][:, :K], fade_low=np.array([e.fades_from for e in exposures], float), fade_high=np.array([e.fades_to for e in exposures], float),
                  scale=cut["usual"][:, :K].mean(0) if K else np.zeros(0), own_response=np.array([e.own_response for e in exposures], float), prior=np.r_[1000., np.full(X.shape[1] - 1 + K, 5.)])
    out, proof = methods.call("panel", numbers, arrays, seed=seed, tick=tick)
    if trend:      # keep one order everywhere: shared columns, exposures, trend
        n = cut["X"].shape[1]
        out["beta"] = np.column_stack([out["beta"][:, :n], out["beta"][:, n + 1:], out["beta"][:, n]])
    return Fitted(cut, exposures, trend, drift, out), out, proof


def crps(draws: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Score of a forecast given as draws (draws × cases); smaller is better, in the unit of the outcome."""
    s, m = np.sort(draws, 0), len(draws)
    return np.abs(draws - y).mean(0) - (s * (2 * np.arange(1, m + 1) - m - 1)[:, None]).sum(0) / (m * m)


def later(f: Fitted, panel: Panel, rng, *, frozen_history=False) -> dict:
    """Forecast every later test of the same persons from what was known at the cut, given the exposure that then happened."""
    draws, y, who, ahead = [], [], [], []
    for i, w in enumerate(f.cut["persons"]):
        rows = panel.tests.filter((pl.col("_who") == w) & (pl.col("_t") > f.cut["until"]))
        if f.cut["coding"]:      # a category the model has never seen cannot be forecast
            for c, kind, levels, _ in f.cut["coding"]:
                rows = rows.filter(pl.col(c).cast(pl.String).is_in(levels)) if kind == "category" else rows
        if not len(rows):
            continue
        times = rows["_t"].to_numpy()
        events = []
        for k, ev in enumerate(panel.events[:f.K]):
            if frozen_history:
                # A kept fit retains its original history. Only subsequent events
                # may come from the newer sheet when scoring that fit.
                old = f.cut["events"][k].filter((pl.col("_who") == w) & (pl.col("_t") <= f.cut["until"]))
                new = ev.filter((pl.col("_who") == w) & (pl.col("_t") > f.cut["until"]))
                events.append((np.concatenate([old["_t"].to_numpy(), new["_t"].to_numpy()]), np.concatenate([old["x"].to_numpy(), new["x"].to_numpy()])))
            else:
                e = ev.filter(pl.col("_who") == w)
                events.append((e["_t"].to_numpy(), e["x"].to_numpy()))
        level, _ = f.level(i, times, _shared(f.cut["coding"], rows), events, rng)
        draws.append(level + rng.standard_normal(level.shape) * f.scatter()[:, None])
        y.append(rows[panel.r.outcome].to_numpy()), who.extend([w] * len(rows)), ahead.append(times - f.last[i])
    if not draws:
        raise Refusal("No person was tested after the date that was set aside.")
    return dict(draws=np.hstack(draws), y=np.concatenate(y), who=np.array(who), ahead=np.concatenate(ahead))


SIMPLE = dict(usual="Own usual level", drifting="Last tests, drifting", trend="Own straight trend")


def judge(panel: Panel, r: FitModel, tick) -> dict:
    """Fit on the earlier dates only, then score the later tests against three simple forecasts of the same data."""
    when = panel.tests["_t"].to_numpy()
    until = float(np.quantile(when, 1 - r.hold_out, method="lower"))
    try:
        cut = panel.cut(until, least=2)
    except Refusal as why:
        return dict(done=False, why=str(why))
    asked = (tuple(e.column for e in r.exposures), r.trend, r.drift, bool(r.shared))
    runs = [("model", r.exposures, r.trend, r.drift)] + [(k, [], k == "trend", k == "drifting") for k in SIMPLE if ((), k == "trend", k == "drifting", bool(r.shared)) != asked]
    found, bare = {}, cut | dict(X=np.ones((len(cut["y"]), 1)), coding=[], names=cut["names"][:1], usual=np.zeros((len(cut["persons"]), 0)), begins=np.zeros((len(cut["persons"]), 0)), events=[])
    for j, (k, ex, trend, drift) in enumerate(runs):
        f, _, _ = fit(cut if k == "model" else bare, ex, trend, drift, r.seed + 7, lambda s, j=j: tick((j + s) / len(runs)))
        found[k] = later(f, panel, np.random.default_rng([r.seed, 70, j]))
    keep = {(w, a) for w, a in zip(found["model"]["who"], found["model"]["ahead"])}
    rows, score = [], {}
    for k, g in found.items():
        on = np.array([(w, a) in keep for w, a in zip(g["who"], g["ahead"])])
        d, y = g["draws"][:, on], g["y"][on]
        c, (l95, l80, h80, h95) = crps(d, y), np.quantile(d, [.025, .1, .9, .975], axis=0)
        score[k] = (c, g["who"][on], g["ahead"][on], (y >= l95) & (y <= h95))
        rows.append([dict(model="This model", **SIMPLE)[k], len(y), float(c.mean()), float(np.abs(np.median(d, 0) - y).mean()), float(100 * ((y >= l80) & (y <= h80)).mean()), float(100 * score[k][3].mean())])
    c, who, ahead, inside = score["model"]
    persons, best = sorted(set(who)), min((k for k in score if k != "model"), key=lambda k: score[k][0].mean(), default=None)
    out = dict(done=True, until=until, persons=len(persons), tests=len(c), table=table("Forecasts of later tests that the fit had not seen", ["Forecast", "Tests", "Error score (CRPS)", "Typical miss", "Inside the 80% range, %", "Inside the 95% range, %"], rows))
    edges = np.unique(np.quantile(ahead, [0, 1 / 3, 2 / 3, 1]))
    if len(edges) == 4:
        third = np.clip(np.searchsorted(edges, ahead, side="left") - 1, 0, 2)
        out["ahead"] = table("By how far ahead", ["Days ahead", "Tests", "Error score (CRPS)", "Inside the 95% range, %"], [[f"{edges[j]:.0f} to {edges[j + 1]:.0f}", int((third == j).sum()), float(c[third == j].mean()), float(100 * inside[third == j].mean())] for j in range(3) if (third == j).any()])
    if best and len(persons) >= 3:      # persons, not tests, are independent
        gap = np.array([(c - score[best][0])[who == w].mean() for w in persons])
        low, high = map(float, stats.t.interval(.95, len(gap) - 1, gap.mean(), gap.std(ddof=1) / np.sqrt(len(gap)))) if gap.std() > 0 else (float(gap.mean()),) * 2
        gain = -100 * float(gap.mean()) / float(np.mean([score[best][0][who == w].mean() for w in persons]))
        verdict = "better" if high < 0 else "worse" if low > 0 else "no clear difference"
        out |= dict(best_simple=SIMPLE[best], gain_percent=gain, difference=[float(gap.mean()), low, high], verdict=verdict)
    return out


def _chance(x: np.ndarray) -> float:
    """Observed fraction of model draws. Neither smoothing nor predictive calibration."""
    return float(100 * x.mean())


def _interval(x: np.ndarray) -> list[float]:
    return [float(v) for v in (np.median(x), *np.quantile(x, [.025, .975]))]


def run(tests: tuple, exposures: tuple, r: FitModel, tick=lambda f: None) -> tuple[dict, dict]:
    """(result, arrays to keep)."""
    if len({(e.column) for e in r.exposures}) < len(r.exposures) and any(a.column == b.column and a.fades_to > b.fades_from and b.fades_to > a.fades_from for i, a in enumerate(r.exposures) for b in r.exposures[:i]):
        raise Refusal("The same exposure may be used twice only with fading times that do not overlap, such as 1 to 7 and 14 to 60 days.")
    panel = Panel(tests, exposures, r)
    cut = panel.cut()
    checked = judge(panel, r, lambda s: tick(.7 * s))
    f, out, proof = fit(cut, r.exposures, r.trend, r.drift, r.seed, lambda s: tick(.7 + .3 * s))
    n, unit = f.shared_n, f" {panel.unit}" if panel.unit else ""
    w, beta = cut["within"], f.beta
    rows = [["Average level", *_interval(cut["mean"] + w * beta[:, 0])]] + [[name, *_interval(w * beta[:, j + 1])] for j, name in enumerate(cut["names"][1:])]
    cautions, weak = [], []
    for k, e in enumerate(r.exposures):
        rows.append([f"{e.column}, 10% above usual for a long time", *_interval(.1 * w * beta[:, n + k])])
        rows.append([f"{e.column}, fading time in days", *_interval(f.tau[:, k])])
        if e.own_response:
            rows.append([f"{e.column}, spread of the response between persons (SD, for 10%)", *_interval(.1 * w * f.sigma * np.exp(f.theta[:, 1 + r.trend + sum(x.own_response for x in r.exposures[:k])]))])
        if beta[:, n + k].std() > .6 * 5 * f.sigma.mean():
            weak.append(e.column)
        shrink = np.log(f.tau[:, k]).std() / (np.log(e.fades_to / e.fades_from) / np.sqrt(12))
        if shrink > .8:
            cautions.append(f"The data say little about how long {e.column} lasts. The range you gave decides most of it.")
        elif min(np.mean(f.tau[:, k] > e.fades_to * .93), 1) > .25:
            cautions.append(f"The fading time of {e.column} pushes against the longest value allowed. Allow longer times and fit again.")
    if weak:
        cautions.append(f"The data say almost nothing about the effect of {' and '.join(weak)}, because it hardly varied.")
    if r.trend:
        rows.append(["Trend over the whole period", *_interval(w * beta[:, -1])])
    rows.append(["Scatter of one test (SD)", *_interval(f.scatter())])
    if r.drift:
        rows.append(["Unexplained drift in 28 days (SD)", *_interval(f.scatter() * np.sqrt(28 * f.q))])
    noise, person = out["noise"], np.array([cut["persons"].index(p) for p in cut["tests"]["_who"]])
    serial, normal = _serial(noise, person), _normal_p(noise)
    rhat, effective = float(out["rhat"].max()), float(out["effective"].min())
    if rhat > 1.05 or effective < 100:
        raise Refusal(f"The calculation did not settle (R-hat {rhat:.2f}, {effective:.0f} independent draws). Use fewer effects, or a narrower range of fading times.")
    if normal is not None and normal < .01:
        cautions.append("Some tests are further off than a normal scatter allows. Look at them; ranges may be too narrow.")
    if panel.incomplete:
        cautions.append(f"{panel.incomplete} tests were left out because a shared effect is missing.")
    if r.exposures:
        cautions.append("Days without a recorded exposure count as zero exposure.")
    if left := sorted(set(panel.tests["_who"]) - set(cut["persons"])):
        cautions.append(f"Left out, because they have fewer than 3 tests or no exposure: {', '.join(left[:10])}{f' and {len(left) - 10} more' if len(left) > 10 else ''}.")
    support = {}
    for k, e in enumerate(r.exposures):      # what the persons really went through, as fading averages in percent of usual
        seen = [np.median(f.fading(i, k, g["_t"].to_numpy(), *(x := cut["events"][k].filter(pl.col("_who") == p))["_t", "x"].to_numpy().T), 0) * f.scale[k] / cut["usual"][i, k] for i, (p, g) in enumerate(zip(cut["persons"], cut["tests"].partition_by("_who")))]
        support[str(k)] = [float(100 + 100 * min(map(np.min, seen))), float(100 + 100 * max(map(np.max, seen)))]
    people = [[p, len(g), *_interval(cut["mean"] + w * (beta[:, 0] + f.own[:, i, 0]))] + [v for k in range(f.K) for v in _interval(.1 * w * (beta[:, n + k] + f.own[:, i, 2 + k]) * cut["usual"][i, k] / f.scale[k])] for i, (p, g) in enumerate(zip(cut["persons"], cut["tests"].partition_by("_who")))]
    head = ["Person", "Tests", "Own level", "Low 95%", "High 95%"] + [h for e in r.exposures for h in (f"{e.column}: effect of 10% more", "low 95%", "high 95%")]
    if not checked["done"]:
        said = f"It could not be judged on later dates: {checked['why']}"
    elif "verdict" not in checked:
        said = "There was no simpler forecast to compare it with."
    else:
        said = {"better": f"On {checked['tests']} later tests it forecasts {checked['gain_percent']:.0f}% better than the best simple forecast.",
                "worse": f"On {checked['tests']} later tests a simple forecast is better ({checked['best_simple'].lower()}). Do not use this model to plan.",
                "no clear difference": f"On {checked['tests']} later tests its error is {abs(checked['gain_percent']):.0f}% {'smaller' if checked['gain_percent'] > 0 else 'larger'} than that of the best simple forecast ({checked['best_simple'].lower()}), which may be chance."}[checked["verdict"]]
    if r.exposures:
        e, v = r.exposures[0], rows[len(cut["names"])]
        sure = v[2] > 0 or v[3] < 0
        lead = f"With 10% more {e.column} for a long time, {r.outcome} goes with {_fmt(abs(v[1]))}{unit} {'more' if v[1] > 0 else 'less'}, 95% range {_fmt(v[2])} to {_fmt(v[3])}." if sure else f"No clear effect of {e.column} on {r.outcome}: 10% more goes with {_fmt(v[2])} to {_fmt(v[3])}{unit}."
    else:
        lead = f"{r.outcome} is described by each person's own level{', a trend' if r.trend else ''}{' and slow drift' if r.drift else ''}; one test scatters by {_fmt(rows[-2 if r.drift else -1][1])}{unit}."
    body = dict(reading=f"{lead} {said}", tables=[table(f"Estimates for {r.outcome}{f' ({panel.unit})' if panel.unit else ''}", ["Quantity", "Estimate", "Low 95%", "High 95%"], rows)] + [checked[k] for k in ("table", "ahead") if k in checked] + [table("Each person", head, people)],
                evaluation={k: v for k, v in checked.items() if k not in ("table", "ahead")}, checks=[dict(name="Agreement of four chains (R-hat, should be under 1.05)", rows=[[rhat]]), dict(name="Independent draws, lowest", rows=[[effective]]),
                dict(name="Left-over link between neighbouring tests", rows=[[serial]]), dict(name="Normal scatter (Shapiro-Wilk p)", rows=[[normal]])], cautions=[*cautions, NOT_CAUSAL], left_out=panel.incomplete, persons=cut["persons"],
                unit=panel.unit, exposure_units=panel.units, support=support, until=float(panel.end), time=dict(kind=panel.kind, first=float(panel.start)), usable=not checked["done"] or checked.get("verdict") != "worse", worker=proof)
    return body, dict(theta=out["theta"], beta=f.beta, sigma=out["sigma"], own=out["own"])


# asking a kept model ---------------------------------------------------------------------------------

def daily(phases: list[Phase], days: int, columns: list[str]) -> np.ndarray:
    """exposures × days: the share of usual on each day. After the last phase everything is as usual."""
    out, at = np.ones((len(columns), days)), 0
    for p in phases:
        if p.only and set(p.each or {}) - {p.only}:
            raise Refusal("The phase changes only one exposure but supplies percentages for others.")
        if lost := {*([p.only] if p.only else []), *(p.each or {})} - set(columns):
            raise Refusal(f"{min(lost)} is not an exposure of this model.")
        for k, c in enumerate(columns):
            if p.only in (None, c):
                out[k, at:at + p.days] = (p.each or {}).get(c, p.percent) / 100
        at += p.days
    if at > days:
        raise Refusal(f"The phases last {at} days, but the question is about {days}.")
    return out


def drivers(f: Fitted, gap: np.ndarray) -> list[list]:
    """What the uncertainty of a difference comes from: the share that would go if one unknown were known (first-order, by equal groups of draws)."""
    unknown = {}
    for k, e in enumerate(f.exposures):
        many = sum(x.column == e.column for x in f.exposures) > 1
        name = f"{e.column}{f' ({e.fades_from:g} to {e.fades_to:g} days)' if many else ''}"
        unknown[f"Size of the shared effect of {name}"], unknown[f"How fast {name} fades"] = f.beta[:, f.shared_n + k], f.tau[:, k]
    groups, whole, n = 20, gap.var(), len(gap)
    if whole <= 0:
        return []
    out = []
    for name, x in unknown.items():
        parts = [gap[g] for g in np.array_split(np.argsort(x), groups)]
        raw = sum(len(p) * (p.mean() - gap.mean()) ** 2 for p in parts) / n / whole
        out.append([name, float(100 * np.clip((raw - (groups - 1) / n) / (1 - (groups - 1) / n), 0, 1))])       # less what groups of pure chance would show
    return sorted(out, key=lambda q: -q[1])


def project(f: Fitted, panel: Panel, body: dict, r: ProjectModel, tick=lambda s: None) -> dict:
    columns = [e.column for e in f.exposures]
    if not columns:
        raise Refusal("This model has no exposure, so plans would all give the same answer.")
    if not body["usable"]:
        raise Limit("On later dates a simple forecast did better than this model, so plans made with it would mislead.")
    who = r.who or f.cut["persons"]
    if lost := [w for w in who if w not in f.cut["persons"]]:
        raise Refusal(f"{lost[0]} is not in this model.")
    if len({p.name for p in r.plans}) < len(r.plans):
        raise Refusal("Give every plan its own name.")
    shares = [daily(p.phases, r.days, columns) for p in r.plans]
    now, days = panel.end, np.arange(1, r.days + 1)
    times = now + days + 1.      # the morning after
    level = np.zeros((len(r.plans), len(who), len(f.sigma), r.days))
    outside = []
    for a, w in enumerate(who):
        i = f.cut["persons"].index(w)
        rows = panel.tests.filter(pl.col("_who") == w).tail(1)
        X = np.repeat(_shared(f.cut["coding"], rows), r.days, 0)
        for j, share in enumerate(shares):
            events = [(np.r_[(e := f.cut["events"][k].filter(pl.col("_who") == w))["_t"].to_numpy(), now + days], np.r_[e["x"].to_numpy(), share[k] * f.cut["usual"][i, k]]) for k in range(f.K)]
            level[j, a], F = f.level(i, times, X, events, np.random.default_rng([r.seed, i]))      # the same luck for every plan
            for k in range(f.K):
                seen, got = body["support"][str(k)], 100 + 100 * np.median(F[:, :, k], 0) * f.scale[k] / f.cut["usual"][i, k]
                room = MARGIN * 100
                if got.min() < seen[0] - room or got.max() > seen[1] + room:
                    outside.append(f"“{r.plans[j].name}” takes {w} to {got.min() if got.min() < seen[0] - room else got.max():.0f}% of usual {columns[k]}; the records hold {seen[0]:.0f} to {seen[1]:.0f}%.")
        tick((a + 1) / len(who))
    if outside and not r.accept_exploratory:
        raise Limit(outside[0] + (f" {len(outside) - 1} more like this." if len(outside) > 1 else ""))
    group, unit = level.mean(1), f" {body['unit']}" if body["unit"] else ""
    curves = [dict(plan=p.name, share=(100 * shares[j]).tolist(), middle=np.median(group[j], 0).tolist(), low=np.quantile(group[j], .025, 0).tolist(), high=np.quantile(group[j], .975, 0).tolist()) for j, p in enumerate(r.plans)]
    end, rows, people = level[:, :, :, -1], [], []
    for j, p in enumerate(r.plans[1:], 1):
        gap = end[j].mean(0) - end[0].mean(0)
        rows.append([p.name, *_interval(gap), _chance(gap > 0)] + ([_chance(gap > r.smallest), _chance(gap < -r.smallest)] if r.smallest else []))
        people += [[w, p.name, *_interval(end[j, a] - end[0, a]), _chance(end[j, a] > end[0, a])] for a, w in enumerate(who)]
    first, outcome = r.plans[0].name, f"{panel.r.outcome}{f' ({panel.unit})' if panel.unit else ''}"
    tables = [table(f"Average {outcome} on day {r.days}", ["Plan", "Expected", "Low 95%", "High 95%"], [[p.name, *_interval(end[j].mean(0))] for j, p in enumerate(r.plans)])]
    if rows:
        tables = [table(f"Difference from “{first}” on day {r.days}, {outcome}", ["Plan", "Difference", "Low 95%", "High 95%", "Model draws above zero, %"] + (["Draws above the threshold, %", "Draws below the negative threshold, %"] if r.smallest else []), rows), *tables,
                  table(f"Each person: difference from “{first}”", ["Person", "Plan", "Difference", "Low 95%", "High 95%", "Model draws above zero, %"], people)]
        top = max(rows, key=lambda q: abs(q[1]))
        j = 1 + rows.index(top)
        if share := drivers(f, end[j].mean(0) - end[0].mean(0)):
            tables.insert(2, table(f"What the uncertainty about “{top[0]}” comes from", ["Unknown", "Share, %"], share))
        reading = ("" if top[2] > 0 or top[3] < 0 else "The plans cannot be told apart. ") + f"After {r.days} days under “{top[0]}”, {panel.r.outcome} is expected {_fmt(abs(top[1]))}{unit} {'higher' if top[1] > 0 else 'lower'} than under “{first}”, 95% range {_fmt(top[2])} to {_fmt(top[3])}."
    else:
        q = tables[0]["rows"][0]
        reading = f"After {r.days} days under “{first}”, {panel.r.outcome} is expected at {_fmt(q[1])}{unit} on average, 95% range {_fmt(q[2])} to {_fmt(q[3])}."
    cautions = (["Exploratory: " + o for o in outside[:3]] + ([f"{len(outside) - 3} more plans go beyond the records."] if len(outside) > 3 else [])) + (["The range for one person is less certain than it looks: in studies with a known truth it held it in 82 to 100 of 100 persons, not always 95."] if len(who) else []) + (["The model is a straight line. If the effect levels off, it is wrong for plans far from usual, and data like these are too few to show that."] if columns else []) + ["This is what the model expects if the link between exposure and outcome holds. " + NOT_CAUSAL, "It describes the underlying level. One test scatters around it. It is not a prescription or a medical decision."]
    cautions.append("Percentages count fitted model draws only. Even 0% or 100% cannot establish the probability of a future outcome.")
    return dict(reading=reading, tables=tables, cautions=cautions, checks=[], left_out=0, days=days.tolist(), curves=curves, persons=who, unit=body["unit"], exposures=columns, outcome=panel.r.outcome, status="EXPLORATORY" if outside else "MODELLED", figure=dict(kind="plans"))


def compare(old: dict, new: dict, tested: dict | None, late: int = 0) -> dict:
    """What changed between two revisions, in words and numbers."""
    a, b = old["request"], new["request"]
    words = [f"{k.replace('_', ' ')} was changed" for k in a if k not in ("sheet", "exposure_sheet", "name") and a[k] != b.get(k)]
    if a["sheet"] != b["sheet"] or a.get("exposure_sheet") != b.get("exposure_sheet"):
        words.append("the data are a different revision")
    if old["environment"]["code"] != new["environment"]["code"] or old["worker"]["script"] != new["worker"]["script"]:
        words.append("the program is a different version")
    if came := sorted(set(new["persons"]) - set(old["persons"])):
        words.append(f"{len(came)} persons were added ({', '.join(came[:5])})")
    if went := sorted(set(old["persons"]) - set(new["persons"])):
        words.append(f"{len(went)} persons are gone ({', '.join(went[:5])})")
    if late:
        words.append(f"{late} tests were added to the time the older one had already used")
    before, rows = {r[0]: r for r in old["tables"][0]["rows"]}, []
    for q in new["tables"][0]["rows"]:
        if p := before.get(q[0]):
            half = np.hypot(p[3] - p[2], q[3] - q[2]) / 2
            rows.append([q[0], *p[1:], *q[1:], q[1] - p[1], bool(half > 0 and abs(q[1] - p[1]) > half)])
    moved = [r[0] for r in rows if r[-1]]
    reading = f"{'; '.join(words).capitalize() if words else 'Nothing that goes in was changed'}. " + (f"Clearly moved: {', '.join(moved)}." if moved else "No estimate moved by more than its own uncertainty.")
    tables = [table("Estimates, older and newer", ["Quantity", "Older", "Low 95%", "High 95%", "Newer", "low 95%", "high 95%", "Change", "More than the uncertainty"], rows)]
    if tested:
        reading += f" The older one forecast {tested['tests']} tests that came later: {tested['inside']:.0f}% fell inside its 95% range."
        if tested.get("exposure_changes"):
            reading += f" {tested['exposure_changes']} historical exposure entries differ; scoring kept the older history and used newer records only after its cutoff."
        tables.append(table("The older model on tests that came later", ["Tests", "Persons", "Error score (CRPS)", "Typical miss", "Inside the 95% range, %"], [[tested[k] for k in ("tests", "persons", "score", "miss", "inside")]]))
    return dict(reading=reading, tables=tables, cautions=["Neither revision replaces the other. Both stay in the workspace."], checks=[], left_out=0)


def tested(f: Fitted, panel: Panel, until: float) -> dict | None:
    """How a kept model did on tests that were made after its data ended. Nothing is fitted again."""
    try:
        found = later(Fitted(f.cut | dict(until=until), f.exposures, f.trend, f.drift, dict(theta=f.theta, beta=f.beta, sigma=f.sigma, own=f.own)), panel, np.random.default_rng(5), frozen_history=True)
    except Refusal:
        return None
    d, y = found["draws"], found["y"]
    low, high = np.quantile(d, [.025, .975], axis=0)
    changes = 0
    for old, new in zip(f.cut["events"], panel.events):
        def history(e):
            return {(w, t): x for w, t, x in e.filter(pl.col("_who").is_in(f.cut["persons"]) & (pl.col("_t") <= until)).select("_who", "_t", "x").iter_rows()}
        a, b = history(old), history(new)
        changes += sum(a.get(k) != b.get(k) for k in a.keys() | b.keys())
    return dict(tests=len(y), persons=len(set(found["who"])), score=float(crps(d, y).mean()), miss=float(np.abs(np.median(d, 0) - y).mean()), inside=float(100 * ((y >= low) & (y <= high)).mean()), exposure_changes=changes)


def pack(arrays: dict) -> bytes:
    out = io.BytesIO()
    np.savez_compressed(out, **arrays)
    return out.getvalue()


def unpack(raw: bytes) -> dict:
    with np.load(io.BytesIO(raw), allow_pickle=False) as f:
        return {k: f[k] for k in f.files}
