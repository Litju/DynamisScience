"""Observed, protocol-bound performance summaries. No screening or predicted response."""
from __future__ import annotations

from typing import Literal

import numpy as np
import polars as pl

from .response import Refusal
from .sheets import Ref, role
from .squad import Request

UNITS = {
    "strength": ("N", "kN", "kg", "N·m"),
    "endurance": ("s", "min", "m", "km", "m/s", "km/h", "W", "W/kg"),
    "mobility": ("deg", "rad", "cm", "mm"),
    "functional": ("s", "m", "m/s", "reps"),
    "cardiorespiratory": ("bpm", "mL/kg/min", "L/min"),
    "body composition": ("kg", "%"),
}


class Visits(Request):
    """Observed first-to-last change in one protocol. Mark subject, time and protocol. Use distinct trial IDs for repeated values within a visit."""
    method: Literal["visits"] = "visits"
    domain: Literal["strength", "endurance", "mobility", "functional", "cardiorespiratory", "body composition"]
    outcome: Ref
    body_mass: Ref | None = None
    observed_exposure: Ref | None = None


def _aligned(s, outcome, *others):
    who, when = s.person(), s.time
    if not when:
        raise Refusal("Set the time column before comparing measurements.")
    protocols = [c for c, spec in s.columns.items() if spec["role"] == "protocol"]
    if not protocols:
        raise Refusal("Mark a protocol column with comparable test and device settings.")
    fields = [who, when, *protocols, s.number(outcome), *filter(None, others)]
    if len(set(fields)) != len(fields):
        raise Refusal("Use separate columns for identity, time, protocol and measurements.")
    if s.frame.height > 100_000:
        raise Refusal("Use at most 100,000 rows in a protocol analysis.")
    for name in fields:
        if name not in s.columns or not len(s.frame) or s.frame[name].null_count():
            raise Refusal(f"Complete the required column {name} before analysis.")
        col = s.frame[name]
        if col.dtype == pl.String and (col.str.strip_chars() == "").any():
            raise Refusal(f"Blank identifiers in {name} prevent alignment.")
        if col.dtype.is_numeric() and not col.is_finite().all():
            raise Refusal(f"Use finite values for {name}.")
    if any(s.frame[c].n_unique() != 1 for c in protocols):
        raise Refusal("Analyse one protocol and device setting at a time.")
    return who, when


def visits(s, r: Visits, tick):
    from .analyse import _done, _fmt, _mean_ci, table

    trial = role(s.columns, "trial")
    who, when = _aligned(s, r.outcome, r.body_mass, r.observed_exposure, trial)
    unit = s.columns[r.outcome]["unit"]
    if unit not in UNITS[r.domain]:
        raise Refusal(f"Use a compatible {r.domain} unit from {', '.join(UNITS[r.domain])}.")
    if s.columns[when]["type"] not in ("date", "datetime") and (s.columns[s.number(when)]["unit"] not in ("s", "min", "h", "day")):
        raise Refusal("Use dated visits or declare the elapsed time unit.")
    values = s.frame[r.outcome]
    if unit == "%" and not values.is_between(0, 100).all():
        raise Refusal("A body composition percentage must be between 0 and 100.")
    if unit == "reps" and ((values < 0) | (values != values.floor())).any():
        raise Refusal("Repetitions must be whole nonnegative counts.")
    if unit in ("kg", "bpm", "mL/kg/min", "L/min") and values.min() <= 0:
        raise Refusal(f"Values in {unit} must be positive for this analysis.")
    if r.body_mass and (s.columns[s.number(r.body_mass)]["unit"] != "kg" or s.frame[r.body_mass].min() <= 0):
        raise Refusal("Link a positive measured body mass in kg at each visit.")
    if r.observed_exposure:
        spec = s.columns[s.number(r.observed_exposure)]
        if not spec["unit"] or spec["role"] != "exposure":
            raise Refusal("Link a recorded exposure with its unit and exposure role.")
    keys = [who, when] + ([trial] if trial else [])
    if s.frame.select(keys).is_duplicated().any():
        raise Refusal("Repeated values at a visit require unique trial identifiers.")
    context = [c for c in (r.body_mass, r.observed_exposure) if c]
    for c in context:
        if s.frame.group_by(who, when).agg(pl.col(c).n_unique().alias("_n"))["_n"].max() != 1:
            raise Refusal(f"Conflicting {c} within a visit. Reconcile measurements first.")
    ordered = s.frame.sort(keys)
    visits = ordered.group_by(who, when, maintain_order=True).agg(
        pl.col(r.outcome).mean(), *[pl.col(c).first() for c in context])
    count = visits[who].n_unique()
    if count > 2000:
        raise Refusal("Compare at most 2,000 people in one report.")
    rows, spans = [], set()
    for i, g in enumerate(visits.partition_by(who, maintain_order=True)):
        if len(g) < 2:
            raise Refusal("Each person needs at least two distinct visits.")
        first, last = g[r.outcome][0], g[r.outcome][-1]
        spans.add(g[when][-1] - g[when][0])
        rows.append([str(g[who][0]), len(g), str(g[when][0]), str(g[when][-1]), first, last, last - first,
                     *[v for c in context for v in (g[c][0], g[c][-1])]])
        if i % 50 == 0:
            tick(i / count)
    changes = np.array([row[6] for row in rows])
    if not np.isfinite(changes).all():
        raise Refusal("Change exceeds the numeric range.")
    label = "percentage points" if unit == "%" else unit
    result = s.statistic("descriptive.sample", [label], values=changes.tolist())
    caution = ["Each person counts once. Trials at one visit are averaged. Observed change alone cannot identify a cause or establish meaningful change."]
    if context:
        caution.append("Linked measurements are shown at both visits. No adjustment or body-mass scaling is assumed.")
    interval = _mean_ci(s, changes, label) if len(spans) == 1 and count >= 3 and changes.std() > 0 else (None, None)
    if interval[0] is None:
        caution.append("Interval withheld. It needs equal follow-up, variation and at least three independent people.")
    else:
        caution.append("The t interval assumes independent people and approximately normal changes.")
    head = ["Person", "Visits", "First time", "Last time", "First", "Last", "Change",
            *[f"{which} {s.label(c)}" for c in context for which in ("First", "Last")]]
    return _done(f"Observed mean change in {r.outcome} across {count} people was {_fmt(result['mean'])} {label}.",
                 [table(f"Change ({label})", ["People", "Mean", "SD", "Low 95%", "High 95%"],
                        [[count, result["mean"], result["sd"], *interval]]),
                  table(s.label(r.outcome), head, rows)], 0, caution, policy="visits/equal-person-v1", persons=count)


