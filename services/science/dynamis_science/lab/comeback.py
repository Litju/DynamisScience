"""Rebuilding load after time away, against what the athlete themself did before it.

It lays out plans and says where the athlete stands against their own level. It never says an athlete may return:
that is a medical decision, shared between the athlete, clinicians and coaches.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated

import numpy as np
import polars as pl
from pydantic import Field

from . import monitor
from .monitor import Diary, Dose
from .response import Refusal
from .squad import Request, Share

VERSION = "comeback@1.0.0"
MIN_GAP = 10       # days without training that count as time away when no injury is on record
MIN_INJURY = 7     # a shorter injury needs no rebuilding plan unless its date is given
BEFORE = 56        # days before the break that describe the athlete's usual
FULL = 0.9         # share of the usual four-week load that counts as rebuilt


class Ramp(Request):
    """Weekly load rising in equal steps from ``first`` to the athlete's usual."""
    name: Annotated[str, Field(min_length=1, max_length=60)]
    first: Share = 0.5
    weeks: Annotated[int, Field(ge=0, le=26)] = 4     # weeks until the usual week is reached


class Comeback(Request):
    """Compare ways of rebuilding an athlete's load after time away, and their tests with their own level before it. Not a clearance."""
    dataset: str
    athlete: str
    dose: Dose = "session_rpe"
    match: date                                       # the match, or any date, the plans are compared on
    ramps: Annotated[list[Ramp], Field(min_length=1, max_length=4)]
    left: date | None = None                          # the first day away, when the record does not show it
    start: date | None = None                         # the first day of the plans; by default the day after the records or the recorded return


def time_away(d: Diary, injuries: pl.DataFrame, athlete: str, left: date | None) -> tuple[int, int | None, str]:
    """(first day away, first day back or None while away, how it was found)."""
    i, days = d.athletes.index(athlete), d.load.shape[1]
    active = np.flatnonzero(~(d.load[i] == 0))   # unknown sessions are sessions
    if left is None:
        mine = injuries.filter((pl.col("athlete") == athlete) & (pl.col("date") < d.now)).sort("date")
        long = [x for x in mine.iter_rows(named=True) if not x["returned"] or (x["returned"] - x["date"]).days >= MIN_INJURY]
        if long:
            last = long[-1]
            back = d.day(last["returned"]) if last["returned"] and last["returned"] < d.now else None
            return d.day(last["date"]), back, "injury file"
        gaps = [(int(a) + 1, int(b)) for a, b in zip(active, [*active[1:], days]) if b - a - 1 >= MIN_GAP]
        if not gaps:
            raise Refusal(f"No time away is on record for {athlete}: no injury of {MIN_INJURY} days or more, and no {MIN_GAP} days without training. Give the first day away.")
        away, back = gaps[-1]
        return away, None if back == days else back, f"{MIN_GAP} or more days without training"
    away = d.day(left)
    if not 0 < away < days:
        raise Refusal("The first day away must fall inside the training record.")
    after = active[active >= away]
    return away, int(after[0]) if len(after) else None, "the date you gave"


