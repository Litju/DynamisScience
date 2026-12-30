"""General research tables: any subjects, any measurements, any times. Not tied to a sport.

A sheet is one immutable revision: typed columns with roles and units, where they came from, and what was set aside.
Every change makes a new revision that names its parent and the exact steps, so it can be repeated or undone.
A missing value stays missing. It is never read as zero.
"""
from __future__ import annotations

import ast
import io
import re
import threading
from datetime import date, datetime
from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field

from .response import Refusal
from .squad import Request

MAX_ROWS, MAX_COLUMNS, MAX_CELLS = 2_000_000, 500, 20_000_000
MAX_ANSWER, SQL_SECONDS, SQL_MEMORY = 200_000, 20, "1GB"
TYPES = Literal["number", "integer", "category", "date", "datetime", "boolean"]
ROLES = Literal["subject", "time", "group", "condition", "trial", "outcome", "exposure", "covariate", "protocol", "note"]
BOOLEAN_VALUES = {"true": True, "yes": True, "1": True, "false": False, "no": False, "0": False}
POLARS = dict(number=pl.Float64, integer=pl.Int64, category=pl.String, date=pl.Date, datetime=pl.Datetime("us"), boolean=pl.Boolean)
UNITS = {  # quantity -> unit -> size in the quantity's base unit; degrees Celsius and Fahrenheit also have an offset
    "length": {"m": 1, "cm": 0.01, "mm": 0.001, "km": 1000, "in": 0.0254, "ft": 0.3048}, "mass": {"kg": 1, "g": 0.001, "lb": 0.45359237},
    "time": {"s": 1, "ms": 0.001, "min": 60, "h": 3600, "day": 86400}, "force": {"N": 1, "kN": 1000, "kgf": 9.80665}, "speed": {"m/s": 1, "cm/s": 0.01, "km/h": 1 / 3.6},
    "power": {"W": 1, "kW": 1000}, "energy": {"J": 1, "kJ": 1000, "kcal": 4184}, "angle": {"deg": 1, "rad": 57.29577951308232}, "torque": {"N·m": 1},
    "rate": {"bpm": 1, "Hz": 60}, "share": {"%": 0.01, "ratio": 1}, "temperature": {"°C": 1, "°F": 5 / 9}, "power per mass": {"W/kg": 1}, "oxygen uptake": {"mL/kg/min": 1},
}
QUANTITY = {unit: quantity for quantity, units in UNITS.items() for unit in units}
Name = Annotated[str, Field(min_length=1, max_length=80)]
Ref = Annotated[str, Field(min_length=1, max_length=80, json_schema_extra=dict(ref="column"))]     # an existing column
Other = Annotated[str, Field(json_schema_extra=dict(ref="sheet"))]
Value = float | int | bool | str


class Column(Request):
    type: TYPES
    role: ROLES | None = None
    unit: Annotated[str, Field(max_length=30)] | None = None
    label: Annotated[str, Field(max_length=120)] | None = None


class Condition(Request):
    column: Ref
    op: Literal["is", "is_not", "less", "at_most", "more", "at_least", "in", "not_in", "missing", "present"]
    value: Value | list[Value] | None = None


# steps -----------------------------------------------------------------------------------------------

class Rename(Request):
    do: Literal["rename"] = "rename"
    column: Ref
    to: Name


class Describe(Request):
    """Set what a column means: its type, role, unit or label. Changing a unit here states it; it does not convert values."""
    do: Literal["describe"] = "describe"
    column: Ref
    type: TYPES | None = None
    role: ROLES | Literal["none"] | None = None
    unit: Annotated[str, Field(max_length=30)] | None = None
    label: Annotated[str, Field(max_length=120)] | None = None


class Convert(Request):
    do: Literal["convert"] = "convert"
    column: Ref
    to: Name


class Filter(Request):
    """Keep the rows that meet every condition."""
    do: Literal["filter"] = "filter"
    keep: Annotated[list[Condition], Field(min_length=1, max_length=20)]


class Exclude(Request):
    """Remove the rows that meet every condition, and record why."""
    do: Literal["exclude"] = "exclude"
    where: Annotated[list[Condition], Field(min_length=1, max_length=20)]
    reason: Annotated[str, Field(min_length=3, max_length=300)]


class Derive(Request):
    """A new column from a formula, such as ``peak_force / body_mass``. Names with spaces go in backticks."""
    do: Literal["derive"] = "derive"
    name: Name
    formula: Annotated[str, Field(min_length=1, max_length=500)]
    unit: Annotated[str, Field(max_length=30)] | None = None
    role: ROLES | None = None


class Across(Request):
    """A new column that looks along each subject's own rows in time order."""
    do: Literal["across"] = "across"
    column: Ref
    name: Name
    how: Literal["previous", "change", "change_from_first", "percent_of_first", "running_total", "running_mean", "days_since_previous"]
    rows: Annotated[int, Field(ge=2, le=400)] = 7     # only for running_mean


