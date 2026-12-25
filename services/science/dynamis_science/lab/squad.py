"""Scenarios for any set of athletes: whole squads, positions, roles, body-mass bands or hand-picked players.

Each athlete keeps their own model, optionally informed by a squad model (``pool``). A group result is
about *these* athletes, not about, say, forwards in general. An athlete with no training signal of their
own and no squad model still gets a forecast from their tests, but never a training effect.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from . import simulate
from .response import Refusal

MAX_DAYS = 84
STALE_DAYS = 14      # an athlete whose records end this much earlier than the squad's is not compared
Share = Annotated[float, Field(ge=0, le=1)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Who(Request):
    """Everyone who matches all conditions. Empty means the whole squad."""
    athletes: list[str] = []
    where: dict[str, list[str] | tuple[float, float]] = {}   # roster column -> values, or an inclusive number range


class PlanSpec(Request):
    """A plan relative to each athlete's own last four weeks, so one description fits many athletes."""
    volume: Annotated[float, Field(ge=0, le=5)] = 1.0
    taper_days: Annotated[int, Field(ge=0, le=42)] = 0
    taper_cut: Share = 0.0
    adherence: Share = 1.0
    matches: list[date] = []                 # each replaces that day's training
    minutes: float | str = 90.0              # per match, or the roster column that holds each athlete's minutes
    match_rpe: Annotated[float, Field(ge=0, le=10)] = 7.0
    rest_after: Annotated[int, Field(ge=0, le=3)] = 0   # days without training after each match
    days: dict[date, Annotated[float, Field(ge=0, le=5)]] = {}   # single days scaled last, for example {"2026-08-04": 0.5}


class Rule(Request):
    who: Who
    plan: PlanSpec


class SquadScenario(Request):
    """A default plan and exceptions; the first rule that matches an athlete applies."""
    name: Annotated[str, Field(min_length=1, max_length=60)]
    plan: PlanSpec = PlanSpec()
    rules: list[Rule] = []


class SquadSimulate(Request):
    """Compare plans across a squad on one date, for each athlete and for each group."""
    twins: Annotated[list[str], Field(min_length=1, max_length=200)]
    pools: list[str] = []    # squad models to use for these athletes
    scenarios: Annotated[list[SquadScenario], Field(min_length=2, max_length=6)]
    reference: str
    on: date
    who: Who = Who()
    group_by: str | None = None
    bands: list[float] | None = None
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1
    accept_exploratory: bool = False


class Rank(Request):
    """Compare athletes with each other on one date, under a plan, on one or several outcomes."""
    twins: Annotated[list[str], Field(min_length=2, max_length=600)]
    pools: list[str] = []
    on: date
    who: Who = Who()
    plan: SquadScenario = SquadScenario(name="As the last four weeks")
    top: Annotated[int, Field(ge=1, le=50)] = 1
    scale: Literal["own", "units", "mass"] = "own"   # "own" is percent above each athlete's own mean test
    margin: Annotated[float, Field(ge=0, le=50)] = 5.0   # no longer used; kept so that saved requests can still be replayed
    exponent: Annotated[float, Field(ge=0, le=1)] = 0.67
    weights: dict[str, Annotated[float, Field(ge=0)]] = {}   # outcome -> weight, only when several are compared
    group_by: str | None = None
    bands: list[float] | None = None
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1
    accept_exploratory: bool = False


class Forecast(Request):
    """Expected level of chosen athletes on every day of one plan, against their own usual level."""
    twins: Annotated[list[str], Field(min_length=1, max_length=200)]
    pools: list[str] = []
    on: date
    who: Who = Who()
    plan: SquadScenario = SquadScenario(name="As the last four weeks")
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1
    accept_exploratory: bool = False


class Factor(Request):
    """One part of a plan and the values to try."""
    name: Literal["volume", "taper_days", "taper_cut", "minutes", "match_rpe", "rest_after"]
    values: Annotated[list[Annotated[float, Field(ge=0, le=600)]], Field(min_length=1, max_length=20)]


class SquadSweep(Request):
    """Change one or two parts of a plan over a grid and compare each version with the plan as given, for a whole group."""
    twins: Annotated[list[str], Field(min_length=1, max_length=200)]
    pools: list[str] = []
    on: date
    who: Who = Who()
    plan: SquadScenario = SquadScenario(name="As the last four weeks")   # when it has rules, only the plans in the rules change
    x: Factor
    y: Factor | None = None
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1
    accept_exploratory: bool = False


