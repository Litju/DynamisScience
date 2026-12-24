"""How often a squad is injured, what it costs, and how many athletes will be available.

Everything here is about a squad. Rates per hour are well measured for groups, while no published model predicts who
will be injured, so no athlete is ever given a probability.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field
from scipy import stats

from .monitor import Diary
from .response import Refusal
from .squad import Request, Share, Who

VERSION = "availability@1.0.0"
SETTINGS = ("training", "match")
# 49 men's elite football clubs, 18 seasons: injuries per 1000 h, and mean and SD of days lost (Ekstrand 2021, doi 10.1136/bjsports-2020-103159)
PUBLISHED = dict(training=(3.4, 18.0, 31.0), match=(23.8, 21.0, 34.0))
WEIGHT = 8.0            # injuries the published rate is worth. Teams' absence varied by 39 % (4.3 of 11.2 points); 35 % is left after chance, which is a gamma shape of 8
DURATIONS = 10.0        # recorded lay-offs the published distribution of days lost is worth
MIN_SQUAD = 8
MIN_OWN = 5             # injuries needed to use the squad's own record alone
# multi-component exercise programmes, 15 trials: rate ratio 0.71, 95 % *prediction* interval 0.38 to 1.32 for a new team (doi 10.1007/s40279-022-01797-7)
PROGRAMME = (0.71, 0.38, 1.32)
MAX_AHEAD = 300
SIMULATIONS = 4000


class Season(Request):
    """One way the coming weeks could look."""
    name: Annotated[str, Field(min_length=1, max_length=60)]
    matches: list[date] = []
    training: Annotated[float, Field(ge=0, le=3)] = 1.0      # hours, times the squad's usual
    programme: bool = False                                  # a multi-component exercise programme, with its published prediction interval


class Availability(Request):
    """Count a squad's injuries and days lost, and simulate how many athletes will be available. Never predicts who."""
    dataset: str
    on: date
    seasons: Annotated[list[Season], Field(min_length=1, max_length=4)]
    who: Who = Who()
    group_by: str | None = None
    rates: Literal["football", "own"] = "football"           # start from published men's elite football, or use only this squad's record
    keep: Share = 0.75                                       # share of each group below which a match counts as short
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1


def absent(d: Diary, injuries: pl.DataFrame, people: list[str]) -> np.ndarray:
    """athlete x day: out injured. A missing return date means still out."""
    out = np.zeros((len(people), d.load.shape[1]), bool)
    for r in injuries.filter(pl.col("athlete").is_in(people)).iter_rows(named=True):
        out[people.index(r["athlete"]), max(0, d.day(r["date"])):None if r["returned"] is None else max(0, d.day(r["returned"]))] = True
    return out


def record(d: Diary, injuries: pl.DataFrame, people: list[str]) -> dict:
    """Injuries, days lost and hours, for training and matches apart, with exact Poisson intervals."""
    at = [d.athletes.index(a) for a in people]
    hours = dict(training=float(d.training[at].sum() / 60), match=float(d.match[at].sum() / 60))
    mine = injuries.filter(pl.col("athlete").is_in(people) & (pl.col("date") >= d.start) & (pl.col("date") < d.now))
    rows = []
    for setting in SETTINGS:
        found = mine.filter(pl.col("setting") == setting)
        n, h = len(found), hours[setting]
        # an open injury counts the days lost so far
        days = [((min(r["returned"], d.now) if r["returned"] else d.now) - r["date"]).days for r in found.iter_rows(named=True)]
        rate = lambda x: 1000 * float(x) / h if h else None  # noqa: E731
        rows.append(dict(setting=setting, injuries=n, hours=h, rate=rate(n), low95=rate(stats.chi2.ppf(0.025, 2 * n) / 2 if n else 0), high95=rate(stats.chi2.ppf(0.975, 2 * n + 2) / 2),
                         days_lost=int(sum(days)), burden=rate(sum(days)), median_days=float(np.median(days)) if days else None, published=PUBLISHED[setting][0], published_burden=PUBLISHED[setting][0] * PUBLISHED[setting][1]))
    kinds = mine.group_by("kind").agg(injuries=pl.len()).sort("injuries", "kind", descending=[True, False])
    return dict(settings=rows, available=float(1 - absent(d, injuries, people).mean()), out_now=int(absent(d, injuries, people)[:, -1].sum()),
                other=len(mine.filter(~pl.col("setting").is_in(SETTINGS))), kinds=kinds.to_dicts()[:6])