class Recode(Request):
    """Replace values, for example to bring two spellings of one subject together."""
    do: Literal["recode"] = "recode"
    column: Ref
    values: Annotated[dict[str, str], Field(min_length=1, max_length=2000)]


class Fill(Request):
    """Give missing values one stated value. The reason is kept with the data."""
    do: Literal["fill"] = "fill"
    column: Ref
    value: Value
    reason: Annotated[str, Field(min_length=3, max_length=300)]


class Combine(Request):
    """Add the columns of another sheet where the key columns match. A key may not repeat in the other sheet."""
    do: Literal["combine"] = "combine"
    sheet: Other
    on: Annotated[list[Ref], Field(min_length=1, max_length=6)]
    unmatched: Literal["keep", "drop"] = "keep"


class Stack(Request):
    """Add the rows of another sheet with the same columns and units."""
    do: Literal["stack"] = "stack"
    sheet: Other


class Longer(Request):
    """Turn several columns of one kind into rows: one column of names, one of values."""
    do: Literal["longer"] = "longer"
    columns: Annotated[list[Ref], Field(min_length=2, max_length=200)]
    names: Name
    values: Name


class Summary(Request):
    column: Ref
    how: Literal["mean", "sd", "median", "min", "max", "sum", "count", "first", "last"]
    name: Name


class Summarise(Request):
    """One row for each combination of the ``by`` columns."""
    do: Literal["summarise"] = "summarise"
    by: Annotated[list[Ref], Field(min_length=1, max_length=6)]
    values: Annotated[list[Summary], Field(min_length=1, max_length=50)]


class Sort(Request):
    do: Literal["sort"] = "sort"
    by: Annotated[list[Ref], Field(min_length=1, max_length=6)]
    descending: bool = False


class Keep(Request):
    do: Literal["keep"] = "keep"
    columns: Annotated[list[Ref], Field(min_length=1, max_length=MAX_COLUMNS)]


Step = Annotated[Rename | Describe | Convert | Filter | Exclude | Derive | Across | Recode | Fill | Combine | Stack | Longer | Summarise | Sort | Keep, Field(discriminator="do")]


# requests --------------------------------------------------------------------------------------------

class ForceChannel(Request):
    source: Ref
    unit: Literal["N", "kN", "lbf"]


class ForceRecording(Request):
    """Source columns and acquisition declarations. No device or protocol registration is implied."""
    subject: Ref | None = None
    session: Ref | None = None
    trial: Ref | None = None
    constants: dict[Literal["subject_id", "session_id", "trial_id"], Name] = Field(default_factory=dict)
    clock: Ref
    clock_unit: Literal["s", "ms", "sample"]
    sampling_hz: float | None = Field(default=None, gt=0)
    channels: dict[Literal["force_z_n", "force_left_n", "force_right_n", "force_combined_n"], ForceChannel] = Field(min_length=1)
    instrument: Name
    protocol: Name
    calibration: Annotated[str, Field(min_length=1, max_length=300)]
    orientation: Annotated[str, Field(min_length=1, max_length=300)]


class ReadFile(Request):
    """Look at a file before it is brought in: proposed types, roles and units, and the first rows. Stores nothing."""
    path: str
    force: ForceRecording | None = None
    part: str | None = None      # the worksheet of an Excel file


class AddSheet(Request):
    """Bring in a CSV, Excel or Parquet file as a typed sheet. The original file is kept unchanged."""
    path: str
    name: Name
    part: str | None = None
    columns: dict[Name, Column] | None = None    # left out: the proposal is used
    force: ForceRecording | None = None
    force_review: str | None = None
    origin: Literal["SYNTHETIC", "EMPIRICAL", "UNSTATED"] = "UNSTATED"
    rights: Annotated[str, Field(max_length=500)] = ""
    allow_export: bool = Field(default=False, strict=True)


class Acquisition(Request):
    """Exact recording identity in an immutable sheet revision."""
    sheet: str
    subject: Name
    session: Name
    trial: Name


class ViewSheet(Request):
    """Rows of a sheet, and a quality report for every column."""
    sheet: str
    offset: Annotated[int, Field(ge=0)] = 0
    limit: Annotated[int, Field(ge=0, le=1000)] = 100
    waveform_trial: Name | None = None
    acquisition: Acquisition | None = None
    where: list[Condition] = []
    by: Name | None = None
    descending: bool = False


class ChangeSheet(Request):
    """Apply steps to a sheet and keep the result as a new revision. The earlier revision stays as it was."""
    sheet: str
    steps: Annotated[list[Step], Field(min_length=1, max_length=50)]
    name: Name | None = None     # a new name starts a new sheet


class RestoreSheet(Request):
    """Make an earlier revision current again. Nothing is deleted."""
    sheet: str
    name: Name