class SessionValue(Request):
    """What each planned session adds to, or takes from, the expected level on one date, compared with missing it."""
    twins: Annotated[list[str], Field(min_length=1, max_length=200)]
    pools: list[str] = []
    on: date
    who: Who = Who()
    plan: SquadScenario = SquadScenario(name="As the last four weeks")
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1
    accept_exploratory: bool = False


@dataclass(frozen=True)
class Member:
    athlete: str
    metric: str
    digest: str
    draws: simulate.Draws
    basis: str             # "own" model, informed by the "squad", or "tests" only when neither shows a training signal
    habitual: float
    week: tuple[float, ...]
    now: date
    dose: str
    usual: float           # mean of the athlete's recorded tests

    @property
    def trained(self) -> bool:
        return self.basis != "tests"


def select(roster: pl.DataFrame, athletes: list[str], who: Who) -> list[str]:
    rows = {r["athlete"]: r for r in roster.iter_rows(named=True)}
    if missing := set(who.athletes) - set(athletes):
        raise Refusal(f"{min(missing)} has no calibrated model here.")
    if unknown := set(who.where) - set(roster.columns):
        raise Refusal(f"The roster has no column {min(unknown)!r}.")

    def matches(athlete):
        if who.athletes and athlete not in who.athletes:
            return False
        for column, wanted in who.where.items():
            value = rows.get(athlete, {}).get(column)
            if value is None:
                return False
            if isinstance(wanted, tuple):
                if not isinstance(value, (int, float)):
                    raise Refusal(f"{column} is not a number, so it cannot be filtered by a range.")
                if not wanted[0] <= value <= wanted[1]:
                    return False
            elif str(value) not in wanted and f"{value:g}" not in wanted if isinstance(value, float) else str(value) not in wanted:
                return False
        return True
    return [a for a in athletes if matches(a)]


def group(roster: pl.DataFrame, athletes: list[str], by: str | None, bands: list[float] | None) -> dict[str, str]:
    """athlete -> group label. Numeric columns are cut at ``bands``, or at the median of these athletes."""
    if by is None:
        return {}
    if by not in roster.columns or by == "athlete":
        raise Refusal(f"The roster has no column {by!r}.")
    value = {r["athlete"]: r[by] for r in roster.iter_rows(named=True)}
    if not roster[by].dtype.is_numeric():
        return {a: str(value.get(a) or "Not recorded") for a in athletes}
    known = [value[a] for a in athletes if value.get(a) is not None]
    if not known:
        return dict.fromkeys(athletes, "Not recorded")
    cuts = sorted(set(bands or [float(np.median(known))]))
    labels = [f"under {cuts[0]:g}", *(f"{a:g} to under {b:g}" for a, b in zip(cuts, cuts[1:])), f"{cuts[-1]:g} and over"]
    return {a: "Not recorded" if value.get(a) is None else labels[int(np.searchsorted(cuts, value[a], side="right"))] for a in athletes}


def first_day(members: list[Member]) -> date:
    """Plans start for everyone, chosen or not, on the day after the squad's last record."""
    return max(m.now for m in members)


def build_plan(member: Member, scenario: SquadScenario, roster: pl.DataFrame, start: date, on: date) -> simulate.Plan:
    """The scenario written out as this athlete's own daily doses up to ``on``.

    An athlete whose records end earlier than the others' is assumed to follow their usual week until the plan starts.
    """
    begins, days = (start - member.now).days, (on - member.now).days
    spec = next((r.plan for r in scenario.rules if select(roster, [member.athlete], _restrict(r.who, member.athlete))), scenario.plan)
    plan = simulate.block(scenario.name, member.week, days, member.now.weekday(), spec.volume, spec.taper_days, spec.taper_cut, adherence=spec.adherence)
    if spec.matches and member.dose != "session_rpe":
        raise Refusal("Match minutes can only be planned for models calibrated on session RPE load.")
    minutes = spec.minutes
    if spec.matches and isinstance(minutes, str):
        row = roster.filter(pl.col("athlete") == member.athlete)
        minutes = row[minutes][0] if minutes in roster.columns and len(row) else None
        if not isinstance(minutes, (int, float)):
            raise Refusal(f"{member.athlete} has no {spec.minutes!r} in the roster.")
    dose = [*simulate.block("", member.week, days, member.now.weekday()).dose[:begins], *plan.dose[begins:]]
    for match in spec.matches:
        for day in range((match - member.now).days + 1, (match - member.now).days + 1 + spec.rest_after):
            if begins <= day < days:
                dose[day] = 0.0
    for match in spec.matches:  # after rest days, so back-to-back matches are both played
        if begins <= (match - member.now).days < days:
            dose[(match - member.now).days] = float(minutes) * spec.match_rpe
    for day, share in spec.days.items():
        if begins <= (day - member.now).days < days:
            dose[(day - member.now).days] *= share
    return simulate.Plan(plan.name, tuple(dose), spec.adherence, begins=begins)


