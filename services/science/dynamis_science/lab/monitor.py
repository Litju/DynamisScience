"""What the records say without any response model: load against the athlete's own weeks, tests after a match,
whether a test has really changed, and whether a programme worked.

These need less than a twin does, so they also serve athletes and outcomes that cannot be modelled.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field
from scipy import optimize, special, stats

from . import data
from .response import Refusal
from .squad import Request, Who

VERSION = "monitor@1.1.0"
MATCHES = ("match", "game")
Dose = Literal["volume_load", "session_rpe", "sets"]
MIN_WEEKS = 4             # earlier weeks with training that a usual week needs
MIN_BASELINE = 4          # test days that a baseline needs
MIN_GROUP = 4             # athletes that each side of a programme comparison needs
MIN_MATCHES = 3           # athletes and, with 10 tests, what one "days since the match" row needs


class Loads(Request):
    """Compare each athlete's last seven days of training with their own earlier weeks. Shows load, never an injury risk."""
    dataset: str
    dose: Dose = "session_rpe"
    who: Who = Who()
    weeks: Annotated[int, Field(ge=MIN_WEEKS, le=26)] = 8


class AfterMatch(Request):
    """Estimate how far tests are below usual on each day after a match, within athletes."""
    dataset: str
    metric: str
    who: Who = Who()
    minutes: Annotated[float, Field(ge=1, le=130)] = 45.0   # shorter appearances do not count as a match
    longest: Annotated[int, Field(ge=2, le=14)] = 7


class RealChange(Request):
    """Compare each athlete's latest tests with their own earlier ones, with test noise and expected false flags."""
    dataset: str
    metric: str
    who: Who = Who()
    latest: Annotated[int, Field(ge=1, le=6)] = 1           # test days averaged as "now"
    baseline: Annotated[int, Field(ge=MIN_BASELINE, le=30)] = 8
    smallest: Annotated[float, Field(gt=0, le=50)] = 5.0    # percent; the smallest change that would alter a decision


class Programme(Request):
    """Compare the change of athletes who followed a programme with the change of those who did not."""
    dataset: str
    metric: str
    who: Who                                                # who followed it
    against: Who | None = None                              # who did not; without them no effect can be claimed
    start: date
    end: date
    window: Annotated[int, Field(ge=3, le=56)] = 14         # days of tests averaged before the start, and up to the end
    randomised: bool = False
    smallest: Annotated[float, Field(gt=0, le=50)] = 5.0


# records --------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Diary:
    """Daily totals for many athletes on one calendar. A day with a session whose load is unknown is NaN in ``load``."""
    athletes: list[str]
    start: date
    load: np.ndarray       # athlete x day
    training: np.ndarray   # minutes outside matches
    match: np.ndarray      # minutes in matches

    @property
    def now(self) -> date:
        """The day after the last record."""
        return self.start + timedelta(self.load.shape[1])

    def day(self, when: date) -> int:
        return (when - self.start).days


def diary(exposures: pl.DataFrame, dose: str) -> Diary:
    daily = data.daily_dose(exposures, dose)
    athletes, start = sorted(set(daily["athlete"])), daily["date"].min()
    row, days = {a: i for i, a in enumerate(athletes)}, (daily["date"].max() - start).days + 1
    load, training, match = np.zeros((3, len(athletes), days))
    for r in daily.iter_rows(named=True):
        load[row[r["athlete"]], (r["date"] - start).days] = np.nan if r["unresolved"] else r["dose"]
    for r in exposures.filter((pl.col("status") == "performed") & pl.col("minutes").is_not_null()).iter_rows(named=True):
        (match if r["activity"] in MATCHES else training)[row[r["athlete"]], (r["date"] - start).days] += r["minutes"]
    return Diary(athletes, start, load, training, match)


def test_days(tests: pl.DataFrame, metric: str) -> dict[str, tuple[list[date], np.ndarray, float | None]]:
    """athlete -> (dates, mean of each test day, SD between trials of one day)."""
    mine = tests.filter(pl.col("metric") == metric)
    if not len(mine):
        raise Refusal(f"There are no {data.label(metric).lower()} tests in this dataset.")
    out = {}
    for (athlete,), found in mine.group_by("athlete", maintain_order=True):
        day = found.group_by("date").agg(pl.col("value").mean(), n=pl.len(), sd=pl.col("value").std()).sort("date")
        several = day.filter(pl.col("n") > 1)
        within = float(np.sqrt(np.average(several["sd"].to_numpy() ** 2, weights=several["n"].to_numpy() - 1))) if len(several) else None
        if day["value"].mean() > 0:
            out[athlete] = day["date"].to_list(), day["value"].to_numpy(), within
    return out