class QuerySheets(Request):
    """Ask sheets a question in SQL (read only), for example ``SELECT site, avg(torque) FROM t GROUP BY site``."""
    sheets: Annotated[dict[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,30}$")], str], Field(min_length=1, max_length=8)]
    sql: Annotated[str, Field(min_length=6, max_length=10_000)]
    limit: Annotated[int, Field(ge=1, le=1000)] = 200


class SaveQuery(Request):
    """Keep the answer to an SQL question as a new sheet that names its sources."""
    sheets: Annotated[dict[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,30}$")], str], Field(min_length=1, max_length=8)]
    sql: Annotated[str, Field(min_length=6, max_length=10_000)]
    name: Name


class ExportSheet(Request):
    """Write a sheet to CSV, Excel or Parquet, with a second file that explains its columns, units and history."""
    sheet: str
    path: str


# reading ---------------------------------------------------------------------------------------------

HINTS = {"subject": ("subject", "participant", "athlete", "person", "patient", "player", "id", "subject_id", "participant_id", "athlete_id"), "time": ("date", "time", "day", "week", "visit", "session", "timestamp"),
         "group": ("group", "sex", "site", "team", "club", "arm", "position", "role"), "condition": ("condition", "treatment", "phase", "limb", "side"), "trial": ("trial", "rep", "repetition", "attempt")}
MISSING = {"", "na", "n/a", "nan", "null", "none", "-", "."}


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def _values(series: pl.Series, kind: str, *, legacy_time: bool = False) -> tuple[pl.Series, pl.Series]:
    """(values in the declared type, which source cells were present but could not be read)."""
    if series.dtype == POLARS[kind]:
        return series, pl.Series([False] * len(series), dtype=pl.Boolean) if kind != "number" else ~(series.is_finite().fill_null(True))
    if series.dtype.is_numeric() or series.dtype == pl.Boolean:
        if kind == "category":
            whole = series.dtype.is_float() and bool((series.drop_nulls() % 1 == 0).all())
            return (series.cast(pl.Int64) if whole else series).cast(pl.String), pl.Series([False] * len(series), dtype=pl.Boolean)
        if kind in ("number", "integer") and series.dtype != pl.Boolean:
            out = series.cast(pl.Float64)
            bad = out.is_not_null() & ~(out.is_finite() & ((out % 1 == 0) if kind == "integer" else True)).fill_null(True)
            return pl.select(pl.when(~bad).then(out)).to_series().cast(POLARS[kind]), bad
    text = (series.dt.to_string("iso") if series.dtype.is_temporal() else series.cast(pl.String)).str.strip_chars()
    text = pl.select(pl.when(~text.str.to_lowercase().is_in(sorted(MISSING))).then(text)).to_series()
    if kind == "category":
        return text, pl.Series([False] * len(series), dtype=pl.Boolean)
    if kind in ("number", "integer"):
        out = text.cast(pl.Float64, strict=False)
        fine = out.is_finite() & ((out % 1 == 0) if kind == "integer" else True)
        out = pl.select(pl.when(fine).then(out)).to_series().cast(POLARS[kind])
    elif kind == "date":
        dates = text.str.slice(0, 10) if legacy_time else text
        out = dates.str.to_date("%Y-%m-%d", strict=False)
    elif kind == "datetime":
        times = text.str.replace("T", " ")
        if legacy_time:
            times = times.str.replace(r"^(\d{4}-\d{2}-\d{2})$", "${1} 00:00:00")
        else:
            # Do not merge distinct instants at the stored microsecond precision.
            times = pl.select(pl.when(~times.str.contains(r"\.\d{6}\d*[1-9]")).then(times)).to_series()
        times = times.str.replace(r"^(\S+ \d{2}:\d{2})$", "${1}:00")
        out = times.str.to_datetime("%Y-%m-%d %H:%M:%S%.f", strict=False)
        if not legacy_time:
            zoned = times.str.to_datetime("%Y-%m-%d %H:%M:%S%.f%#z", strict=False)
            if zoned.is_not_null().any():
                # An offset is required for every instant in a zoned column.
                # The source blob keeps the original offset and text.
                out = zoned
    else:
        out = text.str.to_lowercase().replace_strict(BOOLEAN_VALUES, default=None, return_dtype=pl.Boolean)
    return out, text.is_not_null() & out.is_null()


def propose(frame: pl.DataFrame) -> dict[str, dict]:
    """A type, role and unit for every column. A proposal only: the person decides."""
    out, taken = {}, set()
    for column in frame.columns:
        series, plain = frame[column], _plain(column)
        filled = series.drop_nulls()
        kind = "category"
        for candidate in ("integer", "number", "date", "datetime"):
            if not len(filled) or (filled.dtype.is_numeric() and candidate.startswith("date")):
                continue
            values, bad = _values(series, candidate)
            if values.drop_nulls().len() and not bad.any():
                kind = candidate
                break
        if series.dtype == pl.Boolean:
            kind = "boolean"
        unit = next((u for u in QUANTITY if re.search(rf"[\[(]\s*{re.escape(u)}\s*[\])]\s*$", column) or (kind in ("number", "integer") and _plain(u) and plain.endswith(("_" + _plain(u), "_" + _plain(u).replace("_", ""))))), None)
        role = next((r for r, words in HINTS.items() if plain in words and r not in taken), None)
        if role == "time" and kind == "category":
            role = None
        if role in ("subject", "group", "condition") and kind in ("integer", "number"):
            kind = "category"       # a numbered person is a name, not a quantity
        if role:
            taken.add(role)
        out[column] = Column(type=kind, role=role, unit=unit if kind in ("number", "integer") else None).model_dump()
    return out


def admit(frame: pl.DataFrame, columns: dict[str, Column], *, legacy_time: bool = False) -> tuple[pl.DataFrame, list[dict]]:
    """Typed columns, plus every cell that could not be read as declared. Those cells become missing and are listed."""
    if not len(frame) or not columns:
        raise Refusal("There are no rows or no columns to bring in.")
    if len(frame) > MAX_ROWS or len(columns) > MAX_COLUMNS or len(frame) * len(columns) > MAX_CELLS:
        raise Refusal(f"A sheet holds at most {MAX_ROWS:,} rows, {MAX_COLUMNS} columns and {MAX_CELLS:,} cells.")
    if unknown := set(columns) - set(frame.columns):
        raise Refusal(f"Column {min(unknown)!r} is not in this file.")
    if "_row" in columns:
        raise Refusal("_row is kept for the row number in the file.")
    out, aside = {}, []
    for name, spec in columns.items():
        _check(name, spec)
        out[name], bad = _values(frame[name], spec.type, legacy_time=legacy_time)
        aside += [dict(row=int(i) + 2, column=name, value=str(frame[name][int(i)])[:80], reason=f"not a {spec.type}") for i in bad.arg_true()[:1000 - min(1000, len(aside))]]
    return pl.DataFrame(out).with_columns(pl.int_range(2, len(frame) + 2, dtype=pl.Int64).alias("_row")), aside


def _check(name: str, spec: Column) -> None:
    if spec.unit and spec.type not in ("number", "integer"):
        raise Refusal(f"{name} is not a number, so it cannot have a unit.")
    if spec.role == "time" and spec.type in ("category", "boolean"):
        raise Refusal(f"{name} cannot be the time: give it a date, a date and time, or a number such as days.")


# quality ---------------------------------------------------------------------------------------------

def one_protocol(frame: pl.DataFrame, columns: dict, named: set) -> None:
    """Values from different protocols or devices are not the same measurement. They may only be put side by side by a method that names the protocol."""
    for c, spec in columns.items():
        if spec["role"] == "protocol" and c not in named and c in frame.columns:
            kinds = frame[c].drop_nulls().unique().sort().to_list()
            if len(kinds) > 1:
                raise Refusal(f"{c} holds {len(kinds)} protocols ({', '.join(map(str, kinds[:4]))}). Their values may not be comparable. Keep one of them, or compare them with {c} as the group.")
            if kinds and frame[c].null_count():
                raise Refusal(f"{c} is not known for {frame[c].null_count()} rows. Keep only the rows with a known protocol.")


def role(columns: dict[str, dict], wanted: str) -> str | None:
    return next((n for n, c in columns.items() if c["role"] == wanted), None)


def bins(filled: pl.Series, kind: str, n: int = 16) -> list[int] | None:
    """How often values occur, for a small picture: equal steps from lowest to highest, or the most common categories first."""
    if not len(filled):
        return None
    if kind in ("category", "boolean"):
        return filled.value_counts(sort=True)["count"].head(n).to_list()
    v = filled.to_physical().to_numpy().astype(float)
    if kind == "integer" and v.max() - v.min() < n:   # one step per whole number, so no step is empty by construction
        return np.bincount((v - v.min()).astype(int)).tolist()
    return np.histogram(v, n)[0].tolist() if v.max() > v.min() else [len(v)]


def quality(frame: pl.DataFrame, columns: dict[str, dict]) -> dict:
    """What a person should look at before using these data. It changes nothing."""
    rows, issues = [], []
    for name, spec in columns.items():
        s = frame[name]
        filled = s.drop_nulls()
        row = dict(name=name, **spec, missing=int(s.null_count()), distinct=int(filled.n_unique()), bins=bins(filled, spec["type"]))
        if spec["type"] in ("number", "integer") and len(filled):
            v = filled.to_numpy().astype(float)
            q1, middle, q3 = np.quantile(v, [0.25, 0.5, 0.75])
            row |= dict(mean=float(v.mean()), sd=float(v.std(ddof=1)) if len(v) > 1 else None, low=float(v.min()), q1=float(q1), median=float(middle), q3=float(q3), high=float(v.max()), zeros=int((v == 0).sum()))
            far = (v < q1 - 3 * (q3 - q1)) | (v > q3 + 3 * (q3 - q1))
            if q3 > q1 and far.any():
                issues.append(dict(column=name, kind="far values", count=int(far.sum()), message=f"{int(far.sum())} value{'s' if far.sum() > 1 else ''} of {name} lie far from the rest, from {v[far].min():g} to {v[far].max():g}."))
            if spec["role"] in ("outcome", "exposure", "covariate") and not spec["unit"]:
                issues.append(dict(column=name, kind="no unit", count=1, message=f"{name} has no unit."))
        elif len(filled):
            row |= dict(low=str(filled.min()), high=str(filled.max()))
            if spec["type"] == "category":
                seen: dict[str, set] = {}
                for v in filled.unique().to_list():
                    seen.setdefault(_plain(v), set()).add(v)
                if twins := sorted(" / ".join(sorted(v)) for v in seen.values() if len(v) > 1):
                    issues.append(dict(column=name, kind="spelling", count=len(twins), message=f"{name} may hold one name in several spellings: {'; '.join(twins[:3])}."))
        if s.null_count():
            issues.append(dict(column=name, kind="missing", count=int(s.null_count()), message=f"{name} is missing in {int(s.null_count())} of {len(s)} rows."))
        if len(filled) > 1 and filled.n_unique() == 1:
            issues.append(dict(column=name, kind="constant", count=1, message=f"{name} never changes."))
        rows.append(row)
    keys = [n for r in ("subject", "time", "condition", "trial") if (n := role(columns, r))]
    if len(keys) > 1 and (repeated := int(frame.select(keys).is_duplicated().sum())):
        issues.append(dict(column=keys[0], kind="repeated", count=repeated, message=f"{repeated} rows share the same {', '.join(keys)}."))
    return dict(rows=len(frame), columns=rows, issues=issues)


# steps, carried out ----------------------------------------------------------------------------------

def condition(c: Condition, columns: dict[str, dict]) -> pl.Expr:
    if c.column not in columns and c.column != "_row":
        raise Refusal(f"There is no column {c.column!r}.")
    x, kind = pl.col(c.column), columns.get(c.column, dict(type="integer"))["type"]
    if c.op in ("missing", "present"):
        return x.is_null() if c.op == "missing" else x.is_not_null()

    def cast(value):
        try:
            if value is None or isinstance(value, list):
                raise ValueError
            if kind == "boolean":
                key = str(value).strip().lower()
                if key not in BOOLEAN_VALUES:
                    raise ValueError
                return BOOLEAN_VALUES[key]
            return {"date": lambda v: date.fromisoformat(str(v)), "datetime": lambda v: datetime.fromisoformat(str(v)), "category": str, "integer": float, "number": float}[kind](value)
        except ValueError:
            raise Refusal(f"{value!r} cannot be compared with {c.column}, which is a {kind}.") from None
    if c.op in ("in", "not_in"):
        if not isinstance(c.value, list):
            raise Refusal(f"Give a list of values for {c.column}.")
        found = pl.any_horizontal([x == cast(v) for v in c.value]) if c.value else pl.lit(False)
        return found if c.op == "in" else ~found
    value = cast(c.value)
    return {"is": x == value, "is_not": x != value, "less": x < value, "at_most": x <= value, "more": x > value, "at_least": x >= value}[c.op]


FUNCTIONS = {"log": lambda x: x.log(), "log10": lambda x: x.log10(), "exp": lambda x: x.exp(), "sqrt": lambda x: x.sqrt(), "abs": lambda x: x.abs()}


def formula(text: str, columns: dict[str, dict]) -> tuple[pl.Expr, set[str]]:
    """Arithmetic on number columns only. The text is parsed, never executed."""
    names: dict[str, str] = {}

    def hide(match):
        names[f"_c{len(names)}"] = match[1]
        return f"_c{len(names) - 1}"
    try:
        tree = ast.parse(re.sub(r"`([^`]+)`", hide, text.strip()), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise Refusal("This formula could not be read. Use columns, numbers, + - * / ** and parentheses.") from None
    used: set[str] = set()

    def units(a, b):
        ua, ub = a[1], b[1]
        if ua and ub and ua != ub:
            raise Refusal(f"This formula adds {ua} to {ub}. Convert one of them first.")
        return ua or ub

    def walk(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return pl.lit(float(node.value)), None
        if isinstance(node, ast.Name):
            name = names.get(node.id, node.id)
            if name not in columns or columns[name]["type"] not in ("number", "integer"):
                raise Refusal(f"{name} is not a number column of this sheet.")
            used.add(name)
            return pl.col(name).cast(pl.Float64), columns[name]["unit"]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            x, u = walk(node.operand)
            return (-x if isinstance(node.op, ast.USub) else x), u
        if isinstance(node, ast.BinOp):
            a, b = walk(node.left), walk(node.right)
            if isinstance(node.op, (ast.Add, ast.Sub)):
                return (a[0] + b[0] if isinstance(node.op, ast.Add) else a[0] - b[0]), units(a, b)
            if isinstance(node.op, (ast.Mult, ast.Div, ast.Pow)):
                keep = a[1] if b[1] is None and isinstance(node.right, ast.Constant) and not isinstance(node.op, ast.Pow) else None
                return {ast.Mult: lambda: a[0] * b[0], ast.Div: lambda: a[0] / b[0], ast.Pow: lambda: a[0].pow(b[0])}[type(node.op)](), keep
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS and len(node.args) == 1 and not node.keywords:
            x, u = walk(node.args[0])
            return FUNCTIONS[node.func.id](x), u if node.func.id == "abs" else None
        raise Refusal("A formula may use columns, numbers, + - * / **, and log, log10, exp, sqrt or abs.")
    return walk(tree.body)[0], used


def apply(frame: pl.DataFrame, columns: dict[str, dict], steps: list, fetch) -> tuple[pl.DataFrame, dict[str, dict], list[dict]]:
    """Carry out the steps. ``fetch(digest)`` gives (frame, columns) of another sheet. Each step reports what it did."""
    columns, report = {k: dict(v) for k, v in columns.items()}, []

    def need(name, numeric=False):
        if name not in columns:
            raise Refusal(f"There is no column {name!r}.")
        if numeric and columns[name]["type"] not in ("number", "integer"):
            raise Refusal(f"{name} is not a number.")
        return name

    def fresh(name):
        if name in columns or name == "_row":
            raise Refusal(f"There is already a column {name!r}.")
        return name

    for s in steps:
        before, note = len(frame), ""
        if isinstance(s, Rename):
            frame, columns = frame.rename({need(s.column): fresh(s.to)}), {s.to if k == s.column else k: v for k, v in columns.items()}
        elif isinstance(s, Describe):
            spec = columns[need(s.column)]
            changed = {k: v for k, v in s.model_dump(exclude={"do", "column"}).items() if v is not None}
            if changed.get("role") == "none":
                changed["role"] = None
            if changed.get("unit") == "":
                changed["unit"] = None
            if s.type and s.type != spec["type"]:
                values, bad = _values(frame[s.column], s.type)
                if bad.any():
                    raise Refusal(f"{int(bad.sum())} values of {s.column} cannot be read as {s.type}, for example {frame[s.column].filter(bad)[0]!r}.")
                frame = frame.with_columns(values.alias(s.column))
                if s.type not in ("number", "integer"):
                    changed.setdefault("unit", None)
            columns[s.column] = Column(**(spec | changed)).model_dump()
            _check(s.column, Column(**columns[s.column]))
        elif isinstance(s, Convert):
            unit = columns[need(s.column, True)]["unit"]
            if unit not in QUANTITY or s.to not in QUANTITY or QUANTITY[unit] != QUANTITY[s.to]:
                raise Refusal(f"{s.column} is in {unit or 'no stated unit'}, which cannot be converted to {s.to}.")
            size, x = UNITS[QUANTITY[unit]], pl.col(s.column).cast(pl.Float64)
            if QUANTITY[unit] == "temperature":
                celsius = (x - 32) * 5 / 9 if unit == "°F" else x
                x = celsius * 9 / 5 + 32 if s.to == "°F" else celsius
            else:
                x = x * (size[unit] / size[s.to])
            frame = frame.with_columns(x.alias(s.column))
            columns[s.column] |= dict(unit=s.to, type="number")
        elif isinstance(s, (Filter, Exclude)):
            rule = pl.all_horizontal([condition(c, columns).fill_null(False) for c in (s.keep if isinstance(s, Filter) else s.where)])
            frame = frame.filter(rule if isinstance(s, Filter) else ~rule)
            note = s.reason if isinstance(s, Exclude) else ""
        elif isinstance(s, Derive):
            made, used = formula(s.formula, columns)
            values = frame.select(made.alias("x"))["x"] if used else pl.Series([None] * len(frame), dtype=pl.Float64)
            if not used:
                raise Refusal("A formula must use at least one column.")
            bad = ~values.is_finite().fill_null(True)
            frame = frame.with_columns(pl.select(pl.when(~bad).then(values)).to_series().alias(fresh(s.name)))
            columns[s.name] = Column(type="number", unit=s.unit or None, role=s.role).model_dump()
            note = f"{int(bad.sum())} rows gave no finite number and are missing" if bad.any() else ""
        elif isinstance(s, Across):
            subject, when = role(columns, "subject"), role(columns, "time")
            if not subject or not when:
                raise Refusal("Say which columns hold the subject and the time first.")
            need(s.column, s.how != "days_since_previous")
            if frame.select(subject, when).is_duplicated().any():
                raise Refusal(f"Some subjects have several rows at one {when}. Summarise or filter them first, so that the order is clear.")
            x, unit = pl.col(s.column).cast(pl.Float64) if s.how != "days_since_previous" else pl.col(when), columns[s.column]["unit"]
            if s.how == "days_since_previous":
                if columns[when]["type"] not in ("date", "datetime"):
                    raise Refusal(f"{when} is not a date.")
                made, unit = (x - x.shift(1)).dt.total_seconds() / 86400, "day"
            else:
                made = dict(previous=x.shift(1), change=x - x.shift(1), change_from_first=x - x.drop_nulls().first(), percent_of_first=100 * x / x.drop_nulls().first(), running_total=x.cum_sum(), running_mean=x.rolling_mean(s.rows, min_samples=s.rows))[s.how]
                unit = "%" if s.how == "percent_of_first" else unit
            frame = frame.with_columns(made.over(subject, order_by=when).alias(fresh(s.name)))
            columns[s.name] = Column(type="number", unit=unit).model_dump()
        elif isinstance(s, Recode):
            if columns[need(s.column)]["type"] != "category":
                raise Refusal(f"{s.column} is not a category.")
            if unseen := set(s.values) - set(frame[s.column].drop_nulls().unique()):
                raise Refusal(f"{min(unseen)!r} is not in {s.column}.")
            note = f"{int(frame[s.column].is_in(list(s.values)).sum())} rows changed"
            frame = frame.with_columns(pl.col(s.column).replace(s.values))
        elif isinstance(s, Fill):
            note = f"{int(frame[need(s.column)].null_count())} missing values became {s.value}: {s.reason}"
            values, bad = _values(pl.Series([str(s.value)]), columns[s.column]["type"])
            if bad.any() or values[0] is None:
                raise Refusal(f"{s.value!r} is not a {columns[s.column]['type']}.")
            if columns[s.column]["type"] == "datetime" and values.dtype != frame.schema[s.column]:
                raise Refusal(f"Use the same offset convention as {s.column} when filling its missing values.")
            frame = frame.with_columns(pl.col(s.column).fill_null(values[0]))
        elif isinstance(s, Combine):
            other, theirs = fetch(s.sheet)
            for key in s.on:
                if need(key) not in theirs:
                    raise Refusal(f"The other sheet has no column {key!r}.")
                if theirs[key]["type"] != columns[key]["type"] or theirs[key]["unit"] != columns[key]["unit"]:
                    raise Refusal(f"{key} has another type or unit in the other sheet.")
                if columns[key]["type"] == "datetime" and frame.schema[key] != other.schema[key]:
                    raise Refusal(f"{key} has a different time zone in the other sheet.")
            other = other.drop("_row", strict=False)
            if other.select(s.on).is_duplicated().any():
                raise Refusal(f"{', '.join(s.on)} repeats in the other sheet, so rows would multiply. Summarise it first.")
            if same := (set(theirs) & set(columns)) - set(s.on):
                raise Refusal(f"Both sheets have a column {min(same)!r}. Rename one of them first.")
            matched = len(frame.join(other, on=s.on, how="semi"))
            frame = frame.join(other, on=s.on, how="left" if s.unmatched == "keep" else "inner", maintain_order="left")
            columns |= {k: v for k, v in theirs.items() if k not in s.on}
            note = f"{matched} of {before} rows found a match"
        elif isinstance(s, Stack):
            other, theirs = fetch(s.sheet)
            if set(theirs) != set(columns):
                raise Refusal(f"The two sheets differ in {', '.join(sorted(set(theirs) ^ set(columns)))}.")
            for k in columns:
                if (theirs[k]["type"], theirs[k]["unit"]) != (columns[k]["type"], columns[k]["unit"]):
                    raise Refusal(f"{k} is {columns[k]['type']} in {columns[k]['unit'] or 'no unit'} here and {theirs[k]['type']} in {theirs[k]['unit'] or 'no unit'} there. Make them equal first.")
                if columns[k]["type"] == "datetime" and frame.schema[k] != other.schema[k]:
                    raise Refusal(f"{k} has a different time zone in the other sheet.")
            frame = pl.concat([frame.select(*columns), other.select(*columns)])     # source row numbers would no longer be unique
        elif isinstance(s, Longer):
            for c in s.columns:
                need(c, True)
            if len({columns[c]["unit"] for c in s.columns}) > 1:
                raise Refusal("These columns have different units, so they are not one variable.")
            rest = [c for c in columns if c not in s.columns]
            if clash := {s.names, s.values} & set(rest) or ({s.names} if s.names == s.values else set()):
                raise Refusal(f"There is already a column {min(clash)!r}.")
            frame = frame.with_columns(pl.col(s.columns).cast(pl.Float64)).unpivot(s.columns, index=rest, variable_name=s.names, value_name=s.values)
            columns = {c: columns[c] for c in rest} | {s.names: Column(type="category", role=None if role(columns, "condition") else "condition").model_dump(), s.values: dict(columns[s.columns[0]]) | dict(type="number", label=None)}
        elif isinstance(s, Summarise):
            made = []
            for v in s.values:
                need(v.column, v.how in ("mean", "sd", "median", "sum"))
                x = pl.col(v.column).drop_nulls()
                made.append(dict(mean=x.mean(), sd=x.std(), median=x.median(), min=x.min(), max=x.max(), sum=pl.when(x.len() > 0).then(x.sum()), count=x.len().cast(pl.Int64), first=x.first(), last=x.last())[v.how].alias(v.name))
            if len({*s.by, *(v.name for v in s.values)}) != len(s.by) + len(s.values):
                raise Refusal("Every column of a summary needs its own name.")
            when = role(columns, "time")
            source = frame.sort(when, maintain_order=True) if when else frame
            frame = source.group_by([need(b) for b in s.by], maintain_order=True).agg(made).sort(s.by, nulls_last=True)
            columns = {b: columns[b] for b in s.by} | {v.name: dict(columns[v.column]) | dict(label=None, **(dict(type="integer", unit=None, role=None) if v.how == "count" else dict(type="number") if v.how in ("mean", "sd", "median", "sum") else {})) for v in s.values}
        elif isinstance(s, Sort):
            frame = frame.sort([need(b) for b in s.by], descending=s.descending, nulls_last=True, maintain_order=True)
        elif isinstance(s, Keep):
            columns = {need(c): columns[c] for c in dict.fromkeys(s.columns)}
            frame = frame.select(*columns, *(["_row"] if "_row" in frame.columns else []))
        if len(frame) > MAX_ROWS or len(frame) * len(columns) > MAX_CELLS:
            raise Refusal("This step would make the sheet too large.")
        if not len(frame):
            raise Refusal(f"No row is left after the step “{s.do}”.")
        report.append(dict(do=s.do, rows_before=before, rows_after=len(frame), note=note))
    return frame, columns, report


# SQL -------------------------------------------------------------------------------------------------

def ask(tables: dict[str, tuple[pl.DataFrame, dict]], sql: str, most: int, *, utc: bool = True) -> tuple[pl.DataFrame, bool]:
    """One SELECT on these tables and nothing else: no files, no network, no settings, bounded memory and time."""
    import duckdb
    db = duckdb.connect(":memory:", config=dict(memory_limit=SQL_MEMORY, threads=2, enable_external_access=False, autoinstall_known_extensions=False, autoload_known_extensions=False, python_enable_replacements=False, max_temp_directory_size="0MB"))
    timer = threading.Timer(SQL_SECONDS, db.interrupt)
    try:
        for name, (frame, _) in tables.items():
            db.register(name, frame.to_arrow())
        if utc:
            db.execute("SET TimeZone='UTC'")
        db.execute("SET lock_configuration=true")
        statements = db.extract_statements(sql)
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise Refusal("Only one SELECT question at a time. Data are changed with steps, which are recorded.")
        timer.start()
        found = pl.from_arrow(db.sql(f"SELECT * FROM ({statements[0].query.strip().rstrip(';')}\n) LIMIT {most + 1}").to_arrow_table())
    except duckdb.InterruptException:
        raise Refusal(f"This question took longer than {SQL_SECONDS} seconds and was stopped.") from None
    except duckdb.Error as error:
        raise Refusal(f"SQL: {str(error).splitlines()[0][:300]}") from None
    finally:
        timer.cancel()
        db.close()
    return found.head(most), len(found) > most


def typed(frame: pl.DataFrame, sources: list[dict], *, utc: bool = True) -> tuple[pl.DataFrame, dict[str, dict]]:
    """Columns of an answer. A unit or role is carried over only when the name and its meaning are the same in every source."""
    out, columns = {}, {}
    for name in frame.columns:
        s = frame[name]
        kind = "boolean" if s.dtype == pl.Boolean else "integer" if s.dtype.is_integer() else "number" if s.dtype.is_numeric() else "date" if s.dtype == pl.Date else "datetime" if isinstance(s.dtype, pl.Datetime) else "category"
        if s.dtype.is_nested():
            raise Refusal(f"{name} holds lists. A sheet needs one value in each cell.")
        if utc and isinstance(s.dtype, pl.Datetime) and s.dtype.time_zone:
            out[name] = s.dt.convert_time_zone("UTC").cast(pl.Datetime("us", "UTC"))
        else:
            out[name] = s.cast(POLARS[kind], strict=False)
        known = [c[name] for c in sources if name in c]
        same = known[0] if known and all(k == known[0] for k in known) and known[0]["type"] == kind else None
        columns[name] = dict(same) if same else Column(type=kind).model_dump()
    return pl.DataFrame(out), columns


# writing ---------------------------------------------------------------------------------------------

def write(frame: pl.DataFrame, columns: dict[str, dict], kind: str) -> bytes:
    table, buffer = frame.select(*columns), io.BytesIO()
    if kind == ".parquet":
        table.write_parquet(buffer)
    elif kind == ".csv":      # shortcut: text that starts like a formula is written as it is, so that a file reads back unchanged; the Excel export stores it as text
        table.write_csv(buffer)
    else:
        from openpyxl import Workbook
        if len(table) > 1_048_575:
            raise Refusal("Excel holds at most 1,048,575 rows. Use CSV or Parquet.")
        book = Workbook(write_only=True, iso_dates=True)
        page = book.create_sheet("data")
        from openpyxl.cell import WriteOnlyCell

        def cell(value):
            if isinstance(value, datetime) and value.tzinfo is not None:
                value = value.isoformat()  # Excel has no offset-aware cell type.
            made = WriteOnlyCell(page, value=value)
            if isinstance(value, str):
                made.data_type = "s"        # never a formula
            return made
        page.append([cell(c) for c in table.columns])
        for row in table.iter_rows():
            page.append([cell(v) for v in row])
        book.save(buffer)
    return buffer.getvalue()


def rows(frame: pl.DataFrame) -> list[list]:
    return [[v.isoformat() if isinstance(v, (date, datetime)) else v for v in row] for row in frame.iter_rows()]