def _restrict(who: Who, athlete: str) -> Who:
    """A rule may name athletes outside this comparison; that is not an error when testing one athlete."""
    if who.athletes and athlete not in who.athletes:
        return Who(where={"athlete": ["\0"]})
    return Who(where=who.where)


def horizon(start: date, on: date) -> int:
    days = (on - start).days
    if not 1 <= days <= MAX_DAYS:
        raise Refusal(f"Choose a date from 1 to {MAX_DAYS} days after the records end ({start - timedelta(days=1):%d %B %Y}).")
    return days


def _aligned(members: list[Member], seed: int):
    """Each member with their draws in the order that keeps shared squad uncertainty shared; see ``paths``."""
    count = min(len(m.draws) for m in members)
    shared = np.random.default_rng([seed, 7]).permutation(count)  # two squad models may hold the same random numbers; one order per outcome
    for index, member in enumerate(members):
        rng = np.random.default_rng([seed, 5, index])
        order = shared if member.basis == "squad" else rng.permutation(len(member.draws))[:count]
        yield member, member.draws.take(order), rng


def paths(members: list[Member], scenarios: list[SquadScenario], roster: pl.DataFrame, start: date, on: date, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Expected performance on ``on`` (scenario, athlete, draw); the members' average percent of their own usual
    result (scenario, day, draw); and their average planned load (scenario, day). Days count to ``on``.

    Within an athlete all scenarios share their draws. Athletes informed by a squad model keep the order of
    its draws, because they share what is unknown about the squad. Other athletes are independent: their
    stored models may share a random seed, so their draws are reshuffled with their own stream.
    """
    out, average, load, last = [], 0, 0, horizon(start, on)
    for member, draws, rng in _aligned(members, seed):
        plans = [build_plan(member, s, roster, start, on) for s in scenarios]
        found = simulate.run(draws, plans, member.habitual, int(rng.integers(2**31)))
        out.append([found[p.name][-1] for p in plans])
        average = average + np.array([found[p.name][-last - 1:] for p in plans]) * 100 / member.usual / len(members)
        load = load + np.array([p.dose[-last:] for p in plans]) / len(members)
    return np.swapaxes(np.array(out), 0, 1), average, load


def daily(members: list[Member], plan: SquadScenario, roster: pl.DataFrame, start: date, on: date, seed: int) -> np.ndarray:
    """(athlete, day, draw) expected level as percent above each athlete's own usual, from the first planned day to ``on``."""
    last = horizon(start, on)
    return np.array([100 * (simulate.run(draws, [build_plan(m, plan, roster, start, on)], m.habitual, int(rng.integers(2**31)))[plan.name][-last:] / m.usual - 1)
                     for m, draws, rng in _aligned(members, seed)], np.float32)


def forecast(value: np.ndarray, members: list[Member]) -> dict:
    return dict(days=[_interval(value[:, d]) for d in range(value.shape[1])],
                athletes=[dict(athlete=m.athlete, basis=m.basis, **_interval(value[i, -1])) for i, m in enumerate(members)])


def _percent_per_dose(member: Member, draws: simulate.Draws, days: int) -> np.ndarray:
    """(day, draw) percent of usual gained on the last day per unit of dose on each day. The model is linear in dose, so this is exact."""
    return 100 * simulate.influence(draws, days - np.arange(days)) / member.habitual / member.usual


def vary(plan: SquadScenario, **change) -> SquadScenario:
    """The plan with some parts changed: in its rules when it has them, otherwise in its default."""
    new = lambda spec: PlanSpec.model_validate(spec.model_dump() | change)  # noqa: E731
    return plan.model_copy(update=dict(rules=[Rule(who=r.who, plan=new(r.plan)) for r in plan.rules]) if plan.rules else dict(plan=new(plan.plan)))


def _certain(plan: SquadScenario) -> None:
    if any(spec.adherence < 1 for spec in (plan.plan, *(r.plan for r in plan.rules))):
        raise Refusal("This question is answered for plans that are carried out in full. Set the completed share to 100%.")


def sweep(members: list[Member], twins: dict[str, dict], roster: pl.DataFrame, start: date, r: SquadSweep, margin: float) -> tuple[dict, np.ndarray]:
    """Every version against the plan as given: the group's average percent, and how many athletes would leave their recorded loads."""
    _certain(r.plan)
    whole = {"taper_days", "rest_after"}
    if any(f.name in whole and any(v % 1 for v in f.values) for f in (r.x, r.y) if f):
        raise Refusal("Days must be whole numbers.")
    if r.y and r.y.name == r.x.name:
        raise Refusal("Choose two different parts of the plan.")
    cast = lambda f, v: {f.name: int(v) if f.name in whole else v}  # noqa: E731
    try:
        versions = [vary(r.plan, **cast(r.x, x), **(cast(r.y, y) if r.y else {})) for y in (r.y.values if r.y else [None]) for x in r.x.values]
    except ValueError as error:
        raise Refusal(f"One of these values is outside what a plan allows: {error.errors()[0]['msg'].lower()}.") from error
    if len(versions) > 400:
        raise Refusal("A sweep is limited to 400 versions.")
    total, beyond, own = 0, np.zeros(len(versions), int), []
    for m, draws, _ in _aligned(members, r.seed):
        base = np.array(build_plan(m, r.plan, roster, start, r.on).dose)
        dose = np.array([build_plan(m, v, roster, start, r.on).dose for v in versions])
        effect = (dose - base) @ _percent_per_dose(m, draws, len(base))
        total = total + effect / len(members)
        own.append(effect.mean(axis=1))
        past = np.asarray(twins[m.digest]["series"]["dose"], float)
        path, out = np.c_[np.tile(past, (len(dose), 1)), dose], np.zeros(len(dose), bool)
        for window, (low, high) in twins[m.digest]["dose_range"].items():
            w = int(window)
            summed = np.cumsum(np.c_[np.zeros(len(path)), path], axis=1)
            mean = ((summed[:, w:] - summed[:, :-w]) / w)[:, len(past) - w + 1:]
            out |= (mean.max(axis=1) > high * (1 + margin)) | (mean.min(axis=1) < low * (1 - margin))
        beyond += out
    own, shape = np.array(own), (len(r.y.values) if r.y else 1, len(r.x.values))
    cells = [dict(**_interval(total[i]), chance_higher=float((total[i] > 0).mean()), beyond=int(beyond[i]), least=dict(athlete=members[k].athlete, mean=float(own[k, i])))
             for i in range(len(versions)) for k in [int(own[:, i].argmin())]]
    return dict(x=r.x.model_dump(), y=r.y.model_dump() if r.y else None, athletes=len(members), cells=[cells[j * shape[1]:(j + 1) * shape[1]] for j in range(shape[0])]), beyond


def session_value(members: list[Member], roster: pl.DataFrame, start: date, on: date, plan: SquadScenario, seed: int) -> dict:
    """The group's average percent gained or lost on the date because one day's training is done and not missed."""
    _certain(plan)
    last, total, load = horizon(start, on), 0, 0
    for m, draws, _ in _aligned(members, seed):
        dose = np.array(build_plan(m, plan, roster, start, on).dose)
        total = total + (dose[:, None] * _percent_per_dose(m, draws, len(dose)))[-last:] / len(members)
        load = load + dose[-last:] / len(members)
    return dict(days=[dict(day=d, date=(start + timedelta(d)).isoformat(), load=float(load[d]), **_interval(total[d])) for d in range(last) if load[d] > 0])


def _interval(x) -> dict:
    low, high = np.quantile(x, [0.025, 0.975])
    return dict(mean=float(np.mean(x)), low95=float(low), high95=float(high))


def contrasts(values: np.ndarray, members: list[Member], names: list[str], reference: str, groups: dict[str, str]) -> dict:
    """Per athlete, per group and overall. Percentages are of each athlete's own usual result, so large athletes do not dominate."""
    delta = values - values[names.index(reference)]
    percent = 100 * delta / np.array([m.usual for m in members])[:, None]
    rows = [dict(athlete=m.athlete, group=groups.get(m.athlete), basis=m.basis, scenarios=[
        dict(name=n, expected=_interval(values[s, i]), difference=_interval(delta[s, i]), percent=_interval(percent[s, i]),
             chance_higher=None if n == reference else float((delta[s, i] > 0).mean())) for s, n in enumerate(names)])
        for i, m in enumerate(members)]
    sets = {"Everyone": list(range(len(members)))}
    for i, m in enumerate(members):
        if m.athlete in groups:
            sets.setdefault(groups[m.athlete], []).append(i)
    summary = [dict(group=label, athletes=len(at), scenarios=[
        dict(name=n, percent=_interval(percent[s, at].mean(axis=0)), chance_higher=None if n == reference else float((percent[s, at].mean(axis=0) > 0).mean()),
             likely_higher=None if n == reference else int(((delta[s, at] > 0).mean(axis=1) > 0.95).sum()),
             likely_lower=None if n == reference else int(((delta[s, at] < 0).mean(axis=1) > 0.95).sum())) for s, n in enumerate(names)])
        for label, at in sets.items()]
    return dict(athletes=rows, groups=summary)


def timeline(average: np.ndarray, load: np.ndarray, names: list[str], reference: str) -> list[dict]:
    """Daily mean and 95% interval of the members' average, as percent of usual and as difference from the reference."""
    def bands(x):
        low, high = np.quantile(x, [0.025, 0.975], axis=1)
        return dict(low95=low.tolist(), mean=x.mean(axis=1).tolist(), high95=high.tolist())
    base = average[names.index(reference)]
    return [dict(name=n, percent=bands(average[s]), difference=bands(average[s] - base), load=load[s].tolist()) for s, n in enumerate(names)]


BELOW_WITHDRAWN = ("The chance of being below usual is withdrawn. In 20 synthetic squads the lab gave a 14% chance of being more than 2% under usual, "
                   "and it happened to 2% of athletes. At 5% there were no cases to check it with.")


def below_usual(value: np.ndarray, usual: np.ndarray, margin: float) -> tuple[np.ndarray, list[float]]:
    """Chance that each athlete is more than ``margin`` percent under their own mean, and the distribution of how many are.

    For reliability studies only. It failed its check, so no capability returns it: see ``BELOW_WITHDRAWN``.
    """
    below = value < usual[:, None] * (1 - margin / 100)
    return below.mean(axis=1), (np.bincount(below.sum(axis=0), minlength=len(value) + 1) / value.shape[1]).tolist()


def weight_stability(standard: np.ndarray, top: int, seed: int, trials: int = 500) -> np.ndarray:
    """(outcome, athlete) mean standard scores -> share of all possible weightings that put each athlete in the top places."""
    weights = np.random.default_rng([seed, 6]).dirichlet(np.ones(len(standard)), trials)
    order = np.argsort(-(weights @ standard), axis=1)[:, :top]
    return np.bincount(order.ravel(), minlength=standard.shape[1]) / trials


def ranking(score: np.ndarray, top: int) -> list[dict]:
    """(athlete, draw) -> chance of finishing in the top ``top``, rank interval and expected shortfall from the best."""
    if not 1 <= top < len(score):
        raise Refusal("Choose fewer places than there are athletes to compare.")
    order = np.argsort(-score, axis=0)
    rank = np.empty_like(order)
    np.put_along_axis(rank, order, np.arange(1, len(score) + 1)[:, None], axis=0)
    best = score.max(axis=0)
    return [dict(chance_top=float((rank[i] <= top).mean()), rank_low95=int(np.quantile(rank[i], 0.025, method="lower")),
                 rank_high95=int(np.quantile(rank[i], 0.975, method="higher")), expected_rank=float(rank[i].mean()),
                 shortfall=float((best - score[i]).mean())) for i in range(len(score))]