# load -----------------------------------------------------------------------------------------------

def loads(d: Diary, people: list[str], weeks: int = 8) -> dict:
    """Last seven days against the athlete's own earlier weeks, leaving out weeks without any training."""
    rows, aside = [], []
    days = d.load.shape[1]
    for a in people:
        i = d.athletes.index(a)
        ends = days - 7 * np.arange(1, weeks + 1)
        past = np.array([d.load[i, e - 7:e].sum() for e in ends if e >= 7])
        if np.isnan(d.load[i, -7:]).any():
            aside.append(dict(athlete=a, reason="A session of the last seven days has no known load."))
            continue
        past = past[~np.isnan(past)]
        past = past[past > 0]
        if len(past) < MIN_WEEKS:
            aside.append(dict(athlete=a, reason=f"{len(past)} earlier weeks with known training; at least {MIN_WEEKS} are needed."))
            continue
        week, usual = float(d.load[i, -7:].sum()), float(np.median(past))
        played = np.flatnonzero(d.match[i] > 0)
        rows.append(dict(athlete=a, week=week, usual=usual, low=float(past.min()), high=float(past.max()), weeks=len(past),
                         state="below" if week < past.min() else "above" if week > past.max() else "within", short=max(0.0, usual - week),
                         match_minutes_7=float(d.match[i, -7:].sum()), match_minutes_28=float(d.match[i, -28:].sum()),
                         matches_14=int((d.match[i, -14:] > 0).sum()), since_match=int(days - played[-1]) if len(played) else None,
                         sessions_28=int((d.load[i, -28:] > 0).sum())))
    if not rows:
        raise Refusal("No chosen athlete has enough training on record. " + " ".join(f"{x['athlete']}: {x['reason']}" for x in aside[:2]))
    return dict(athletes=sorted(rows, key=lambda r: r["week"] / r["usual"]), left_out=aside, now=d.now.isoformat())


# after a match --------------------------------------------------------------------------------------

def after_match(d: Diary, tests: dict, people: list[str], minutes: float, longest: int) -> dict:
    """Percent difference from the longest gap, with athlete intercepts and athlete-clustered errors.

    Tests on a match day are left out: the record does not say whether they came before or after it.
    """
    gaps = {}
    for a in (a for a in people if a in tests and a in d.athletes):
        played = np.flatnonzero(d.match[d.athletes.index(a)] >= minutes)
        dates, values, _ = tests[a]
        for when, value in zip(dates, 100 * values / values.mean()):
            before = played[played <= d.day(when)]
            if len(before) and 1 <= (gap := d.day(when) - int(before[-1])) <= longest:
                gaps.setdefault(gap, []).append((a, value))
    kept = sorted(g for g, x in gaps.items() if len(x) >= 10 and len({a for a, _ in x}) >= MIN_MATCHES)
    if len(kept) < 2:
        raise Refusal("Tests are needed on at least two different days after matches, each with 10 tests from 3 athletes.")
    reference, columns = kept[-1], {g: k for k, g in enumerate(kept[:-1])}
    who = sorted({a for g in kept for a, _ in gaps[g]})
    bread, scores = np.zeros((len(columns), len(columns))), []
    parts = []
    for a in who:
        mine = [(columns.get(g), v) for g in kept for b, v in gaps[g] if b == a]
        X = np.zeros((len(mine), len(columns)))
        for r, (k, _) in enumerate(mine):
            if k is not None:
                X[r, k] = 1
        y = np.array([v for _, v in mine])
        X, y = X - X.mean(axis=0), y - y.mean()
        bread += X.T @ X
        parts.append((X, y))
    if np.linalg.matrix_rank(bread) < len(columns):
        raise Refusal("Too few athletes were tested on more than one of these days to compare them.")
    inverse = np.linalg.inv(bread)
    effect = inverse @ sum(X.T @ y for X, y in parts)
    scores = np.array([X.T @ (y - X @ effect) for X, y in parts])
    se = np.sqrt(np.diag(inverse @ (scores.T @ scores) @ inverse) * len(who) / (len(who) - 1))
    reach = stats.t.ppf(0.975, len(who) - 1)
    count = lambda g: dict(days=g, tests=len(gaps[g]), athletes=len({a for a, _ in gaps[g]}))  # noqa: E731
    rows = [dict(**count(g), mean=float(effect[k]), low95=float(effect[k] - reach * se[k]), high95=float(effect[k] + reach * se[k])) for g, k in columns.items()]
    return dict(rows=[*rows, dict(**count(reference), mean=0.0, low95=0.0, high95=0.0)], reference=reference, athletes=len(who))