class Trace(Request):
    """Summarize processed force or velocity windows. Set subject, trial, time and protocol. State the maximum permissible sample gap in seconds."""
    method: Literal["trace"] = "trace"
    outcome: Ref
    maximum_gap_seconds: float


def trace(s, r: Trace, tick):
    from .analyse import _done, table

    trial = role(s.columns, "trial")
    if not trial:
        raise Refusal("Identify each processed window with a trial column.")
    who, when = _aligned(s, r.outcome, trial)
    unit, clock = s.columns[r.outcome]["unit"], s.columns[s.number(when)]["unit"]
    if clock not in ("s", "ms") or unit not in ("N", "m/s"):
        raise Refusal("Use seconds or milliseconds with force in N or velocity in m/s.")
    if r.maximum_gap_seconds <= 0:
        raise Refusal("Set a positive maximum gap in seconds.")
    session = "session_id" if "session_id" in s.columns else None
    group = [who, trial]
    if session:
        if session in (who, trial, when, r.outcome):
            raise Refusal("Use a separate session identifier.")
        ids = s.frame[session]
        if ids.null_count() or (ids.cast(pl.String).str.strip_chars() == "").any():
            raise Refusal("Complete the session identifiers before analysis.")
        group.insert(1, session)
    if s.frame.select(group).n_unique() > 1000:
        raise Refusal("Summarize at most 1,000 processed windows at once.")
    windows = s.frame.partition_by(group, maintain_order=True)
    rows, bounds = [], set()
    for i, g in enumerate(windows):
        # Input order is acquisition order. Do not sort away clock resets.
        seconds = g[when].cast(pl.Float64).to_numpy() / (1000 if clock == "ms" else 1)
        series = g[r.outcome].to_numpy()
        result = s.statistic("simulation.window", ["s", unit], times=seconds.tolist(), values=series.tolist(),
                             maximum_gap=float(np.nextafter(r.maximum_gap_seconds, np.inf)))
        person, key = str(g[who][0]), str(g[trial][0])
        s.providers[-1].update(person=person, trial=key)
        if session:
            s.providers[-1]["session"] = str(g[session][0])
        bounds.add((seconds[0], seconds[-1]))
        rows.append([*[str(g[k][0]) for k in group], result["n"], float(seconds[0]), float(seconds[-1]),
                     result["sample_mean"], result["time_mean"], result["time_rms"], result["time_integral"]])
        tick((i + 1) / len(windows))
    integral = "Impulse (N s)" if unit == "N" else "Signed displacement (m)"
    result = table(s.label(r.outcome), ["Person", *(["Session"] if session else []), "Trial", "Samples", "Start (s)", "End (s)", "Sample mean",
                                        "Time mean", "Time RMS", integral], rows)
    cautions = ["Piecewise-linear interpolation within each window. No filtering, baseline correction or extrapolation.",
                "Samples within a trace are dependent. No independent-person interval is inferred."]
    if len(bounds) > 1:
        cautions.append("Window endpoints differ. Do not compare totals across unequal windows.")
    return _done(f"Summarized {len(rows)} observed windows of {r.outcome} in {unit}.", [result], 0, cautions,
                 policy="processed-window/linear-v1", aligned_endpoints=len(bounds) == 1)