def plan(d: Diary, injuries: pl.DataFrame, tests: dict[str, dict], r: Comeback) -> dict:
    if r.athlete not in d.athletes:
        raise Refusal(f"{r.athlete} has no training records.")
    if len({x.name for x in r.ramps}) != len(r.ramps):
        raise Refusal("Plan names must be unique.")
    i, days = d.athletes.index(r.athlete), d.load.shape[1]
    away, back, basis = time_away(d, injuries, r.athlete, r.left)
    before = d.load[i, max(0, away - BEFORE):max(0, away)]
    before = before[np.flatnonzero(before != 0)[0]:] if (before != 0).any() else before[:0]
    weeks = len(before) // 7
    if weeks < monitor.MIN_WEEKS:
        raise Refusal(f"{weeks} weeks of training are on record before the time away; at least {monitor.MIN_WEEKS} are needed to know this athlete's usual.")
    before = before[-7 * weeks:].reshape(weeks, 7)
    unknown = int(np.isnan(before).sum())
    before = np.nan_to_num(before)
    usual, mean, often = float(before.sum() / weeks), before.mean(axis=0), (before > 0).mean(axis=0) >= 0.5
    if usual <= 0 or not often.any():
        raise Refusal("There is no regular training week before the time away to return to.")
    # a usual week holds the athlete's usual total on the weekdays they usually trained
    offset = (d.start + timedelta(away - 7 * weeks)).weekday()
    week = np.zeros(7)
    week[(offset + np.arange(7)) % 7] = np.where(often, mean, 0) * usual / np.where(often, mean, 0).sum()
    start = r.start or max(d.now, next((x["returned"] for x in injuries.filter(pl.col("athlete") == r.athlete).sort("date").tail(1).iter_rows(named=True) if x["returned"] and back is None), d.now))
    if start < d.now:
        raise Refusal("The plan must start after the training on record.")
    horizon = (r.match - start).days
    if not 1 <= horizon <= 180:
        raise Refusal("Choose a date 1 to 180 days after the plan starts.")
    done = np.nan_to_num(np.r_[d.load[i], np.zeros((start - d.now).days)])
    since = done[back:] if back is not None else done[:0]
    options = []
    for ramp in r.ramps:
        share = lambda k, ramp=ramp: 1.0 if k >= ramp.weeks else ramp.first + (1 - ramp.first) * k / ramp.weeks  # noqa: E731
        dose = lambda n, share=share: np.array([week[(start + timedelta(k)).weekday()] * share(k // 7) for k in range(n)])  # noqa: E731
        ahead, longer = dose(horizon), dose(horizon + 400)
        path = np.r_[done, longer]
        four = np.convolve(path, np.ones(28), mode="valid")[len(done) - 28 + 1:] / (4 * usual)   # after each planned day
        last = float(done[-7:].sum() / usual)
        shares = [share(k) for k in range((horizon + 6) // 7)]
        options.append(dict(name=ramp.name, weeks=shares, sessions=int((ahead > 0).sum() + (since > 0).sum()), four_weeks=float(np.r_[done, ahead][-28:].sum() / (4 * usual)),
                            rise=float(max(b - a for a, b in zip([last, *shares], shares))), rebuilt=(start + timedelta(int(np.flatnonzero(four >= FULL)[0]))).isoformat(), dose=ahead.tolist()))
    levels = []
    for metric, found in tests.items():
        if r.athlete not in found:
            continue
        dates, values, _ = found[r.athlete]
        when = np.array([d.day(x) for x in dates])
        old, new = values[(when < away) & (when >= away - 2 * BEFORE)][-8:], values[when >= (back if back is not None else away + 1)]
        row = dict(metric=metric, before=float(old.mean()) if len(old) else None, tests_before=len(old), tests_since=len(new))
        if len(old) >= monitor.MIN_BASELINE and len(new):
            everyone = [monitor.noise(100 * v / v.mean()) for a, (_, v, _) in found.items() if a != r.athlete and len(v) > monitor.MIN_BASELINE]
            mine = monitor.noise(100 * old / old.mean())
            variance, df, _ = monitor.shrink(np.array([mine[0], *(x[0] for x in everyone)]), np.array([mine[1], *(x[1] for x in everyone)]))
            new = new[-2:]
            if variance[0] > 0:
                x = monitor.interval(100 * (new.mean() / old.mean() - 1), np.sqrt(variance[0] * (1 / len(new) + 1 / len(old))), df[0], 5.0)
                row |= dict(now=float(new.mean()), averaged=len(new), percent=100 + x["mean"], low95=100 + x["low95"], high95=100 + x["high95"], chance_near=1 - x["chance_lower"])
        levels.append(row)
    return dict(athlete=r.athlete, away=(d.start + timedelta(away)).isoformat(), back=(d.start + timedelta(back)).isoformat() if back is not None else None, basis=basis, start=start.isoformat(), match=r.match.isoformat(),
                days_away=(back if back is not None else days) - away, usual_week=usual, usual_weeks=weeks, unknown=unknown, sessions_a_week=int(often.sum()), last_week=float(done[-7:].sum() / usual),
                sessions_since=int((since > 0).sum()), before=[float(x) for x in np.nan_to_num(d.load[i])[-84:]], options=options, levels=levels)