# real change ----------------------------------------------------------------------------------------

def noise(values: np.ndarray) -> tuple[float, float]:
    """Variance of one test day from successive differences, which slow drift barely touches, and its degrees of freedom."""
    n = len(values)
    return float(np.mean(np.diff(values) ** 2) / 2), 2 * (n - 1) ** 2 / (3 * n - 4)


def shrink(variance: np.ndarray, df: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Empirical-Bayes variances (Smyth 2004): athletes with few tests borrow the squad's noise. Returns variances, df and the squad's variance."""
    squad = float(np.average(variance, weights=df))
    if len(variance) < 3 or (variance <= 0).any():
        return variance, df, squad
    z = np.log(variance) - special.digamma(df / 2) + np.log(df / 2)
    excess = z.var(ddof=1) - np.mean(special.polygamma(1, df / 2))
    prior = 1000.0 if excess <= special.polygamma(1, 500) else 2 * optimize.brentq(lambda h: special.polygamma(1, h) - excess, 1e-3, 500)
    centre = float(np.exp(z.mean() + special.digamma(prior / 2) - np.log(prior / 2)))
    return (df * variance + prior * centre) / (df + prior), df + prior, centre


def verdict(low: float, high: float, smallest: float) -> str:
    """What an interval allows one to say about a change, given the smallest change that matters."""
    if low > 0:
        return "higher, enough to matter" if low > smallest else "higher"
    if high < 0:
        return "lower, enough to matter" if high < -smallest else "lower"
    return "no change that matters" if -smallest < low and high < smallest else "cannot tell"


def interval(mean: float, se: float, df: float, smallest: float) -> dict:
    reach = stats.t.ppf(0.975, df) * se
    return dict(mean=float(mean), low95=float(mean - reach), high95=float(mean + reach), verdict=verdict(mean - reach, mean + reach, smallest),
                chance_lower=float(stats.t.cdf((-smallest - mean) / se, df)), chance_higher=float(stats.t.sf((smallest - mean) / se, df)))


def real_change(tests: dict, people: list[str], latest: int, baseline: int, smallest: float) -> dict:
    """Latest test days against the ``baseline`` test days before them, in percent of the athlete's own baseline."""
    found, aside = [], []
    for a in people:
        dates, values, within = tests.get(a, ([], np.array([]), None))
        if len(values) < latest + MIN_BASELINE:
            aside.append(dict(athlete=a, reason=f"{len(values)} test days; at least {latest + MIN_BASELINE} are needed."))
            continue
        before = values[-latest - baseline:-latest]
        found.append((a, dates, values, before, within, *noise(100 * values[:-latest] / before.mean())))
    if not found:
        raise Refusal("No chosen athlete has enough tests. " + " ".join(f"{x['athlete']}: {x['reason']}" for x in aside[:2]))
    variance, df, squad = shrink(np.array([f[5] for f in found]), np.array([f[6] for f in found]))
    rows = []
    for (a, dates, values, before, within, *_), v, k in zip(found, variance, df):
        if v <= 0:
            aside.append(dict(athlete=a, reason="Every earlier test is identical, so test noise cannot be estimated."))
            continue
        change = 100 * (values[-latest:].mean() / before.mean() - 1)
        rows.append(dict(athlete=a, **interval(change, np.sqrt(v * (1 / latest + 1 / len(before))), k, smallest), noise=float(np.sqrt(v)), scatter=float(1.96 * np.sqrt(v)), now=float(values[-latest:].mean()),
                         usual=float(before.mean()), tests=len(before), date=dates[-1].isoformat(), series=(100 * values[-latest - baseline:] / before.mean() - 100).tolist()))
    if not rows:
        raise Refusal("Every earlier test is identical, so test noise cannot be estimated.")
    sd, freedom = float(np.sqrt(squad)), float(np.median(df))
    level = np.array([f[3].mean() for f in found])
    between = max(0.0, (100 * level.std(ddof=1) / level.mean()) ** 2 - squad / np.mean([len(f[3]) for f in found])) if len(found) > 1 else None
    trials = [100 * f[4] / f[3].mean() for f in found if f[4] is not None]

    def seen(n):   # chance that a true change of the smallest size that matters would be told from noise
        se, cut = sd * np.sqrt(1 / n + 1 / baseline), stats.t.ppf(0.975, freedom)
        return float(stats.nct.sf(cut, freedom, smallest / se) + stats.nct.cdf(-cut, freedom, smallest / se))
    return dict(athletes=sorted(rows, key=lambda r: r["mean"]), left_out=aside, expected_false=0.05 * len(rows),
                test=dict(noise=sd, between_trials=float(np.sqrt(np.mean(np.square(trials)))) if trials else None, detectable=float(1.96 * np.sqrt(2) * sd),
                          icc=None if between is None else float(between / (between + squad))),
                testing=[dict(tests=n, chance_seen=seen(n)) for n in (1, 2, 3, 4, 6, 8)])


# programmes -----------------------------------------------------------------------------------------

def programme(tests: dict, treated: list[str], others: list[str], r: Programme) -> dict:
    """Difference in percent change, adjusted for the starting level; without ``others`` only the change itself."""
    rows, aside = [], []
    for a, side in [*((a, 1) for a in treated), *((a, 0) for a in others)]:
        dates, values, _ = tests.get(a, ([], np.array([]), None))
        when = np.array([(x - r.start).days for x in dates])
        before, after = values[(when < 0) & (when >= -r.window)], values[(when > (r.end - r.start).days - r.window) & (when >= 0) & (when <= (r.end - r.start).days)]
        if not len(before) or not len(after):
            aside.append(dict(athlete=a, reason=f"No test in the {r.window} days {'before the start' if not len(before) else 'up to the end'}."))
            continue
        rows.append(dict(athlete=a, followed=bool(side), before=float(before.mean()), after=float(after.mean()), change=float(100 * (after.mean() / before.mean() - 1))))
    y, g, start = (np.array([x[k] for x in rows], float) for k in ("change", "followed", "before"))
    count = int(g.sum()), int(len(g) - g.sum())
    if count[0] < MIN_GROUP or (others and count[1] < MIN_GROUP):
        raise Refusal(f"At least {MIN_GROUP} athletes with tests before and after are needed {'in each group' if others else ''}; there are {count[0]}{f' and {count[1]}' if others else ''}.".replace(" ;", ";"))
    if not others:
        return dict(athletes=rows, left_out=aside, groups=dict(followed=count[0], others=0), compared=False, response=None,
                    effect=interval(y.mean(), y.std(ddof=1) / np.sqrt(len(y)), len(y) - 1, r.smallest))
    X = np.c_[np.ones(len(y)), g, (start - start.mean()) / start.mean()]   # adjusting for the start removes the pull towards the average
    X = X if np.ptp(start) > 0 else X[:, :2]
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    df = len(y) - X.shape[1]
    se = np.sqrt(np.sum((y - X @ beta) ** 2) / df * np.linalg.inv(X.T @ X)[1, 1])
    if se <= 0:
        raise Refusal("Every athlete changed by the same amount, so no uncertainty can be estimated.")
    va, vb = y[g == 1].var(ddof=1), y[g == 0].var(ddof=1)
    spread = np.sqrt(2 * (va**2 / (count[0] - 1) + vb**2 / (count[1] - 1)))
    root = lambda v: float(np.sign(v) * np.sqrt(abs(v)))  # noqa: E731  a negative value means the others varied more
    return dict(athletes=rows, left_out=aside, groups=dict(followed=count[0], others=count[1]), compared=True, effect=interval(beta[1], se, df, r.smallest),
                response=dict(sd=root(va - vb), low95=root(va - vb - 1.96 * spread), high95=root(va - vb + 1.96 * spread)))