def _lognormal(mean: float, sd: float) -> tuple[float, float]:
    s2 = np.log(1 + (sd / mean) ** 2)
    return float(np.log(mean) - s2 / 2), float(np.sqrt(s2))


def _tail(mu: float, sigma: float, elapsed, u) -> np.ndarray:
    """Whole length of an absence that has already lasted ``elapsed`` days."""
    gone = stats.norm.cdf((np.log(np.maximum(elapsed, 0.5)) - mu) / sigma)
    return np.exp(mu + sigma * stats.norm.ppf(np.clip(gone + u * (1 - gone), 1e-9, 1 - 1e-9)))


def simulate(d: Diary, injuries: pl.DataFrame, people: list[str], groups: dict[str, str], r: Availability) -> dict:
    """Daily availability for each season. All seasons share the same random numbers, so their differences are not chance.

    shortcut: every athlete has the squad's rate per hour, and no raised rate just after a return; both change who is out more than how many.
    """
    days, n, m = (r.on - d.now).days, len(people), SIMULATIONS
    if n < MIN_SQUAD:
        raise Refusal(f"This describes a squad, not a person: choose at least {MIN_SQUAD} athletes.")
    if not 1 <= days <= MAX_AHEAD:
        raise Refusal(f"Choose a date 1 to {MAX_AHEAD} days after the records end.")
    names = [s.name for s in r.seasons]
    if len(set(names)) != len(names):
        raise Refusal("Season names must be unique.")
    found = {x["setting"]: x for x in record(d, injuries, people)["settings"]}
    if r.rates == "own" and any(x["injuries"] < MIN_OWN or not x["hours"] for x in found.values()):
        raise Refusal(f"Using only your own record needs at least {MIN_OWN} injuries in training and {MIN_OWN} in matches.")
    if not sum(x["hours"] for x in found.values()):
        raise Refusal("Hours of training and matches are needed. Import minutes for each session.")
    rng = np.random.default_rng([r.seed, 7])
    weight = WEIGHT if r.rates == "football" else 0.0
    rate, length = {}, {}
    out = absent(d, injuries, people)
    mine = injuries.filter(pl.col("athlete").is_in(people) & (pl.col("date") < d.now))
    for s in SETTINGS:
        rate[s] = rng.gamma(weight + found[s]["injuries"], 1 / (weight * 1000 / PUBLISHED[s][0] + found[s]["hours"]), m)
        own = mine.filter(pl.col("setting") == s)
        length[s] = np.array([(x["returned"] - x["date"]).days for x in own.iter_rows(named=True) if x["returned"]], float), \
            np.array([(d.now - x["date"]).days for x in own.iter_rows(named=True) if not x["returned"]], float)

    def lay_off(setting, size):
        """Recorded lengths and the published distribution, weighted by how many were recorded. Open ones are completed from the published tail."""
        closed, open_ = length[setting]
        mu, sigma = _lognormal(*PUBLISHED[setting][1:])
        drawn = np.exp(mu + sigma * rng.standard_normal(size))
        total = len(closed) + len(open_)
        if total:
            use = rng.random(size) < total / (total + (DURATIONS if weight else 0))
            pick = rng.integers(total, size=size)
            own = np.where(pick < len(closed), np.r_[closed, np.zeros(len(open_))][pick], _tail(mu, sigma, np.r_[np.ones(len(closed)), open_][pick], rng.random(size)))
            drawn = np.where(use, own, drawn)
        return np.maximum(1, np.round(drawn))

    back = np.zeros((m, n))   # day each athlete is available again
    for i in np.flatnonzero(out[:, -1]):
        last = mine.filter(pl.col("athlete") == people[i]).sort("returned", nulls_last=True).row(-1, named=True)
        mu, sigma = _lognormal(*PUBLISHED[last["setting"] if last["setting"] in SETTINGS else "training"][1:])
        elapsed = (d.now - last["date"]).days
        back[:, i] = (last["returned"] - d.now).days if last["returned"] else np.ceil(_tail(mu, sigma, elapsed, rng.random(m)) - elapsed)
    train, play = _usual(d, out, people)
    lengths = {s: lay_off(s, 1 << 14) for s in SETTINGS}
    centre, low, high = np.log(PROGRAMME)
    ratio = np.exp(centre + (high - low) / (2 * 1.96) * rng.standard_normal(m))
    label = np.array([groups.get(a, "Everyone") for a in people])
    size = lambda g: n if g == "Everyone" else int((label == g).sum())  # noqa: E731
    need = lambda g: max(1, round(r.keep * size(g)))  # noqa: E731
    order = sorted(set(groups.values()))
    result = []
    for season in r.seasons:
        same = np.random.default_rng([r.seed, 11])   # restarted, so each season meets the same luck on each day
        until, share, lost, new = back.copy(), np.empty((days, m)), np.zeros(m), np.zeros(m)
        fixtures = {(x - d.now).days for x in season.matches}
        short, seen = {g: np.zeros(m, bool) for g in ["Everyone", *order]}, {g: [] for g in ["Everyone", *order]}
        effect = ratio if season.programme else 1.0
        for day in range(days):
            free = until <= day
            share[day] = free.mean(axis=1)
            is_match = day in fixtures
            if is_match:
                for g in short:
                    who = np.ones(n, bool) if g == "Everyone" else label == g
                    count = free[:, who].sum(axis=1)
                    short[g] |= count < need(g)
                    seen[g].append(count.mean())
                hours = play * free   # those who are fit share the minutes of those who are out
                hours = np.minimum(1.5, hours * (play.sum() / np.maximum(hours.sum(axis=1, keepdims=True), 1e-9)))
            else:
                hours = free * train[(d.now + timedelta(day)).weekday()] * season.training
            setting = "match" if is_match else "training"
            chance, pick = same.random((m, n)), same.integers(1 << 14, size=(m, n))
            hit = chance < 1 - np.exp(-(rate[setting] * effect)[:, None] * hours)
            until = np.where(hit, day + 1 + lengths[setting][pick], until)
            new += hit.sum(axis=1)
            lost += n - free.sum(axis=1)
        q = lambda x: dict(mean=float(np.mean(x)), low80=float(np.quantile(x, 0.1)), high80=float(np.quantile(x, 0.9)))  # noqa: E731
        result.append(dict(name=season.name, matches=len(fixtures & set(range(days))), injuries=q(new), days_lost=q(lost), available=q(n * share.mean(axis=0)), lost=lost,
                           timeline={k: (n * v).tolist() for k, v in (("mean", share.mean(axis=1)), ("low80", np.quantile(share, 0.1, axis=1)), ("high80", np.quantile(share, 0.9, axis=1)))},
                           groups=[dict(group=g, size=size(g), need=need(g),
                                        expected=float(np.mean(seen[g])) if seen[g] else None, short=float(short[g].mean()) if seen[g] else None) for g in short]))
    first = result[0]["lost"]
    for x in result:
        gap = x.pop("lost") - first
        x["against_first"] = None if x is result[0] else dict(**{k: float(v) for k, v in zip(("mean", "low80", "high80"), (gap.mean(), *np.quantile(gap, (0.1, 0.9))))}, fewer=float((gap < 0).mean() + (gap == 0).mean() / 2))
    return dict(squad=n, now=d.now.isoformat(), on=r.on.isoformat(), seasons=result, hours=dict(match=float(play.sum()), training_week=float(train.sum())),
                rates={s: dict(mean=float(1000 * rate[s].mean()), low95=float(1000 * np.quantile(rate[s], 0.025)), high95=float(1000 * np.quantile(rate[s], 0.975))) for s in SETTINGS})


def _usual(d: Diary, out: np.ndarray, people: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Hours of training on each weekday (weekday x athlete) and in one match, from the last eight weeks each athlete was available."""
    at, span = [d.athletes.index(a) for a in people], min(56, d.load.shape[1])
    fit = ~out[:, -span:]
    training, match = d.training[at][:, -span:] / 60, d.match[at][:, -span:] / 60
    weekday = np.array([(d.now - timedelta(span - k)).weekday() for k in range(span)])
    played = match.sum(axis=0) >= 5   # a day on which the team played; one friendly half does not count
    train = np.zeros((7, len(people)))
    for w in range(7):
        on = (weekday == w) & ~played
        train[w] = (training * fit)[:, on].sum(axis=1) / np.maximum(1, fit[:, on].sum(axis=1))
    play = (match * fit)[:, played].sum(axis=1) / np.maximum(1, fit[:, played].sum(axis=1)) if played.any() else np.zeros(len(people))
    never = fit.sum(axis=1) < 14   # out nearly the whole time: use the squad's average
    if never.any() and not never.all():
        train[:, never], play[never] = train[:, ~never].mean(axis=1, keepdims=True), play[~never].mean()
    return train, play if play.sum() else np.full(len(people), 11 * 1.5 / len(people))
