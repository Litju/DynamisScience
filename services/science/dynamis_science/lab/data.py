"""Dated tests and training exposures: import, checks, and the daily series a model consumes.

Rows that fail a check are set aside and listed, never repaired silently. Missing exposure is not
zero exposure: ``unknown`` sessions block calibration until the researcher chooses how to treat them.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from .response import MIN_OBSERVATIONS, Refusal, Series

MAX_BYTES = 200 * 1024**2
ORIGINS = ("SYNTHETIC", "EMPIRICAL", "UNSTATED")
HABITUAL_DAYS = 28
STATUSES = ("performed", "missed", "unknown")
MIN_SESSIONS_FOR_MEAN = 3
MAX_UNKNOWN = 0.10
MAX_RPE, MAX_MINUTES = 10, 600   # a session above either is a typing error or another scale

# canonical unit, conversions to it, and the range outside which a value is set aside for review
METRICS = {
    "CMJ_HEIGHT": ("Countermovement jump height", "cm", {"cm": 1, "m": 100, "in": 2.54}, (5, 120)),
    "IMTP_PEAK_FORCE": ("Isometric mid-thigh pull peak force", "N", {"N": 1, "kN": 1000}, (300, 9000)),
    "MEAN_VELOCITY": ("Mean concentric velocity at a fixed load", "m/s", {"m/s": 1, "cm/s": 0.01}, (0.05, 3)),
    "E1RM": ("Estimated one-repetition maximum", "kg", {"kg": 1, "lb": 0.45359237}, (10, 500)),
}
LABELS = {"CMJ_HEIGHT": "Jump height", "IMTP_PEAK_FORCE": "Peak pull force", "MEAN_VELOCITY": "Bar velocity", "E1RM": "Estimated 1RM"}
DOSES = {
    "volume_load": ("Volume load", "kg", "sets x reps x load, performed sets"),
    "session_rpe": ("Session RPE load", "AU", "session RPE x minutes"),
    "sets": ("Performed sets", "sets", "count of performed sets"),
}
TESTS = {"athlete": ("athlete", "athlete_id", "subject", "subject_id", "participant", "player"),
         "date": ("date", "test_date", "session_date", "day"), "metric": ("metric", "test", "measure", "variable"),
         "value": ("value", "result", "score"), "unit": ("unit", "units"), "trial": ("trial", "trial_number", "rep", "attempt")}
EXPOSURES = {"athlete": TESTS["athlete"], "date": TESTS["date"], "status": ("status", "completion", "state"),
             "sets": ("sets", "set_count"), "reps": ("reps", "repetitions"), "load_kg": ("load_kg", "load", "weight_kg"),
             "minutes": ("minutes", "duration_min", "duration"), "rpe": ("rpe", "session_rpe", "srpe"),
             "activity": ("activity", "session_type", "type")}
ROSTER = {"athlete": TESTS["athlete"]}
INJURIES = {"athlete": TESTS["athlete"], "date": ("date", "injured", "injury_date", "date_injured", "start"),
            "returned": ("returned", "return_date", "date_returned", "available_again", "end"),
            "setting": ("setting", "occasion", "activity", "during"), "kind": ("kind", "type", "injury", "injury_type", "diagnosis", "location")}
SETTINGS = {"training": "training", "practice": "training", "session": "training", "match": "match", "game": "match", "competition": "match"}
NO_LIFTING = ("match", "game", "pitch", "field", "run", "running", "conditioning", "swim", "bike")  # activities with no volume load
REQUIRED = {"roster": ("athlete",), "injuries": ("athlete", "date"), "tests": ("athlete", "date", "metric", "value", "unit"), "exposures": ("athlete", "date", "status")}


def label(metric: str) -> str:
    return LABELS.get(metric, metric.replace("_", " ").capitalize())


def read(path: str | Path, part: str | None = None, *, preserve_text=False) -> tuple[pl.DataFrame, bytes]:
    path = Path(path)
    if not path.is_file():
        raise Refusal(f"{path.name} is not a readable file.")
    if path.stat().st_size > MAX_BYTES:
        raise Refusal(f"{path.name} is larger than {MAX_BYTES // 1024**2} MiB.")
    return read_bytes(path.read_bytes(), path.name, part, preserve_text=preserve_text)


def read_bytes(raw: bytes, name: str, part: str | None = None, *, preserve_text=False) -> tuple[pl.DataFrame, bytes]:
    kind = Path(name).suffix.lower()
    try:
        if kind in (".csv", ".tsv", ".txt"):
            sample = raw[:4096].decode("utf-8-sig", "replace").splitlines()[0] if raw else ""
            separator = max(",;\t", key=sample.count)
            return pl.read_csv(raw, separator=separator, infer_schema_length=None, infer_schema=not preserve_text), raw
        if kind == ".parquet":
            return pl.read_parquet(io.BytesIO(raw)), raw
        if kind == ".xlsx":
            return pl.read_excel(io.BytesIO(raw), engine="openpyxl", **(dict(sheet_name=part) if part else {})), raw
    except Exception as error:
        raise Refusal(f"{name} could not be read as {kind[1:]}: {error}") from error
    raise Refusal(f"{kind or 'This file type'} is not supported. Use CSV, TSV, Parquet or XLSX.")


def propose_mapping(frame: pl.DataFrame, role: str) -> dict[str, str]:
    columns = {re.sub(r"[^a-z0-9]+", "_", c.strip().lower()).strip("_"): c for c in frame.columns}
    fields = dict(tests=TESTS, exposures=EXPOSURES, roster=ROSTER, injuries=INJURIES)[role]
    return {field: columns[name] for field, names in fields.items() if (name := next((n for n in names if n in columns), None))}


def _day(value) -> date | None:
    if isinstance(value, date):
        return date(value.year, value.month, value.day)
    match = re.fullmatch(r"\s*(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?", str(value or ""))
    try:
        return date(*map(int, match.groups())) if match else None
    except ValueError:
        return None


def _number(value) -> float | None:
    try:
        number = float(value)
        return number if np.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def normalise(frame: pl.DataFrame, role: str, mapping: dict[str, str]) -> tuple[pl.DataFrame, list[dict]]:
    """Canonical rows and the list of source rows set aside, with reasons."""
    missing = [f for f in REQUIRED[role] if f not in mapping]
    if missing:
        raise Refusal(f"Map the {', '.join(missing)} column{'s' if len(missing) > 1 else ''} before importing {role}.")
    if unknown := [c for c in mapping.values() if c not in frame.columns]:
        raise Refusal(f"Column {unknown[0]!r} is not in this file.")
    rows, aside, seen = [], [], set()
    block, current, earlier = None, {}, {}   # rows of this athlete-day, and of the ones before it in the file
    for number, source in enumerate(frame.iter_rows(named=True), start=2):
        get = lambda field: source[mapping[field]] if field in mapping else None  # noqa: E731
        athlete, day = str(get("athlete") or "").strip(), _day(get("date"))
        reason = "no athlete" if not athlete else "date is not YYYY-MM-DD" if day is None else None
        if not reason:
            # Equal rows side by side are normal in a set-by-set log. The same row in a later block, or a whole session twice, is a copy.
            if (athlete, day) != block:
                earlier |= current
                block, current = (athlete, day), {}
            content = tuple(map(str, source.values()))
            whole = role == "exposures" and all(_number(get(f)) is None for f in ("sets", "reps", "load_kg"))
            copied = earlier.get(content) or (current.get(content) if whole else None)
            current.setdefault(content, number)
            reason = f"the same as row {copied}" if copied else None
        if role == "tests" and not reason:
            metric, unit = str(get("metric") or "").strip().upper().replace(" ", "_"), str(get("unit") or "").strip()
            value, trial = _number(get("value")), _number(get("trial"))
            definition = METRICS.get(metric)
            key = (athlete, day, metric, trial)
            if value is None:
                reason = "value is missing or not a finite number"
            elif not metric or not unit:
                reason = "metric or unit is missing"
            elif definition and unit not in definition[2]:
                reason = f"unit {unit} is not a known unit of {metric}"
            elif trial is not None and key in seen:
                reason = "duplicate athlete, date, metric and trial"
            else:
                if definition:
                    value, unit = value * definition[2][unit], definition[1]
                    if not definition[3][0] <= value <= definition[3][1]:
                        reason = f"value {value:g} {unit} is outside the plausible range"
                if not reason:
                    seen.add(key)
                    rows.append(dict(athlete=athlete, date=day, metric=metric, value=value, unit=unit, trial=trial, row=number))
        elif not reason:
            status = str(get("status") or "").strip().lower()
            status = {"completed": "performed", "done": "performed", "partial": "performed", "skipped": "missed",
                      "": "unknown"}.get(status, status)
            values = {f: _number(get(f)) for f in ("sets", "reps", "load_kg", "minutes", "rpe")}
            if status not in STATUSES:
                reason = f"status {status!r} is not performed, missed or unknown"
            elif any(v is not None and v < 0 for v in values.values()):
                reason = "negative training quantity"
            elif (values["rpe"] or 0) > MAX_RPE:
                reason = f"session RPE {values['rpe']:g} is above {MAX_RPE}"
            elif (values["minutes"] or 0) > MAX_MINUTES:
                reason = f"{values['minutes']:g} minutes is longer than {MAX_MINUTES}"
            else:
                rows.append(dict(athlete=athlete, date=day, status=status, activity=str(get("activity") or "").strip().lower(), **values, row=number))
        if reason:
            aside.append(dict(row=number, reason=reason))
    if not rows:
        raise Refusal(f"No usable {role} rows. First problem: {aside[0]['reason'] if aside else 'the file is empty'}.")
    schema = {"athlete": pl.String, "date": pl.Date, "row": pl.Int64}
    schema |= ({"metric": pl.String, "value": pl.Float64, "unit": pl.String, "trial": pl.Float64} if role == "tests" else
               {"status": pl.String, "activity": pl.String, **{f: pl.Float64 for f in ("sets", "reps", "load_kg", "minutes", "rpe")}})
    table = pl.DataFrame(rows, schema_overrides=schema)
    if role == "tests":
        mixed = table.group_by("metric").agg(pl.col("unit").n_unique()).filter(pl.col("unit") > 1)
        if len(mixed):
            raise Refusal(f"{mixed['metric'][0]} is recorded in more than one unit; convert it before importing.")
    return table.sort("athlete", "date", "row"), aside


def normalise_roster(frame: pl.DataFrame, mapping: dict[str, str]) -> pl.DataFrame:
    """One row per athlete; every other column is a possible grouping, numeric where all its values are."""
    if "athlete" not in mapping or mapping["athlete"] not in frame.columns:
        raise Refusal("Map the athlete column before importing the roster.")
    names = frame[mapping["athlete"]].cast(pl.String).str.strip_chars()
    if names.is_null().any() or (names == "").any() or names.n_unique() != len(names):
        raise Refusal("The roster needs exactly one row for each athlete.")
    out = {"athlete": names}
    for column in (c for c in frame.columns if c != mapping["athlete"]):
        text = frame[column].cast(pl.String).str.strip_chars()
        number = text.cast(pl.Float64, strict=False)
        key = re.sub(r"[^a-z0-9]+", "_", column.strip().lower()).strip("_")
        if not key or key in out:
            raise Refusal(f"Roster column {column!r} is unnamed or repeated.")
        out[key] = number if number.is_not_null().sum() == text.is_not_null().sum() and number.is_not_null().any() else text
    return pl.DataFrame(out).sort("athlete")


def normalise_injuries(frame: pl.DataFrame, mapping: dict[str, str], athletes: set[str]) -> tuple[pl.DataFrame, list[dict]]:
    """One row per injury. No return date means still out; a setting other than training or a match is "other"."""
    if missing := [f for f in REQUIRED["injuries"] if mapping.get(f) not in frame.columns]:
        raise Refusal(f"Map the {' and '.join(missing)} column before importing injuries.")
    rows, aside, seen = [], [], set()
    for number, source in enumerate(frame.iter_rows(named=True), start=2):
        get = lambda field: source.get(mapping.get(field))  # noqa: E731
        athlete, day, back = str(get("athlete") or "").strip(), _day(get("date")), _day(get("returned"))
        given = str(get("returned") if get("returned") is not None else "").strip()
        reason = ("no athlete" if not athlete else f"{athlete} has no training records" if athlete not in athletes else "date is not YYYY-MM-DD" if day is None
                  else "return date is not YYYY-MM-DD" if given and back is None else "the return is before the injury" if back and back < day
                  else "the same athlete and date twice" if (athlete, day) in seen else None)
        if reason:
            aside.append(dict(row=number, reason=reason))
            continue
        seen.add((athlete, day))
        rows.append(dict(athlete=athlete, date=day, returned=back, setting=SETTINGS.get(str(get("setting") or "").strip().lower(), "other"),
                         kind=str(get("kind") or "").strip().capitalize() or "Not stated", row=number))
    if frame.height and not rows:
        raise Refusal(f"No usable injury rows. First problem: {aside[0]['reason']}.")
    return pl.DataFrame(rows, schema=NO_INJURIES.schema).sort("athlete", "date"), aside


NO_INJURIES = pl.DataFrame(schema=dict(athlete=pl.String, date=pl.Date, returned=pl.Date, setting=pl.String, kind=pl.String, row=pl.Int64))


def daily_dose(exposures: pl.DataFrame, dose: str) -> pl.DataFrame:
    """One row per athlete-day: summed performed dose, and whether any session that day is unresolved."""
    if dose not in DOSES:
        raise Refusal(f"Choose a dose from {', '.join(DOSES)}.")
    amount = {"volume_load": pl.col("sets") * pl.col("reps") * pl.col("load_kg"),
              "session_rpe": pl.col("rpe") * pl.col("minutes"), "sets": pl.col("sets")}[dose]
    if dose != "session_rpe":  # a pitch session with no lifting is zero volume load, not a missing one
        nothing = pl.col("activity").is_in(NO_LIFTING) & pl.all_horizontal(pl.col("sets", "reps", "load_kg").is_null())
        amount = pl.when(nothing).then(0.0).otherwise(amount)
    done = pl.col("status") == "performed"
    return (exposures.with_columns(amount=pl.when(done).then(amount).when(pl.col("status") == "missed").then(0.0))
            .group_by("athlete", "date").agg(dose=pl.col("amount").sum(), unresolved=pl.col("amount").is_null().any(),
                                             missed=(pl.col("status") == "missed").all()).sort("athlete", "date"))


@dataclass(frozen=True)
class AthleteSeries:
    series: Series          # relative dose, as the model sees it
    start: date
    dose: np.ndarray        # daily dose in its own units
    habitual: float         # mean daily dose over the first HABITUAL_DAYS
    trials: list[int]
    within_session_sd: float | None
    unit: str
    assumptions: list[str]
    unresolved_days: int

    @property
    def now(self) -> date:
        return self.start + timedelta(days=len(self.dose))

    def support(self) -> dict:
        """Observed range of 7- and 28-day mean daily dose; plans outside it are extrapolation."""
        out = {}
        for window in (7, 28):
            mean = np.convolve(self.dose, np.ones(window) / window, mode="valid")
            out[str(window)] = [float(mean.min()), float(mean.max())]
        return out


def athlete_series(tests: pl.DataFrame, exposures: pl.DataFrame, athlete: str, metric: str, dose: str,
                   unknown: str = "refuse") -> AthleteSeries:
    """Align one athlete's training and tests on whole days, or refuse with the reason."""
    if unknown not in ("refuse", "session_mean"):
        raise Refusal("Unknown sessions can be refused or given the athlete's usual training day.")
    mine = daily_dose(exposures.filter(pl.col("athlete") == athlete), dose)
    scores = tests.filter((pl.col("athlete") == athlete) & (pl.col("metric") == metric))
    name = METRICS[metric][0].lower() if metric in METRICS else metric
    if not len(mine):
        raise Refusal(f"{athlete} has no training records.")
    if not len(scores):
        raise Refusal(f"{athlete} has no {name} tests.")
    start, last_training, last_test = mine["date"].min(), mine["date"].max(), scores["date"].max()
    outside = len(scores.filter(pl.col("date") < start).select("date").unique())
    scores = scores.filter(pl.col("date") >= start)
    session = scores.group_by("date").agg(pl.col("value").mean(), pl.len().alias("n"), sd=pl.col("value").std()).sort("date")
    assumptions = ["Days with no training record between the first and last record are rest days.",
                   f"Training before the record matched the mean of its first {HABITUAL_DAYS} days.",
                   "Training on a test day cannot affect that day's test."]
    if (gap := (last_test - last_training).days) > 7:
        raise Refusal(f"Training records stop {gap} days before the last test. Import the missing training or remove later tests.")
    if len(session) < MIN_OBSERVATIONS:
        raise Refusal(f"{athlete} has {len(session)} test days for {name} within the training record; at least {MIN_OBSERVATIONS} are needed.")
    if session["value"].mean() <= 0:
        raise Refusal(f"{athlete}'s {name} averages zero or less; the model needs an outcome that is above zero.")
    days = max((last_training - start).days, (last_test - start).days) + 1
    if days < 2 * HABITUAL_DAYS:
        raise Refusal(f"Training records span {days} days; at least {2 * HABITUAL_DAYS} are needed.")
    values = np.zeros(days)
    unresolved = [(r["date"] - start).days for r in mine.iter_rows(named=True) if r["unresolved"]]
    for row in mine.iter_rows(named=True):
        values[(row["date"] - start).days] = row["dose"]
    if unresolved:
        if unknown == "refuse":
            raise Refusal(f"{len(unresolved)} training days have an unknown {DOSES[dose][0].lower()}. Resolve them, "
                          "or choose to use the athlete's usual training day.")
        if len(unresolved) > MAX_UNKNOWN * len(mine):
            raise Refusal(f"{len(unresolved)} of {len(mine)} training days are unknown, above the {MAX_UNKNOWN:.0%} limit for filling in.")
        # from the first days only, so that later training cannot leak into the forecasts that check the model
        known = values[np.setdiff1d(np.flatnonzero(values[:HABITUAL_DAYS] > 0), unresolved)]
        if len(known) < MIN_SESSIONS_FOR_MEAN:
            raise Refusal(f"Too few known sessions in the first {HABITUAL_DAYS} days to estimate a usual training day.")
        values[unresolved] += known.mean()
        assumptions.append(f"Unknown sessions on {len(unresolved)} days were given the athlete's mean training day of the first {HABITUAL_DAYS} days.")
    habitual = float(values[:HABITUAL_DAYS].mean())
    if habitual <= 0:
        raise Refusal(f"No {DOSES[dose][0].lower()} in the first {HABITUAL_DAYS} days, so there is no habitual dose to compare with.")
    if outside:
        assumptions.append(f"{outside} test days before the first training record were left out.")
    repeated = session.filter(pl.col("n") > 1)
    within = float(np.sqrt(np.average(repeated["sd"].to_numpy() ** 2, weights=repeated["n"].to_numpy() - 1))) if len(repeated) else None
    day = np.array([(d - start).days for d in session["date"]])
    return AthleteSeries(Series(values / habitual - 1, day, session["value"].to_numpy()), start, values, habitual,
                         session["n"].to_list(), within, scores["unit"][0], assumptions, len(unresolved))
