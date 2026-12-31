"""The one governed interface to the lab. The Studio, the command line and the assistant all call it.

Each capability has a typed request, runs deterministic code, stores its result by content digest
and appends an event naming who asked. Refusals are results too: they are logged with their reasons.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import platform
import tempfile
import zipfile
from dataclasses import asdict
from datetime import date
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import polars as pl
from dynamis_stats.registry import REGISTRY as STATS_REGISTRY, REVISION as STATS_VERSION
from pydantic import Field, ValidationError, field_validator

from . import analyse, availability, brief, comeback, data, experiment, models, monitor, pool, question, response, search, sheets, simulate, squad
from . import recordings, sport
from .availability import Availability
from .comeback import Comeback
from .monitor import AfterMatch, Loads, Programme, RealChange
from .response import LOAD_FREE, Limit, Priors, Refusal
from .squad import Forecast, Rank, Request, SessionValue, SquadSimulate, SquadSweep
from .store import IntegrityError, Workspace, _files, canonical, references, rounded

RANGE_MARGIN = 0.15   # tolerated departure from the athlete's observed 7- and 28-day dose range
MAX_HORIZON = 84
SOURCES = ("estimation.py", "sport.py", "recordings.py", "learned.py", "planning.py", "multimodal.py", "inference.py", "domains.py", "advanced.py", "sequential.py", "slopes.py", "data.py", "response.py", "simulate.py", "pool.py", "squad.py", "sheets.py", "analyse.py", "models.py", "joint.py", "search.py", "experiment.py", "question.py", "brief.py", "methods.py", "engines.py", "monitor.py", "availability.py", "comeback.py", "lab.py", "observations.py", "dynamic.py", "saturation.py", "mechanics.py", "trial.py")


class Cancelled(Exception):
    pass


class ImportData(Request):
    """Import a training file, a testing file and an optional roster as one immutable dataset revision."""
    name: Annotated[str, Field(min_length=1, max_length=80)]
    exposures: str
    tests: str
    roster: str | None = None   # one row per athlete; other columns such as position, role or body mass become groupings
    roster_columns: dict[str, str] | None = None
    injuries: str | None = None   # one row per injury: athlete, date, return date, training or match, and optionally its kind
    injury_columns: dict[str, str] | None = None
    origin: Literal["SYNTHETIC", "EMPIRICAL", "UNSTATED"] = "UNSTATED"
    rights: Annotated[str, Field(max_length=500)] = ""
    allow_export: bool = Field(default=False, strict=True)
    exposure_columns: dict[str, str] | None = None
    test_columns: dict[str, str] | None = None


class CheckData(Request):
    """List which athletes and outcomes can be calibrated, and why others cannot."""
    dataset: str
    dose: Literal["volume_load", "session_rpe", "sets"] = "volume_load"
    unknown: Literal["refuse", "session_mean"] = "refuse"


class Calibrate(Request):
    """Fit, validate on held-out tests and store a new revision of one athlete twin."""
    dataset: str
    athlete: str
    metric: str
    dose: Literal["volume_load", "session_rpe", "sets"] = "volume_load"
    unknown: Literal["refuse", "session_mean"] = "refuse"
    family: Literal["fitness_fatigue", "fitness_only"] = "fitness_fatigue"
    draws: Annotated[int, Field(ge=500, le=20_000)] = 4000
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1


class Scenario(Request):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    dose: Annotated[list[Annotated[float, Field(ge=0)]], Field(min_length=1, max_length=MAX_HORIZON)]
    adherence: Annotated[float, Field(ge=0, le=1)] = 1.0
    dose_cv: Annotated[float, Field(ge=0, le=1)] = 0.0
    begins: Annotated[int, Field(ge=0, le=MAX_HORIZON)] = 0   # days before this one are already decided


class Simulate(Request):
    """Simulate alternative training plans from a twin and compare them on one day."""
    twin: str
    pool: str | None = None   # a squad model that this athlete belongs to
    scenarios: Annotated[list[Scenario], Field(min_length=1, max_length=8)]
    reference: str
    day: Annotated[int, Field(ge=1, le=MAX_HORIZON)] | None = None
    difference: Annotated[float, Field(gt=0)] | None = None
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1
    accept_exploratory: bool = False


class Sensitivity(Request):
    """Apportion outcome variance between design choices and model uncertainty (Sobol indices)."""
    twin: str
    pool: str | None = None   # a squad model that this athlete belongs to
    weeks: Annotated[int, Field(ge=1, le=12)]
    ranges: dict[Literal["volume", "adherence", "taper_days", "taper_cut"], tuple[float, float]]
    seed: int = 1
    accept_exploratory: bool = False

    @field_validator("ranges")
    @classmethod
    def _possible(cls, ranges):
        for name, (low, high) in ranges.items():
            most = dict(volume=5, adherence=1, taper_days=42, taper_cut=1)[name]
            if not 0 <= low < high <= most:
                raise ValueError(f"{name.replace('_', ' ')} must rise from at least 0 to at most {most}")
        return ranges


class Sweep(Request):
    """Map a final taper's length and depth against repeating the last four weeks."""
    twin: str
    pool: str | None = None   # a squad model that this athlete belongs to
    weeks: Annotated[int, Field(ge=1, le=12)]
    volume: Annotated[float, Field(gt=0, le=5)] = 1.0
    taper_days: list[Annotated[int, Field(ge=0, le=42)]] = [0, 3, 5, 7, 10, 14, 21]
    taper_cuts: list[Annotated[float, Field(ge=0, le=1)]] = [0.2, 0.3, 0.4, 0.5, 0.6]
    seed: int = 1
    accept_exploratory: bool = False


class Stress(Request):
    """Find the exact worst case for one plan under missed sessions and dose deviations."""
    twin: str
    pool: str | None = None   # a squad model that this athlete belongs to
    scenario: Scenario
    day: Annotated[int, Field(ge=1, le=MAX_HORIZON)] | None = None
    missed: Annotated[int, Field(ge=0, le=20)] = 2
    deviation: Annotated[float, Field(ge=0, le=1)] = 0.1
    accept_exploratory: bool = False


class Replay(Request):
    """Recompute a stored twin or simulation from its recorded inputs and compare every number."""
    digest: str


class Export(Request):
    """Write a result, its full lineage and a readable summary to a zip file."""
    digest: str
    path: str


class Pool(Request):
    """Fit a squad model, so athletes with few or noisy tests borrow strength from the others."""
    twins: Annotated[list[str], Field(min_length=pool.MIN_ATHLETES, max_length=200)]
    draws: Annotated[int, Field(ge=500, le=20_000)] = 2000
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1


class EvidenceLink(Request):
    """One-based evidence prerequisites. No numerical transformation or approval is implied."""
    requires: list[Annotated[int, Field(strict=True, ge=1, le=5)]] = Field(max_length=5)
    role: Literal["steward", "methodologist", "computational", "simulation", "critic", "writer"]
    note: str = Field(max_length=400)


class ResultSummary(Request):
    """An explicit port on an earlier analysis, available only in a workflow."""
    method: Literal["result_summary"]
    source: int = Field(strict=True, ge=1, le=5)
    port: Literal["filtered_signal", "aligned_signal", "reconstruction_error", "score_gain", "aligned_time_mean"]


class SummaryStep(Request):
    sheet: str = Field(min_length=1, max_length=128)
    run: ResultSummary


class ResultTable(Request):
    """One whole result table of an earlier analysis, with the type, role and unit of every column that is passed on."""
    source: int = Field(strict=True, ge=1, le=5)
    table: int = Field(strict=True, ge=1, le=20)
    columns: dict[str, sheets.Column] = Field(min_length=1, max_length=40)


class TableStep(Request):
    """Any analysis, run on a result table of an earlier step instead of on the sheet."""
    sheet: str = Field(min_length=1, max_length=128)
    input: ResultTable
    run: analyse.Analyse.model_fields["run"].annotation = Field(discriminator="method")


def _check_table_field(parent, name, column, sheet_columns):
    """A result table is an aggregate. Neither independence nor a new clock follows from its rows."""
    numeric = column.type in ("number", "integer")
    if column.role not in (None, "outcome" if numeric else "group"):
        raise Refusal(f"{name}: this result column cannot be assigned the role {column.role}.")
    if not numeric:
        if column.unit is not None:
            raise Refusal(f"{name}: a grouping label has no unit.")
        return
    if parent.run.method == "describe":
        if name in {"Rows", "Missing", "Persons"}:
            if column.unit is not None or column.role:
                raise Refusal(f"{name} is a count, not a measured outcome. Leave its unit and role empty.")
            return
        # Descriptive rows repeat the same columns for every measurement, even when labels coincide.
        if len(parent.run.columns) != 1:
            raise Refusal("Choose a single measurement upstream. These rows mix estimands or units.")
        source = parent.run.columns[0]
        unit = (parent.input.columns[source].unit if isinstance(parent, TableStep)
                else sheet_columns[source].get("unit"))
    else:
        # Do not let a declaration give an unlabeled result a physical interpretation.
        unit = name.rpartition("(")[2][:-1] if "(" in name and name.endswith(")") else None
        if unit not in sheets.QUANTITY:
            raise Refusal(f"{name} has no verified result unit. Choose a typed result port.")
    if column.unit != unit:
        raise Refusal(f"{name} must keep its source unit ({unit or 'unspecified'}).")


def table_port(step, parent, result, tick, sheet_columns=None):
    """The declared columns must match what the earlier step produced. Nothing is converted or guessed."""
    port = step.input
    if step.sheet != parent.sheet:
        raise Refusal("Use the same frozen sheet as the numerical source.")
    if port.table > len(result["tables"]):
        raise Refusal(f"Step {port.source} has {len(result['tables'])} tables.")
    table = result["tables"][port.table - 1]
    if missing := sorted(set(port.columns) - set(table["head"])):
        raise Refusal(f"{table['title']} has no column {missing[0]!r}.")
    kinds = dict(number=(int, float), integer=(int, float), category=str, boolean=bool)
    data, fields = {}, {}
    for name, column in port.columns.items():
        if table["head"].count(name) > 1 or column.type not in kinds:
            raise Refusal(f"{name} cannot be passed on: a column needs a name of its own and a type of number, integer, category or boolean.")
        at = table["head"].index(name)
        values = [row[at] for row in table["rows"]]
        known = [v for v in values if v is not None]
        if not known:
            raise Refusal(f"{name} has no observed values to pass on.")
        if any((isinstance(v, float) and not np.isfinite(v)) or
               (isinstance(v, (int, float)) and abs(v) > 2**53 - 1) for v in known):
            raise Refusal(f"{name} contains a non-finite number or an integer outside exact Studio precision.")
        if (any(not isinstance(v, kinds[column.type]) or column.type != "boolean" and isinstance(v, bool) for v in known)
                or column.type == "integer" and any(v != int(v) for v in known)):
            raise Refusal(f"{name} does not hold values of the type {column.type}.")
        _check_table_field(parent, name, column, sheet_columns)
        data[name] = pl.Series(name, values, dtype=sheets.POLARS[column.type], strict=False)
        fields[name] = column.model_dump()
    frame = pl.DataFrame(data)
    if len(frame) < 2:
        raise Refusal("A later analysis needs a table with at least two rows.")
    out = analyse.run(frame, fields, step.run, tick)
    out["figure"] = None        # figures read the sheet, and these rows are not in it
    out["cautions"].append(f"The rows are results of step {port.source}, not new observations. Their own uncertainty is not carried into this step.")
    return dict(sheet=step.sheet, sheet_name=result["sheet_name"], origin=result["origin"],
                method=step.run.method, request=step.model_dump(mode="json"), **out)


def aligned_time_mean(step, parent, result, columns):
    """A positive linear functional of the provider grid, conditional on the same landmarks."""
    if not parent.run.gaussian_grid or result.get("model_version") not in {"landmark-grid/1", "landmark-grid/2"}:
        raise Refusal("A time mean with propagated limits needs the Gaussian grid and its assumptions.")
    unit = columns[parent.run.outcome]["unit"]
    clock = next((c["unit"] for c in columns.values() if c.get("role") == "time"), None)
    if not unit or clock not in {"s", "ms"}:
        raise Refusal("Give the outcome a unit and the aligned clock seconds or milliseconds.")
    table = result["tables"][0]
    grid = np.asarray(table["rows"], dtype=float)
    if grid.ndim != 2 or grid.shape[1] != 4 or len(grid) < 2 or not np.isfinite(grid).all():
        raise Refusal("A finite estimate and both limits are needed at every aligned time.")
    time = grid[:, 0]
    if np.any(np.diff(time) <= 0) or np.any(grid[:, 2] > grid[:, 1]) or np.any(grid[:, 1] > grid[:, 3]):
        raise Refusal("Check the ordering of aligned times and grid limits.")
    weights = np.diff(time) / (time[-1] - time[0])
    values = weights @ (grid[:-1, 1:]/2 + grid[1:, 1:]/2)
    if not np.isfinite(values).all():
        raise Refusal("Time-weighted values exceed numerical range.")
    title = "Time-weighted " + table["title"]
    return dict(sheet=step.sheet, sheet_name=result["sheet_name"], origin=result["origin"],
                method=step.run.method, request=step.model_dump(mode="json"), model_version="grid-mean/1",
                providers=[dict(provider="numpy", version=np.__version__, operation="trapezoidal mean",
                                source_version=result["model_version"], points=len(time))],
                reading=f"{title} over the aligned grid from step {step.run.source}.",
                tables=[dict(title=title, head=[f"Start ({clock})", f"End ({clock})", f"Mean ({unit})",
                             "Low, simultaneous 95%", "High, simultaneous 95%"],
                             rows=[[float(time[0]), float(time[-1]), *map(float, values)]])],
                checks=[dict(name="Grid size and sum of interval weights", rows=[[len(time), float(weights.sum())]])],
                left_out=0, figure=None, cautions=[
                    "Nonnegative trapezoidal weights propagate the simultaneous bounds for this grid functional. "
                    "This is conditional on recorded events and Gaussian margins. It excludes timing error "
                    "and does not bound the unknown continuous curve between samples."])


def summarize_port(step, parent, result, columns, tick):
    """Consume only typed same-revision results. No inferred subjects or independent-sample intervals."""
    if isinstance(parent, TableStep):
        raise Refusal("Pass on the result table itself.")
    port = step.run.port
    method = parent.run.method
    if step.sheet != parent.sheet:
        raise Refusal("Use the same frozen sheet as the numerical source.")
    expected = {"filtered_signal": "decimate", "aligned_signal": "drift_alignment",
                "reconstruction_error": "trace_projection", "score_gain": "random_slopes",
                "aligned_time_mean": "registered_curves"}
    if expected[port] != method:
        raise Refusal("The selected numerical port is incompatible with its source method.")
    if port == "aligned_time_mean":
        return aligned_time_mean(step, parent, result, columns)
    tables = result["tables"]
    name = port.replace("_", " ")
    if port == "filtered_signal":
        values = [row[2] for row in tables[0]["rows"]]
        unit = columns[parent.run.signal]["unit"]
    elif port == "aligned_signal":
        values = [row[2] for row in tables[1]["rows"]]
        unit = columns[parent.run.second_signal]["unit"]
    elif port == "reconstruction_error":
        values = [row[3] for row in tables[2]["rows"]]
        unit = "(" + columns[parent.run.outcome]["unit"] + ")²·s"
    else:
        values = [row[7]-row[11] for row in tables[1]["rows"]]
        unit = "nat"
    if len(values) < 2:
        raise Refusal("A numerical summary needs at least two supported values.")
    data = {name: values}
    fields = {name: dict(type="number", unit=unit, role=None)}
    group = None
    if port == "score_gain":
        group = "cohort"
        data[group] = [row[0] for row in tables[1]["rows"]]
        fields[group] = dict(type="category", unit=None, role=None)
    summary = analyse.run(pl.DataFrame(data), fields, analyse.Describe(columns=[name], by=group), tick)
    summary["cautions"].append("Descriptive only. Source masks and calibration limits still apply. "
                               "Summaries weight retained values equally, without time integration.")
    summary["reading"] = f"{len(values)} values from step {step.run.source}, {name} ({unit})."
    return dict(sheet=step.sheet, sheet_name=result["sheet_name"], origin=result["origin"],
                method=step.run.method, request=step.model_dump(mode="json"), **summary)


class Workflow(Request):
    """Run an ordered set of reviewed analyses on frozen sheet revisions and preserve the handoff."""
    question: str = Field(min_length=5, max_length=500)
    steps: list[analyse.Analyse | SummaryStep | TableStep] = Field(min_length=1, max_length=6)
    handoff: str = Field(default="", max_length=1500)
    links: list[EvidenceLink] | None = Field(default=None, min_length=1, max_length=6)


class Research(Request):
    """Compare synthetic pulse designs and inspect an independent randomized calibration experiment."""
    person: str = Field(default="P00", pattern=r"^P(0[0-9]|1[0-5])$")
    sensitivity: bool = False
    triple_stress: bool = False
    impulse_cap: float | None = Field(default=None, gt=0, le=100000)
    cutoff: int = Field(default=14, ge=2, le=28, strict=True)
    budget: int = Field(default=3, ge=1, le=6, strict=True)
    velocity: bool = True
    seed: int = Field(default=7031, ge=1, le=1000000, strict=True)


CAPABILITIES = {
    "workflow": (Workflow, True),
    "research": (Research, True),  # name -> (request type, writes to the workspace or disk)
    "import_data": (ImportData, True), "check_data": (CheckData, False), "calibrate": (Calibrate, True), "pool": (Pool, True),
    "simulate": (Simulate, True), "sensitivity": (Sensitivity, True), "sweep": (Sweep, True),
    "stress": (Stress, True), "squad": (SquadSimulate, True), "rank": (Rank, True),
    "forecast": (Forecast, True), "squad_sweep": (SquadSweep, True), "session_value": (SessionValue, True),
    "load_check": (Loads, True), "after_match": (AfterMatch, True), "real_change": (RealChange, True), "programme": (Programme, True),
    "availability": (Availability, True), "return_plan": (Comeback, True), "replay": (Replay, False), "export": (Export, True),
    "read_file": (sheets.ReadFile, False), "add_sheet": (sheets.AddSheet, True), "view_sheet": (sheets.ViewSheet, False), "change_sheet": (sheets.ChangeSheet, True),
    "restore_sheet": (sheets.RestoreSheet, True), "query_sheets": (sheets.QuerySheets, False), "save_query": (sheets.SaveQuery, True), "export_sheet": (sheets.ExportSheet, True),
    "analyse": (analyse.Analyse, True),
    "fit_model": (models.FitModel, True), "project_model": (models.ProjectModel, True), "search_plans": (search.SearchPlans, True), "register_experiment": (experiment.RegisterExperiment, True), "analyse_experiment": (experiment.AnalyseExperiment, True), "compare_models": (models.CompareModels, False), "check_model": (models.CheckModel, False), "plan_question": (question.PlanQuestion, False), "write_brief": (brief.WriteBrief, True),
}


FROM_REQUEST = ("workflow", "research", "pool", "squad", "rank", "forecast", "squad_sweep", "session_value", "fit_model", "project_model", "search_plans", "register_experiment", "analyse_experiment", "write_brief")   # results that hold their whole request
DESCRIBED = ("load_check", "after_match", "real_change", "programme", "availability", "return_plan")   # stored under their own name


def tool_schemas() -> list[dict]:
    """JSON Schema for every capability, ready for any future assistant provider or tool protocol."""
    return [dict(name=n, description=t.__doc__.strip(), input_schema=t.model_json_schema(), writes=w)
            for n, (t, w) in CAPABILITIES.items()]


@lru_cache(maxsize=1)
def _statistics_identity() -> tuple[str, str]:
    package = files("dynamis_stats")
    sources = sorted((path for path in package.iterdir() if path.name.endswith(".py")), key=lambda path: path.name)
    code = hashlib.sha256()
    for path in sources:
        code.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n"))
    return STATS_REGISTRY.catalogue()["catalogue_sha256"], code.hexdigest()


def environment() -> dict:
    here = Path(__file__).parent
    code = hashlib.sha256(b"".join((here / n).read_bytes().replace(b"\r\n", b"\n") for n in SOURCES)).hexdigest()
    import scipy
    catalogue_sha, stats_sha = _statistics_identity()
    return dict(code=code, response=response.VERSION, simulate=simulate.VERSION, python=platform.python_version(),
                numpy=np.__version__, scipy=scipy.__version__,
                dynamis_stats=dict(version=STATS_VERSION, catalogue_sha256=catalogue_sha, source_sha256=stats_sha))


def _analysis_environment():
    """Retain settings, not an assertion that every runtime obeyed them."""
    import os
    import scipy
    settings = ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS",
                "POLARS_MAX_THREADS", "JULIA_NUM_THREADS", "OPENBLAS_CORETYPE")
    builds = {}
    for package in (np, scipy):
        config = getattr(getattr(package, "__config__", None), "CONFIG", {})
        libs = config.get("Build Dependencies", {})
        builds[package.__name__] = {key: {name: libs.get(key, {}).get(name)
                                            for name in ("name", "version", "openblas configuration")}
                                     for key in ("blas", "lapack")}
    return dict(environment(), architecture=platform.machine(), processor=platform.processor(),
                os=platform.system(), os_release=platform.release(), polars=pl.__version__,
                polars_threads=pl.thread_pool_size(), numerical_libraries=builds,
                thread_settings={k: os.getenv(k) for k in settings})


def _same_code(recorded: dict, current: dict) -> bool:
    return (recorded["code"] == current["code"]
            and recorded.get("dynamis_stats") == current["dynamis_stats"])


def _same_review(a, b):
    """JSON has one number type. Keep booleans distinct and compare without tolerances."""
    if type(a) in (int, float) and type(b) in (int, float):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same_review(a[key], b[key]) for key in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_same_review(x,y) for x,y in zip(a,b))
    return a == b


class Lab:
    def __init__(self, folder: str | Path):
        self.store = Workspace(folder)
        self._loaded: dict = {}   # recent athlete sets; objects never change, so this cannot go stale

    def _checked(self, capability: str, request: dict | Request) -> Request:
        if capability not in CAPABILITIES:
            raise Refusal(f"There is no capability called {capability!r}.")
        kind = CAPABILITIES[capability][0]
        try:
            return request if isinstance(request, kind) else kind.model_validate(request)
        except ValidationError as error:
            first = error.errors()[0]
            raise Refusal(f"{'.'.join(map(str, first['loc'])) or capability}: {first['msg']}") from error

    def look(self, capability: str, request: dict | Request, tick=lambda fraction: None) -> dict:
        """The checks and the computation of ``call`` with nothing written."""
        try:
            return self.preview(capability, self._checked(capability, request), tick)
        except KeyError as error:
            raise Refusal(str(error.args[0]) if error.args else str(error)) from error

    @staticmethod
    def preview_id(capability, result):
        binding = result | {"digest": None}
        # Runtime and peak memory vary between executions. Keep engine, script,
        # input hashes, policy and the entire numerical output in the binding.
        if isinstance(binding.get("worker"), dict):
            binding["worker"] = {k: v for k, v in binding["worker"].items() if k != "measured"}
        return hashlib.sha256((capability + "\n" + canonical(binding)).encode()).hexdigest()

    def review_workflow(self, request, tick=lambda _: None):
        """Independent local roles inspect data scope and model assumptions on a read-only run."""
        preview = self.look("workflow", request, tick)
        revisions, methods = {}, []
        for step, node in zip(preview["request"]["steps"], preview["nodes"], strict=True):
            digest = step["sheet"]
            source = self.store.get(digest, "sheet")
            latest = self.store.latest(f"sheet/{source['name']}")
            if latest != digest:
                raise Refusal("A workflow sheet changed. Review the current revision.")
            revisions[digest] = dict(name=source["name"], origin=source["origin"])
            methods.append(dict(method=node["method"], omitted=node["left_out"],
                                providers=node.get("providers", [])))
        alerts = list(preview["cautions"])
        if len({v["origin"] for v in revisions.values()}) > 1:
            alerts.append("Mixed origins. Keep simulated and measured evidence separate.")
        if len(methods)>1:
            alerts.append("Multiple analyses. Review multiplicity and shared observations before interpretation.")
        if any(m["omitted"] for m in methods):
            alerts.append("Review exclusions and their effect on representativeness.")
        graph = preview.get("evidence_graph")
        if graph:
            for method, node in zip(methods, graph["analyses"], strict=True):
                method["handoff"] = node
                if "input" in node:
                    # Display the result the user is about to approve, without duplicating
                    # large numerical tables in every review and approval record.
                    prefix = str(node["step"]) + ". "
                    method["result_tables"] = [
                        dict(title=t["title"], columns=t["head"], rows=len(t["rows"]),
                             sample=t["rows"][:3])
                        for t in preview["tables"] if t["title"].startswith(prefix)]
        return dict(tool="workflow", inputs=preview["request"], preview=self.preview_id("workflow", preview),
                    data_review=revisions, methods_review=methods, cautions=alerts, reading=preview["reading"])

    def execute_workflow_review(self, review, tick=lambda _: None):
        if not isinstance(review,dict) or not isinstance(review.get("inputs"),dict):
            raise Refusal("Inspect a workflow review first.")
        with self.store.publication():
            current = self.review_workflow(review["inputs"], tick)
            if not _same_review(current, review):
                raise Refusal("Workflow review changed. Review the plan again.")
            result = self._perform("workflow", current["inputs"], "local-agent", tick,
                                   approval=current["preview"], review=current)
            if self.preview_id("workflow",result) != current["preview"]:
                raise Refusal("The workflow calculation changed.")
            tick(1.)
            return result

    def publish_preview(self, capability, request, identity, tick):
        """Recalculate the reviewed result and roll back every write on drift."""
        if capability not in ("workflow", "analyse", "project_model", "search_plans", "squad", "rank",
                              "forecast", "squad_sweep", "session_value") or not identity:
            raise Refusal("Inspect a preview before saving.")
        with self.store.publication():
            checked = self._checked(capability, request)
            if capability == "analyse":
                name = self.store.get(checked.sheet, "sheet")["name"]
                if self.store.latest(f"sheet/{name}") != checked.sheet:
                    raise Refusal("The sheet changed. Preview the current revision before saving.")
            if capability in ("project_model", "search_plans"):
                models_used = [checked.model, *(g.model for g in getattr(checked, "guards", ()))]
                for model in models_used:
                    if not self.look("check_model", dict(model=model))["current"]:
                        raise Refusal("The model or its inputs changed. Refit and review the plan again.")
            if capability == "workflow":
                for step in checked.steps:
                    name = self.store.get(step.sheet, "sheet")["name"]
                    if self.store.latest(f"sheet/{name}") != step.sheet:
                        raise Refusal("A workflow sheet changed. Fork the plan with its current revision.")
            result = self.call(capability, request, actor="studio", tick=tick)
            if self.preview_id(capability, result) != identity:
                raise Refusal("The calculation changed. Review a fresh preview.")
            tick(1.)
            return result

    def call(self, capability: str, request: dict | Request, actor: str = "researcher", tick=lambda fraction: None, *, approval=None) -> dict:
        """Direct calls cannot confer reviewed execution identity."""
        if actor not in ("researcher", "studio", "command line"):
            actor = "researcher"
        return self._perform(capability, request, actor, tick, approval=approval)

    def _perform(self, capability, request, actor, tick, *, approval=None, review=None):
        request = self._checked(capability, request)
        asked = request.model_dump(mode="json")
        try:
            evidence = {}
            if actor in ("assistant", "local-agent"):
                if not review:
                    raise Refusal("A reviewed execution needs a proposal.")
                payload = dict(proposal=review, tool=capability, inputs=asked, approval=approval)
                evidence = dict(review_json=canonical(payload),
                                review_sha256=hashlib.sha256(canonical(payload).encode()).hexdigest())
            if actor == "local-agent":
                tick(0.)
            if capability == "research":
                result = self.preview(capability, request, tick)
                identity = hashlib.sha256(canonical(result).encode()).hexdigest()
                if approval is not None and approval != identity:
                    raise Refusal("The preview changed. Inspect the new study before freezing.")
                if actor in ("assistant", "local-agent") and approval is None:
                    actor = "researcher"
                body = {key: value for key, value in result.items() if key != "digest"}
                plan = dict(origin="SYNTHETIC", protocol=body["result"]["protocol"])
                with self.store.publication():
                    parent = self.store.put("pulse_protocol", plan, "Pulse study protocol")
                    if body["parents"] != [parent]:
                        raise Refusal("The protocol differs from the study.")
                    result["digest"] = self.store.put("research", body, "Pulse study")
                    tick(1.)
                    self.store.log(actor, capability, "done", dict(request=asked, result=result["digest"],
                                                                   approval=approval, protocol=parent, **evidence))
                return result
            result = getattr(self, f"_{capability}")(request, tick)
        except (Refusal, KeyError) as error:
            reason = str(error.args[0]) if error.args else str(error)
            self.store.log(actor, capability, "refused", dict(request=asked, reason=reason))
            raise error if isinstance(error, Refusal) else Refusal(reason) from error
        except Cancelled:
            self.store.log(actor, capability, "cancelled", dict(request=asked))
            raise
        detail = dict(request=asked, result=result.get("digest"), **evidence)
        if capability in ("export", "export_sheet"):
            detail["receipt"] = self.export_receipt(Path(asked["path"]))
        self.store.log(actor, capability, "done", detail)
        return result

    # data -------------------------------------------------------------------------------------

    def _import_data(self, r: ImportData, tick) -> dict:
        rights = _source_rights(r.origin, r.rights)
        tables, sources, aside = {}, {}, {}
        for role, path, columns in (("exposures", r.exposures, r.exposure_columns), ("tests", r.tests, r.test_columns)):
            frame, raw = data.read(path)
            mapping = columns or data.propose_mapping(frame, role)
            table, problems = data.normalise(frame, role, mapping)
            buffer = io.BytesIO()
            table.write_parquet(buffer)
            tables[role] = self.store.put_blob(buffer.getvalue())
            sources[role] = dict(file=Path(path).name, sha256=self.store.put_blob(raw), columns=mapping, rows=len(frame), used=len(table))
            aside[role] = problems[:1000]
            sources[role]["set_aside"] = len(problems)
        if r.roster:
            frame, raw = data.read(r.roster)
            mapping = r.roster_columns or data.propose_mapping(frame, "roster")
            table, buffer = data.normalise_roster(frame, mapping), io.BytesIO()
            table.write_parquet(buffer)
            tables["roster"] = self.store.put_blob(buffer.getvalue())
            sources["roster"] = dict(file=Path(r.roster).name, sha256=self.store.put_blob(raw), columns=mapping, rows=len(frame), used=len(table), set_aside=0)
        if r.injuries:
            frame, raw = data.read(r.injuries)
            mapping = r.injury_columns or data.propose_mapping(frame, "injuries")
            athletes = set(pl.read_parquet(io.BytesIO(self.store.get_blob(tables["exposures"])))["athlete"])
            (table, problems), buffer = data.normalise_injuries(frame, mapping, athletes), io.BytesIO()
            table.write_parquet(buffer)
            tables["injuries"], aside["injuries"] = self.store.put_blob(buffer.getvalue()), problems[:1000]
            sources["injuries"] = dict(file=Path(r.injuries).name, sha256=self.store.put_blob(raw), columns=mapping, rows=len(frame), used=len(table), set_aside=len(problems))
        body = dict(name=r.name, origin=r.origin, rights=rights, allow_export=r.allow_export, tables=tables, sources=sources, set_aside=aside)
        digest = self.store.put("dataset", body, f"dataset/{r.name}")
        return dict(digest=digest, **body)

    def _dataset(self, dataset: str) -> dict:
        body = self.store.get(dataset, "dataset")
        self._check_source(body)
        return body

    def tables(self, dataset: str) -> tuple[pl.DataFrame, pl.DataFrame]:
        body = self._dataset(dataset)
        read = [pl.read_parquet(io.BytesIO(self.store.get_blob(body["tables"][role]))) for role in ("tests", "exposures")]
        return read[0], read[1]

    def roster(self, dataset: str) -> pl.DataFrame:
        found = self._dataset(dataset)["tables"].get("roster")
        return pl.read_parquet(io.BytesIO(self.store.get_blob(found))) if found else pl.DataFrame({"athlete": sorted(set(self.tables(dataset)[1]["athlete"]))})

    def injuries(self, dataset: str) -> pl.DataFrame:
        found = self._dataset(dataset)["tables"].get("injuries")
        return pl.read_parquet(io.BytesIO(self.store.get_blob(found))) if found else data.NO_INJURIES

    def _people(self, dataset: str, who: squad.Who, known: list[str]) -> list[str]:
        if unknown := set(who.athletes) - set(known):
            raise Refusal(f"{min(unknown)} has no records of this kind in the dataset.")
        return squad.select(self.roster(dataset), sorted(known), who) or _nobody()

    def _described(self, kind: str, r: Request, status: str, result: dict, notes: list[str]) -> dict:
        body = dict(dataset=r.dataset, request=r.model_dump(mode="json"), origin=self.store.get(r.dataset, "dataset")["origin"], status=status,
                    limits=[dict(message=n) for n in notes], result=result, environment=environment())
        name = "/".join([kind, *(getattr(r, k) for k in ("athlete", "metric") if hasattr(r, k))])
        return dict(digest=self.store.put(kind, body, name), **rounded(body))

    # general research tables ------------------------------------------------------------------------

    def _check_source(self, body: dict, *, exporting=False):
        pending, seen = [body], set()
        while pending:
            current = pending.pop()
            if parents := current.get("parents"):
                for digest in parents:
                    if digest not in seen:
                        seen.add(digest)
                        pending.append(self.store.get(digest, "sheet"))
                continue
            origin = current.get("origin")
            _source_rights(origin, current.get("rights") or "")
            if exporting and origin == "EMPIRICAL" and current.get("allow_export") is not True:
                raise Refusal("This source has no recorded export permission. Re-admit it only if permission covers export.")

    def sheet(self, digest: str) -> tuple[pl.DataFrame, dict[str, dict]]:
        body = self.store.get(digest, "sheet")
        self._check_source(body)
        frame = pl.read_parquet(io.BytesIO(self.store.get_blob(body["tables"]["data"])))
        return frame, {c: body["columns"][c] for c in frame.columns if c in body["columns"]}     # the store sorts names; the table knows their order

    def _put_sheet(self, name: str, frame: pl.DataFrame, columns: dict, **how) -> dict:
        buffer = io.BytesIO()
        frame.write_parquet(buffer)
        body = dict(name=name, columns=columns, rows=len(frame), tables=dict(data=self.store.put_blob(buffer.getvalue())), quality=sheets.quality(frame, columns), environment=environment(), **how)
        return dict(digest=self.store.put("sheet", body, f"sheet/{name}"), **rounded(body))

    def _read_file(self, r: sheets.ReadFile, tick) -> dict:
        frame, raw = data.read(r.path, r.part, preserve_text=r.force is not None)
        if r.force:
            _, _, summary = recordings.prepare(frame, r.force, raw, r.part)
            return dict(force=summary)
        proposal = sheets.propose(frame)
        parts = []
        if Path(r.path).suffix.lower() == ".xlsx":
            from openpyxl import load_workbook
            book = load_workbook(r.path, read_only=True)
            parts = book.sheetnames
            book.close()
        return dict(rows=len(frame), columns=proposal, parts=parts, head=[[None if v is None else str(v) for v in row] for row in frame.head(20).iter_rows()])

    def _add_sheet(self, r: sheets.AddSheet, tick) -> dict:
        rights = _source_rights(r.origin, r.rights)
        frame, raw = data.read(r.path, r.part, preserve_text=r.force is not None)
        detail = {}
        if r.force:
            if r.columns is not None:
                raise Refusal("Choose a force mapping or a general sheet, not both.")
            if r.origin == "EMPIRICAL" and not r.rights.strip():
                raise Refusal("Supply permission for the recording.")
            table, columns, summary = recordings.prepare(frame, r.force, raw, r.part)
            if r.force_review != summary["review"]:
                raise Refusal("Review the force recording again before admission.")
            aside = []
            detail = dict(force=summary, force_request=canonical(r.force.model_dump()))
        else:
            if r.force_review is not None:
                raise Refusal("The reviewed recording needs its force mapping.")
            columns = r.columns or {k: sheets.Column(**v) for k, v in sheets.propose(frame).items()}
            table, aside = sheets.admit(frame, columns)
        return self._put_sheet(r.name, table, {k: v.model_dump() for k, v in columns.items()}, parents=[], origin=r.origin, rights=rights, allow_export=r.allow_export, set_aside=aside,
                               made=dict(how="file", file=Path(r.path).name, part=r.part, sha256=self.store.put_blob(raw), rows=len(frame), preserve_time=True, **detail))

    def _view_sheet(self, r: sheets.ViewSheet, tick) -> dict:
        body = self.store.get(r.sheet, "sheet")
        frame, columns = self.sheet(r.sheet)
        if r.waveform_trial is not None or r.acquisition is not None:
            if r.acquisition and (r.waveform_trial is not None or r.acquisition.sheet != r.sheet):
                raise Refusal("Choose one acquisition from this sheet revision.")
            if r.where or r.by or r.descending:
                raise Refusal("Inspect a complete trial in acquisition order without row filters.")
            return dict(sheet=r.sheet, waveform=recordings.waveform(frame, columns, r.waveform_trial, r.offset, r.sheet, r.acquisition))
        if r.where:
            frame = frame.filter(pl.all_horizontal([sheets.condition(c, columns).fill_null(False) for c in r.where]))
        if r.by:
            if r.by not in columns:
                raise Refusal(f"There is no column {r.by!r}.")
            frame = frame.sort(r.by, descending=r.descending, nulls_last=True, maintain_order=True)
        page = frame.slice(r.offset, r.limit)
        return dict(sheet=r.sheet, found=len(frame), numbers=page["_row"].to_list() if "_row" in page.columns else None, head=sheets.rows(page.select(*columns)), columns=columns, **{k: body[k] for k in ("name", "rows", "quality", "origin", "rights", "set_aside", "made", "parents")})

    def _change_sheet(self, r: sheets.ChangeSheet, tick) -> dict:
        old, others = self.store.get(r.sheet, "sheet"), []

        def fetch(digest):
            others.append(digest)
            return self.sheet(digest)
        frame, columns, report = sheets.apply(*self.sheet(r.sheet), r.steps, fetch)
        origins = {old["origin"], *(self.store.get(d, "sheet")["origin"] for d in others)}
        return self._put_sheet(r.name or old["name"], frame, columns, parents=[r.sheet, *others], origin=origins.pop() if len(origins) == 1 else "MIXED", rights=self._rights([r.sheet, *others]), set_aside=[],
                               made=dict(how="steps", steps=[s.model_dump(mode="json") for s in r.steps], report=report))

    def _rights(self, digests: list[str]) -> str:
        return "; ".join(dict.fromkeys(self.store.get(d, "sheet")["rights"] for d in digests))[:2000]

    def _restore_sheet(self, r: sheets.RestoreSheet, tick) -> dict:
        body = self.store.get(r.sheet, "sheet")
        if r.sheet not in [v["digest"] for v in self.store.history(f"sheet/{r.name}") if v["name"] == f"sheet/{r.name}"]:
            raise Refusal(f"This is not an earlier revision of {r.name}.")
        return dict(digest=self.store.put("sheet", body, f"sheet/{r.name}"), **body)

    def _ask_sheets(self, sheets_: dict[str, str], sql: str, most: int, *, utc: bool = True):
        tables = {name: (frame.drop("_row", strict=False), columns) for name, digest in sheets_.items() for frame, columns in [self.sheet(digest)]}
        return *sheets.ask(tables, sql, most, utc=utc), [c for _, c in tables.values()]

    def _query_sheets(self, r: sheets.QuerySheets, tick) -> dict:
        found, more, _ = self._ask_sheets(r.sheets, r.sql, r.limit)
        return dict(columns=found.columns, head=[[v if isinstance(v, (int, float, bool, str, type(None))) and v == v and abs(v if isinstance(v, (int, float)) else 0) < float("inf") else str(v) for v in row] for row in found.iter_rows()], more=more)

    def _save_query(self, r: sheets.SaveQuery, tick) -> dict:
        found, more, sources = self._ask_sheets(r.sheets, r.sql, sheets.MAX_ANSWER)
        if more:
            raise Refusal(f"The answer has more than {sheets.MAX_ANSWER:,} rows. Narrow the question.")
        if not len(found):
            raise Refusal("The answer has no rows.")
        frame, columns = sheets.typed(found, sources)
        parents = list(dict.fromkeys(r.sheets.values()))
        origins = {self.store.get(d, "sheet")["origin"] for d in parents}
        return self._put_sheet(r.name, frame, columns, parents=parents, origin=origins.pop() if len(origins) == 1 else "MIXED", rights=self._rights(parents), set_aside=[], made=dict(how="sql", sql=r.sql, sheets=r.sheets, time_zone="UTC"))

    @staticmethod
    def export_receipt(path: Path) -> dict:
        files = [path] if path.suffix == ".zip" else [path, path.with_name(path.name + ".about.json")]
        hashes = {}
        for item in files:
            if not item.is_file() or item.is_symlink():
                raise Refusal("Missing or linked export file.")
            with item.open("rb") as stream:
                hashes[item.name] = hashlib.file_digest(stream, "sha256").hexdigest()
        # A byte-identical ZIP made before the current warning policy still needs renewal.
        return dict(format=3 if path.suffix == ".zip" else 2, files=hashes)

    def _export_sheet(self, r: sheets.ExportSheet, tick) -> dict:
        path, body = Path(r.path), self.store.get(r.sheet, "sheet")
        self._check_source(body, exporting=True)
        if path.suffix.lower() not in (".csv", ".xlsx", ".parquet") or not path.parent.is_dir():
            raise Refusal("Export to a .csv, .xlsx or .parquet file in an existing folder.")
        about = path.with_name(path.name + ".about.json")
        if path.exists() or about.exists():
            raise Refusal(f"{path.name} already exists; choose another name.")
        raw = sheets.write(*self.sheet(r.sheet), path.suffix.lower())
        metadata = json.dumps(dict(digest=r.sheet, file=path.name, sha256=hashlib.sha256(raw).hexdigest(), **body), indent=2, ensure_ascii=False)
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            data = Path(folder) / path.name
            info = Path(folder) / about.name
            data.write_bytes(raw)
            info.write_text(metadata, "utf-8")
            about.hardlink_to(info)
            try:
                path.hardlink_to(data)
            except OSError:
                about.unlink()
                raise
        return dict(path=str(path), about=str(about), sha256=hashlib.sha256(raw).hexdigest(), rows=body["rows"])

    def _analyse(self, r: analyse.Analyse, tick) -> dict:
        source = self.store.get(r.sheet, "sheet")
        out = analyse.run(*self.sheet(r.sheet), r.run, tick)
        body = dict(sheet=r.sheet, sheet_name=source["name"], origin=source["origin"], method=r.run.method, request=r.model_dump(mode="json"), **out, environment=_analysis_environment())
        return dict(digest=self.store.put("analyse", body, f"analyse/{source['name']}/{r.run.method}"), **json.loads(canonical(body)))

    # models of any repeated measurement ----------------------------------------------------------

    def _panel(self, r: models.FitModel) -> models.Panel:
        tests = self.sheet(r.sheet)
        return models.Panel(tests, self.sheet(r.exposure_sheet) if r.exposure_sheet else tests, r)

    def fitted(self, digest: str) -> tuple[models.Fitted, models.Panel, dict]:
        body = self.store.get(digest, "fit_model")
        r = models.FitModel(**body["request"])
        panel = self._panel(r)
        return models.Fitted(panel.cut(), r.exposures, r.trend, r.drift, models.unpack(self.store.get_blob(body["draws_file"]))), panel, body

    def _fit_model(self, r: models.FitModel, tick) -> dict:
        r = type(r).model_validate(r.model_dump(mode="json"))
        source, tests = self.store.get(r.sheet, "sheet"), self.sheet(r.sheet)
        out, arrays = models.run(tests, self.sheet(r.exposure_sheet) if r.exposure_sheet else tests, r, tick)
        origin = source["origin"]
        if r.exposure_sheet and self.store.get(r.exposure_sheet, "sheet")["origin"] != origin:
            origin = "MIXED"
        body = dict(name=r.name, sheet=r.sheet, sheet_name=source["name"], origin=origin, method="model", version=models.VERSION, request=r.model_dump(mode="json"), **out, draws_file=self.store.put_blob(models.pack(arrays)),
                    parents=[d for d in (r.exposure_sheet,) if d], environment=environment())
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("fit_model", body, f"model/{r.name}"), **json.loads(canonical(body)))

    def _project_model(self, r: models.ProjectModel, tick) -> dict:
        r = type(r).model_validate(r.model_dump(mode="json"))
        fitted, panel, body = self.fitted(r.model)
        out = dict(model=r.model, name=body["name"], origin=body["origin"], method="projection", request=r.model_dump(mode="json"), **models.project(fitted, panel, body, r, tick), environment=environment())
        out["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("project_model", out, f"projection/{body['name']}"), **json.loads(canonical(out)))

    def _search_plans(self, r: search.SearchPlans, tick) -> dict:
        r = type(r).model_validate(r.model_dump(mode="json"))
        fitted, panel, body = self.fitted(r.model)
        guards = [(g, *self.fitted(g.model)) for g in r.guards]
        origins = {body["origin"], *(other["origin"] for _, _, _, other in guards)}
        origin = body["origin"] if len(origins) == 1 else "MIXED"
        out = dict(model=r.model, name=body["name"], origin=origin, method="search", version=search.VERSION, request=r.model_dump(mode="json"), **search.search(fitted, panel, body, r, guards, tick), parents=[g.model for g in r.guards], environment=environment())
        out["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("search_plans", out, f"search/{body['name']}"), **json.loads(canonical(out)))

    def _plan_question(self, r: question.PlanQuestion, tick) -> dict:
        def newest(prefix: str, first: str | None) -> list[dict]:
            seen = dict.fromkeys(e["name"] for e in self.store.history(prefix))
            out = [self.store.latest(n) for n in seen]
            return [dict(digest=d) for d in ([first] if first else []) + [d for d in out if d != first]]
        tables = [q | {k: self.store.get(q["digest"], "sheet")[k] for k in ("name", "columns")} for q in newest("sheet/", r.sheet)]
        fits = [q | dict(name=b["name"], outcome=b["request"]["outcome"], exposures=[e["column"] for e in b["request"]["exposures"]]) for q in newest("model/", r.model) for b in [self.store.get(q["digest"], "fit_model")] if b["request"]["exposures"]]
        plan = question.plan(r, tables, fits)
        if plan.get("capability") == "calibrate":
            choices = {d["digest"]: self.store.get(d["digest"], "dataset")["name"] for d in newest("dataset/", None)}
            plan["datasets"] = choices
            if r.twin:
                if r.twin.dataset not in choices:
                    raise Refusal("The dataset has changed. Review its latest revision.")
                tests, _ = self.tables(r.twin.dataset)
                if not tests.filter((pl.col("athlete") == r.twin.athlete) & (pl.col("metric") == r.twin.metric)).height:
                    raise Refusal("Choose a person and metric measured together in this dataset.")
        if not plan.get("understood") or plan["missing"]:
            return plan
        tool, args = plan["capability"], plan["request"]
        if tool == "analyse":
            args = dict(sheet=plan["sheet"], run=args)
        elif tool == "fit_model":
            args = dict(sheet=plan["sheet"], **args)
        elif tool not in ("search_plans", "project_model", "calibrate"):
            return plan
        checked = self._checked(tool, args).model_dump(mode="json")
        return plan | dict(review=dict(question=r.model_dump(mode="json"), tool=tool, inputs=checked))

    def execute_review(self, review: dict, tick=lambda fraction: None) -> dict:
        """Rebuild the proposal so edited or stale requests need another review."""
        if not isinstance(review, dict) or not isinstance(review.get("question"), dict):
            raise Refusal("Review a complete proposal first.")
        with self.store.publication():
            return self._execute_current(review, tick)

    def _execute_current(self, review, tick):
        current = self.look("plan_question", review["question"]).get("review")
        if current is None or not _same_review(current, review):
            raise Refusal("The proposal changed. Review it again.")
        inputs = current["inputs"]
        for key, kind in (("sheet", "sheet"), ("model", "fit_model")):
            if key in inputs:
                source = self.store.get(inputs[key], kind)
                if self.store.latest(f"{key}/{source['name']}") != inputs[key]:
                    raise Refusal(f"The {key} has changed. Review its latest revision.")
        if "model" in inputs and not self.look("check_model", {"model": inputs["model"]})["current"]:
            raise Refusal("The model inputs or program have changed. Refit before reviewing another projection.")
        result = self._perform(current["tool"], inputs, "local-agent", tick, review=current)
        tick(1.)
        return result

    def _write_brief(self, r: brief.WriteBrief, tick) -> dict:
        kinds = {o["digest"]: o["kind"] for o in self.store.history()}
        if lost := [d for d in r.results if d not in kinds]:
            raise Refusal(f"No result {lost[0][:12]} in this workspace.")
        self._lineage(r.results, kinds)
        body = dict(title=r.title, parents=r.results, method="brief", version=brief.VERSION, request=r.model_dump(mode="json"), **brief.write(r, [(d, kinds[d], presentation(self.store.get(d))) for d in r.results]), environment=environment())
        # what had already changed when the brief was written; a later replay may find more, so it is not compared
        sources = [b if "sheet_name" in b else self.store.get(b["model"], "fit_model") for b in map(self.store.get, r.results) if "sheet_name" in b or kinds.get(b.get("model")) == "fit_model"]
        body["changed"] = sorted({b["sheet_name"] for b in sources if self.store.latest(f"sheet/{b['sheet_name']}") != b["sheet"]})
        return dict(digest=self.store.put("write_brief", body, f"brief/{r.title}"), **rounded(body))

    def _register_experiment(self, r: experiment.RegisterExperiment, tick) -> dict:
        if (old := self.store.latest(f"experiment/{r.name}")) and experiment.RegisterExperiment(**self.store.get(old)["request"]) != r:
            raise Refusal(f"An experiment called {r.name} is already registered. A registration is not changed. Register a changed one under another name.")
        body = dict(name=r.name, origin="DESIGN", method="experiment", version=experiment.VERSION, request=r.model_dump(mode="json"), **experiment.register(r), environment=environment())
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("register_experiment", body, f"experiment/{r.name}"), **json.loads(canonical(body)))

    def _analyse_experiment(self, r: experiment.AnalyseExperiment, tick) -> dict:
        plan, source = self.store.get(r.experiment, "register_experiment"), self.store.get(r.sheet, "sheet")
        at = next(e["created_at"] for e in self.store.history(f"experiment/{plan['name']}") if e["digest"] == r.experiment)
        earlier = [e for e in self.store.history(f"outcome/{plan['name']}") if self.store.get(e["digest"], "analyse_experiment")["experiment"] == r.experiment]
        body = dict(experiment=r.experiment, name=plan["name"], sheet=r.sheet, sheet_name=source["name"], origin=source["origin"], method="outcome", version=experiment.VERSION, request=r.model_dump(mode="json"),
                    **experiment.analyse(plan, *self.sheet(r.sheet), r, at), environment=environment())
        body["earlier_looks"] = sum(self.store.get(e["digest"])["sheet"] != r.sheet for e in earlier)
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("analyse_experiment", body, f"outcome/{plan['name']}"), **json.loads(canonical(body)))

    def _compare_models(self, r: models.CompareModels, tick) -> dict:
        old, new = self.store.get(r.older, "fit_model"), self.store.get(r.newer, "fit_model")
        a, b = old["request"], new["request"]
        if a["outcome"] != b["outcome"]:
            raise Refusal("The two models have different outcomes.")
        fitted, was, _ = self.fitted(r.older)
        now = models.Panel(self.sheet(b["sheet"]), self.sheet(b["exposure_sheet"] or b["sheet"]), models.FitModel(**a))
        known = set(was.tests.select("_who", "_t").iter_rows())
        late = sum(1 for w, t in now.tests.select("_who", "_t").iter_rows() if t <= old["until"] and (w, t) not in known)
        return rounded(models.compare(old, new, models.tested(fitted, now, old["until"]), late))

    def _check_model(self, r: models.CheckModel, tick) -> dict:
        body, why = self.store.get(r.model, "fit_model"), []
        for digest in filter(None, (body["request"]["sheet"], body["request"]["exposure_sheet"])):
            name = self.store.get(digest, "sheet")["name"]
            if (newest := self.store.latest(f"sheet/{name}")) != digest:
                why.append(dict(reason="data", text=f"{name} has a newer revision.", sheet=digest, newest=newest))
        if not _same_code(body["environment"], environment()):
            why.append(dict(reason="program", text="The program has changed since. Recompute it to see whether the numbers do."))
        if (newest := self.store.latest(f"model/{body['name']}")) != r.model:
            why.append(dict(reason="revision", text="A newer revision of this model exists.", newest=newest))
        return dict(model=r.model, current=not why, why=why)

    # what the records say, without a model --------------------------------------------------------

    def _load_check(self, r: Loads, tick) -> dict:
        d = monitor.diary(self.tables(r.dataset)[1], r.dose)
        people = self._people(r.dataset, r.who, d.athletes)
        result = monitor.loads(d, people, r.weeks)
        out = dict(zip(people, availability.absent(d, self.injuries(r.dataset), people)[:, -1]))
        for row in result["athletes"]:
            row["out"] = bool(out[row["athlete"]])
        return self._described("load_check", r, "DESCRIPTIVE", result | dict(unit=data.DOSES[r.dose][1]),
                               ["Load compared with the athlete's own weeks. It says nothing about injury risk: managing load by such ratios did not reduce injuries when tested."])

    def _tested(self, dataset: str, metric: str, who: squad.Who) -> tuple[dict, list[str]]:
        found = monitor.test_days(self.tables(dataset)[0], metric)
        return found, self._people(dataset, who, list(found))

    def _after_match(self, r: AfterMatch, tick) -> dict:
        tests, people = self._tested(r.dataset, r.metric, r.who)
        result = monitor.after_match(monitor.diary(self.tables(r.dataset)[1], "session_rpe"), tests, people, r.minutes, r.longest)
        return self._described("after_match", r, "DESCRIPTIVE", result,
                               ["The average of these athletes. Training between the match and the test is part of the difference, and an average back at zero does not show that each athlete has recovered."])

    def _real_change(self, r: RealChange, tick) -> dict:
        return self._described("real_change", r, "DESCRIPTIVE", monitor.real_change(*self._tested(r.dataset, r.metric, r.who), r.latest, r.baseline, r.smallest),
                               ["Test noise is taken from each athlete's own earlier tests and shared across the squad when there are few."])

    def _programme(self, r: Programme, tick) -> dict:
        if r.end <= r.start:
            raise Refusal("The programme must end after it starts.")
        tests, treated = self._tested(r.dataset, r.metric, r.who)
        others = self._people(r.dataset, r.against, list(tests)) if r.against else []
        if both := set(treated) & set(others):
            raise Refusal(f"{min(both)} is in both groups.")
        notes = (["No comparison group: these athletes might have changed as much without the programme."] if not others else
                 [] if r.randomised else ["Athletes were not assigned at random, so other differences between the groups could explain this."])
        return self._described("programme", r, "COMPARED" if others else "DESCRIPTIVE", monitor.programme(tests, treated, others, r), notes)

    def _availability(self, r: Availability, tick) -> dict:
        d, injuries, roster = monitor.diary(self.tables(r.dataset)[1], "session_rpe"), self.injuries(r.dataset), self.roster(r.dataset)
        people = self._people(r.dataset, r.who, d.athletes)
        result = availability.simulate(d, injuries, people, squad.group(roster, people, r.group_by, None), r) | dict(record=availability.record(d, injuries, people))
        notes = ["Injuries are drawn from rates per hour for the whole squad. It cannot say who will be injured."]
        if r.rates == "football":
            notes.append("Your record is combined with published rates from men's elite football. For another sport, level or sex, use only your own record.")
        if any(s.programme for s in r.seasons):
            notes.append("The effect of a prevention programme is drawn from the range expected in a new team, which includes no benefit. The evidence is of very low certainty.")
        return self._described("availability", r, "SIMULATED", result, notes)

    def _return_plan(self, r: Comeback, tick) -> dict:
        tests, exposures = self.tables(r.dataset)
        found = {m: monitor.test_days(tests, m) for m in sorted(set(tests["metric"]))}
        return self._described("return_plan", r, "PLAN", comeback.plan(monitor.diary(exposures, r.dose), self.injuries(r.dataset), found, r) | dict(unit=data.DOSES[r.dose][1]),
                               ["A load plan, not a clearance. Whether and when this athlete returns is a medical decision."])

    def _check_data(self, r: CheckData, tick) -> dict:
        tests, exposures = self.tables(r.dataset)
        rows = []
        for athlete in sorted(set(tests["athlete"]) | set(exposures["athlete"])):
            for metric in sorted(set(tests.filter(pl.col("athlete") == athlete)["metric"])) or [None]:
                row = dict(athlete=athlete, metric=metric, ready=False, reason="", test_days=0)
                try:
                    if metric is None:
                        raise Refusal(f"{athlete} has no tests.")
                    found = data.athlete_series(tests, exposures, athlete, metric, r.dose, r.unknown)
                    row |= dict(ready=True, test_days=len(found.series.y))
                except Refusal as error:
                    row["reason"] = str(error)
                    row["test_days"] = tests.filter((pl.col("athlete") == athlete) & (pl.col("metric") == metric))["date"].n_unique() if metric else 0
                rows.append(row)
        return dict(rows=rows)

    # twins ------------------------------------------------------------------------------------

    def _calibrate(self, r: Calibrate, tick) -> dict:
        origin = self.store.get(r.dataset, "dataset")["origin"]
        tests, exposures = self.tables(r.dataset)
        found = data.athlete_series(tests, exposures, r.athlete, r.metric, r.dose, r.unknown)
        priors = Priors()
        posterior = response.fit(found.series, r.family, priors)
        validation = response.validate(found.series, (r.family, *LOAD_FREE), priors, tick=lambda f: tick(0.95 * f))
        gate = response.support(validation, r.family)
        leads = response.lead_table(validation, r.family)
        draws = simulate.draw(posterior, r.draws, r.seed)
        level = float(np.mean(found.series.y))
        prior_sd = dict(a=priors.effect_fraction * level, g=priors.effect_fraction * level)
        parameters = {}
        for key, values in (("a", draws.a), ("g", draws.g), ("tau1", draws.tau1), ("tau2", draws.tau2), ("sigma", draws.sigma)):
            if key in ("g", "tau2") and r.family == "fitness_only":
                continue
            learned = (1 - np.log(values).var() / priors.tau_log_sd**2 if key.startswith("tau") else
                       1 - values.var() / prior_sd[key]**2 if key in prior_sd else None)
            q = np.quantile(values, [0.025, 0.1, 0.5, 0.9, 0.975])
            parameters[key] = dict(zip(("low95", "low80", "median", "high80", "high95"), map(float, q)),
                                   learned=None if learned is None else float(np.clip(learned, 0, 1)))
        fitted = posterior.predict(found.series.day)
        body = dict(
            athlete=r.athlete, metric=r.metric, unit=found.unit, dose=r.dose, dose_unit=data.DOSES[r.dose][1], family=r.family,
            dataset=r.dataset, origin=origin, unknown=r.unknown, seed=r.seed, draws=r.draws, draws_file=self.store.put_blob(_npz(draws)),
            start=found.start.isoformat(), now=found.now.isoformat(), habitual=found.habitual,
            usual_week=simulate.usual_week(found.dose, found.now.weekday()), dose_range=found.support(),
            priors=asdict(priors), parameters=parameters, gate=gate, leads=leads, horizon=response.validated_horizon(leads),
            baseline_horizon=response.validated_horizon(response.lead_table(validation, gate["baseline"])),
            status="SUPPORTED" if gate["supported"] else "NOT SUPPORTED",
            within_session_sd=found.within_session_sd, assumptions=found.assumptions,
            series=dict(day=found.series.day.tolist(), value=found.series.y.tolist(), trials=found.trials, dose=found.dose.tolist(),
                        fitted=fitted.mean.tolist()),
            forecasts={f: [x for x in validation[f]["forecasts"] if x["step"] == 1] for f in (r.family, gate["baseline"])},
            environment=environment())
        body["precision"] = "canonical-json/1"
        digest = self.store.put("twin", body, f"twin/{r.athlete}/{r.metric}/{r.dose}")
        return dict(digest=digest, **json.loads(canonical(body)))

    def _pool(self, r: Pool, tick) -> dict:
        members, twins, _ = self.members(sorted(set(r.twins)))
        t = list(twins.values())
        if len({x["metric"] for x in t}) != 1 or any(x["family"] != "fitness_fatigue" for x in t):
            raise Refusal("A squad model needs two-component models of one outcome.")
        level = np.array([m.usual for m in members])
        gate = pool.gate([x["gate"]["gain"] for x in t], [x["gate"]["gain_se"] for x in t])
        found, draws = pool.join([self._refit(x, x["family"]) for x in t], level, r.draws, r.seed, tick=tick)
        if found["effective"] < pool.MIN_EFFECTIVE:
            raise Refusal("The squad model could not be computed reliably; check athletes with extreme responses.")
        interval = lambda x: {k: 100 * v for k, v in squad._interval(x).items()}  # noqa: E731
        rows = []
        for i, (m, x) in enumerate(zip(members, t)):
            alone = self.draws(x)
            rows.append(dict(athlete=m.athlete, twin=m.digest, alone=x["status"], gain=x["gate"]["gain"], effects={
                name: dict(alone=interval(one / m.usual), squad=interval(found["theta"][i, :, k])) for k, (name, one) in enumerate((("slow", alone.a), ("fast", alone.g)))}))
        buffer = io.BytesIO()
        np.savez_compressed(buffer, **{k: np.array([getattr(d, k) for d in draws], np.float32) for k in vars(draws[0]) if k != "now"})
        body = dict(twins=[m.digest for m in members], request=r.model_dump(mode="json"), dataset=t[0]["dataset"], origin=t[0]["origin"], metric=t[0]["metric"], unit=t[0]["unit"],
                    dose=t[0]["dose"], status="SUPPORTED" if gate["supported"] else "NOT SUPPORTED", gate=gate, effective=found["effective"], athletes=rows,
                    squad={name: dict(mean=interval(found["mean"][:, k]), spread=interval(found["omega"][:, k])) for k, name in enumerate(("slow", "fast"))},
                    draws_file=self.store.put_blob(buffer.getvalue()), version=pool.VERSION, environment=environment())
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("pool", body, f"pool/{t[0]['metric']}/{t[0]['dose']}"), **json.loads(canonical(body)))

    def model(self, twin: str, pooled: str | None = None) -> tuple[dict, simulate.Draws]:
        """An athlete's model and draws, informed by the squad model when one is given and supported."""
        t = self.store.get(twin, "twin")
        if not pooled:
            return t, self.draws(t)
        self._dataset(t["dataset"])
        p = self.store.get(pooled, "pool")
        if twin not in p["twins"] or p["dataset"] != t["dataset"]:
            raise Refusal(f"{t['athlete']} is not part of that squad model.")
        if p["status"] != "SUPPORTED":
            raise Refusal("Across the squad, training does not improve forecasts of unseen tests, so the squad model cannot be used.")
        with np.load(io.BytesIO(self.store.get_blob(p["draws_file"]))) as stored:
            row = p["twins"].index(twin)
            return {**t, "status": "SUPPORTED"}, simulate.Draws(len(t["series"]["dose"]), **{k: stored[k][row].astype(float) for k in stored.files})

    def draws(self, twin: dict) -> simulate.Draws:
        self._dataset(twin["dataset"])
        with np.load(io.BytesIO(self.store.get_blob(twin["draws_file"]))) as stored:
            return simulate.Draws(len(twin["series"]["dose"]), **{k: stored[k] for k in stored.files})

    def limits(self, twin: dict, scenarios: list[Scenario | simulate.Plan]) -> list[dict]:
        """Everything that makes these scenarios exploratory for this twin."""
        found = []
        if twin["status"] != "SUPPORTED":
            g = twin["gate"]
            found.append(dict(code="NO_TRAINING_SIGNAL", scenario=None, message=(
                f"Held-out tests do not show that dose predicts {twin['metric']} for {twin['athlete']} "
                f"(log-score gain {g['gain']:.1f} over the {g['baseline']} model; more than 4 is needed).")))
        lead = _lead(twin, max(len(s.dose) for s in scenarios))
        if lead > twin["horizon"]:
            found.append(dict(code="BEYOND_VALIDATED_HORIZON", scenario=None, message=(
                f"The plan ends {lead} days after the last test; forecasts for this twin are validated to {twin['horizon']} days.")))
        past = np.asarray(twin["series"]["dose"])
        paths = [(s, share) for s in scenarios for share in sorted({1.0, s.adherence}, reverse=True)]  # as planned, and as expected to be done
        for s, share in paths:
            if any(f["scenario"] == s.name for f in found):
                continue
            path = np.r_[past, np.multiply(s.dose, share)]
            for window, (low, high) in twin["dose_range"].items():
                w = int(window)
                future = np.convolve(path, np.ones(w) / w, mode="valid")[len(past) - w + 1:]
                worst = "above" if future.max() > high * (1 + RANGE_MARGIN) else "below" if future.min() < low * (1 - RANGE_MARGIN) else None
                if worst:
                    value = future.max() if worst == "above" else future.min()
                    found.append(dict(code="OUTSIDE_DOSE_RANGE", scenario=s.name, message=(
                        f"{s.name}: the {w}-day dose reaches {value * 7:,.0f} {twin['dose_unit']}/week, {worst} the "
                        f"{low * 7:,.0f} to {high * 7:,.0f} this athlete has done.")))
        return found

    def _status(self, twin: dict, scenarios: list[Scenario], accept: bool) -> tuple[str, list[dict]]:
        found = self.limits(twin, scenarios)
        if found and not accept:
            raise Limit(" ".join(f["message"] for f in found) + " Run it as exploratory to see model output anyway.")
        return ("EXPLORATORY" if found else "WITHIN VALIDATED LIMITS"), found

    # simulation -------------------------------------------------------------------------------

    def _simulate(self, r: Simulate, tick) -> dict:
        twin, draws = self.model(r.twin, r.pool)
        status, limits = self._status(twin, r.scenarios, r.accept_exploratory)
        plans = [_plan(s) for s in r.scenarios]
        horizon = len(plans[0].dose)
        day = r.day or horizon
        paths = simulate.run(draws, plans, twin["habitual"], r.seed)
        tick(0.6)
        summary = simulate.summarise(paths, day, r.reference, r.difference)
        past = len(twin["series"]["dose"])
        ahead = self._refit(twin, twin["gate"]["baseline"]).predict(np.arange(past, past + horizon + 1))
        body = dict(twin=r.twin, request=r.model_dump(mode="json", exclude={"twin"}), status=status, limits=limits, origin=twin["origin"],
                    metric=twin["metric"], unit=twin["unit"], now=twin["now"], summary=summary,
                    bands={p.name: simulate.bands(paths[p.name]).tolist() for p in plans},
                    baseline=dict(model=twin["gate"]["baseline"], low80=ahead.quantile(0.1).tolist(), median=ahead.quantile(0.5).tolist(),
                                  high80=ahead.quantile(0.9).tolist()),
                    environment=environment())
        body["precision"] = "canonical-json/1"
        digest = self.store.put("simulation", body, f"simulation/{twin['athlete']}/{twin['metric']}")
        return dict(digest=digest, **json.loads(canonical(body)))

    def _design(self, twin, weeks, name="Hold", **kwargs) -> simulate.Plan:
        return simulate.block(name, twin["usual_week"], weeks * 7, date.fromisoformat(twin["now"]).weekday(), **kwargs)

    def _sensitivity(self, r: Sensitivity, tick) -> dict:
        twin, draws = self.model(r.twin, r.pool)
        value = lambda key, end, default: r.ranges[key][end] if key in r.ranges else default  # noqa: E731
        light = dict(volume=value("volume", 0, 1.0) * value("adherence", 0, 1.0), taper_days=round(value("taper_days", 1, 0)), taper_cut=value("taper_cut", 1, 0))
        corners = [self._design(twin, r.weeks, name="The lightest plan in this range", **light),
                   self._design(twin, r.weeks, name="The heaviest plan in this range", volume=value("volume", 1, 1.0))]
        status, limits = self._status(twin, corners, r.accept_exploratory)
        result = simulate.sensitivity(draws, twin["habitual"], twin["usual_week"], r.weeks * 7,
                                      date.fromisoformat(twin["now"]).weekday(), dict(r.ranges), r.seed)
        body = dict(twin=r.twin, request=r.model_dump(mode="json", exclude={"twin"}), status=status, limits=limits, origin=twin["origin"],
                    unit=twin["unit"], result=result, environment=environment())
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("sensitivity", body, f"sensitivity/{twin['athlete']}/{twin['metric']}"), **json.loads(canonical(body)))

    def _sweep(self, r: Sweep, tick) -> dict:
        twin, draws = self.model(r.twin, r.pool)
        make = lambda d, c: self._design(twin, r.weeks, volume=r.volume, taper_days=int(d), taper_cut=float(c))  # noqa: E731
        hold = self._design(twin, r.weeks)
        cells = [self.limits(twin, [make(d, c)]) for c in r.taper_cuts for d in r.taper_days]
        outside = [any(f["code"] == "OUTSIDE_DOSE_RANGE" for f in cell) for cell in cells]
        status, limits = self._status(twin, [hold], r.accept_exploratory)
        if any(outside) and (r.accept_exploratory or all(outside)):
            beyond = dict(code="OUTSIDE_DOSE_RANGE", scenario=None, message=f"{sum(outside)} of these {len(outside)} plans go beyond the loads this athlete has done.")
            if not r.accept_exploratory:
                raise Limit(beyond["message"] + " Run it as exploratory to see model output anyway.")
            status, limits = "EXPLORATORY", [*limits, beyond]
        result = simulate.sweep(draws.take(slice(0, 2000)), make, r.taper_days, r.taper_cuts, twin["habitual"], r.seed, hold)
        result["outside"] = np.reshape(outside, (len(r.taper_cuts), len(r.taper_days))).tolist()
        if not r.accept_exploratory:  # cells the athlete's record cannot support stay empty, not coloured
            for key in ("delta", "probability"):
                result[key] = [[None if o else v for v, o in zip(row, mask)] for row, mask in zip(result[key], result["outside"])]
        body = dict(twin=r.twin, request=r.model_dump(mode="json", exclude={"twin"}), status=status, limits=limits, origin=twin["origin"],
                    unit=twin["unit"], result=result, environment=environment())
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("sweep", body, f"sweep/{twin['athlete']}/{twin['metric']}"), **json.loads(canonical(body)))

    def _stress(self, r: Stress, tick) -> dict:
        twin, draws = self.model(r.twin, r.pool)
        _more_is_better(twin["metric"])
        if (r.day or 1) > len(r.scenario.dose):
            raise Refusal(f"This plan is {len(r.scenario.dose)} days long; choose a day within it.")
        status, limits = self._status(twin, [r.scenario], r.accept_exploratory)
        result = simulate.worst_case(draws, _plan(r.scenario), twin["habitual"], r.day or len(r.scenario.dose), r.missed, r.deviation)
        body = dict(twin=r.twin, request=r.model_dump(mode="json", exclude={"twin"}), status=status, limits=limits, origin=twin["origin"],
                    unit=twin["unit"], result=result, environment=environment())
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("stress", body, f"stress/{twin['athlete']}/{twin['metric']}"), **json.loads(canonical(body)))

    # squads -----------------------------------------------------------------------------------

    def members(self, digests: list[str], pools: list[str] = ()) -> tuple[list[squad.Member], dict[str, dict], pl.DataFrame]:
        key = (tuple(digests), tuple(pools))
        if key in self._loaded:
            return self._loaded[key]
        twins = {d: self.store.get(d, "twin") for d in dict.fromkeys(digests)}
        if len({t["dataset"] for t in twins.values()}) != 1 or len({t["dose"] for t in twins.values()}) != 1:
            raise Refusal("Compare models built from one dataset and one training measure.")
        self._dataset(next(iter(twins.values()))["dataset"])
        if len({(t["athlete"], t["metric"]) for t in twins.values()}) != len(twins):
            raise Refusal("Choose one model for each athlete and outcome.")
        informed = {d: p for p in pools for d in self.store.get(p, "pool")["twins"]}
        found = []
        for digest, t in twins.items():
            if digest in informed:
                (twins[digest], draws), basis = self.model(digest, informed[digest]), "squad"
            elif t["status"] == "SUPPORTED":
                draws, basis = self.draws(t), "own"
            else:
                draws, basis = simulate.draw(self._refit(t, t["gate"]["baseline"]), t["draws"], t["seed"]), "tests"
            found.append(squad.Member(t["athlete"], t["metric"], digest, draws, basis, t["habitual"], tuple(t["usual_week"]),
                                      date.fromisoformat(t["now"]), t["dose"], float(np.mean(t["series"]["value"]))))
        while len(self._loaded) >= 4:
            self._loaded.pop(next(iter(self._loaded)))
        self._loaded[key] = found, twins, self.roster(next(iter(twins.values()))["dataset"])
        return self._loaded[key]

    @staticmethod
    def _refit(twin: dict, family: str) -> response.Posterior:
        """The stored series and priors under a model family; takes milliseconds and is deterministic."""
        s = twin["series"]
        series = response.Series(np.asarray(s["dose"]) / twin["habitual"] - 1, np.asarray(s["day"]), np.asarray(s["value"]))
        return response.fit(series, family, Priors(**{**twin["priors"], "lambdas": tuple(twin["priors"]["lambdas"])}))

    def _suitable(self, members, twins, roster, scenarios, latest, on, accept, need_training) -> tuple[list, list[dict], list[dict]]:
        """Members that can be used, those left out with reasons, and limits that make the rest exploratory."""
        kept, out, limits = [], [], []
        squad.horizon(latest, on)
        for m in members:
            reason, beyond = None, False
            if (behind := (latest - m.now).days) > squad.STALE_DAYS:
                reason = f"Records end {behind} days before the rest of the squad's."
            elif need_training and not m.trained:
                reason = "Training does not improve forecasts of this athlete's tests, so a plan's effect cannot be estimated."
            else:
                t = twins[m.digest]
                found = []
                if m.trained:
                    found = self.limits(t, [squad.build_plan(m, s, roster, latest, on) for s in scenarios])
                elif (lead := _lead(t, (on - m.now).days)) > t["baseline_horizon"]:
                    found = [dict(message=f"Forecasts are checked to {t['baseline_horizon']} days after a test; this date is {lead} days after the last one.")]
                if found and not accept:
                    beyond = True
                    reason = " ".join(x["message"] for x in found)
                limits += [dict(athlete=m.athlete, metric=m.metric, message=x["message"]) for x in found if accept]
            if reason:
                out.append(dict(athlete=m.athlete, metric=m.metric, reason=reason, acceptable=beyond))
            else:
                kept.append(m)
        return kept, out, limits

    def _squad(self, r: SquadSimulate, tick) -> dict:
        members, twins, roster = self.members(r.twins, r.pools)
        if len({m.metric for m in members}) != 1:
            raise Refusal("Compare plans on one outcome at a time.")
        names = [s.name for s in r.scenarios]
        if len(set(names)) != len(names) or r.reference not in names:
            raise Refusal("Scenario names must be unique and include the reference.")
        chosen, start = set(squad.select(roster, [m.athlete for m in members], r.who)), squad.first_day(members)
        members, left_out, limits = self._suitable([m for m in members if m.athlete in chosen] or _nobody(), twins, roster, r.scenarios, start, r.on, r.accept_exploratory, True)
        if not members:
            raise _none(left_out)("No chosen athlete can be simulated. " + " ".join(f"{x['athlete']}: {x['reason']}" for x in left_out[:3]))
        tick(0.2)
        groups = squad.group(roster, [m.athlete for m in members], r.group_by, r.bands)
        values, average, load = squad.paths(members, r.scenarios, roster, start, r.on, r.seed)
        result = squad.contrasts(values, members, names, r.reference, groups) | dict(timeline=squad.timeline(average, load, names, r.reference))
        first = twins[members[0].digest]
        body = dict(twins=sorted(m.digest for m in members), request=r.model_dump(mode="json"), origin=first["origin"], metric=first["metric"], unit=first["unit"],
                    status="EXPLORATORY" if limits else "WITHIN VALIDATED LIMITS", limits=limits, left_out=left_out, result=result, environment=environment())
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("squad", body, f"squad/{first['metric']}"), **json.loads(canonical(body)))

    def _rank(self, r: Rank, tick) -> dict:
        members, twins, roster = self.members(r.twins, r.pools)
        metrics = sorted({m.metric for m in members})
        for metric in metrics:
            _more_is_better(metric)
        weights = r.weights or ({metrics[0]: 1.0} if len(metrics) == 1 else {})
        if set(weights) != set(metrics) or sum(weights.values()) <= 0:
            raise Refusal("Give a weight to every outcome being compared; the lab does not choose them.")
        chosen, start = set(squad.select(roster, sorted({m.athlete for m in members}), r.who)), squad.first_day(members)
        members, left_out, limits = self._suitable([m for m in members if m.athlete in chosen] or _nobody(), twins, roster, [r.plan], start, r.on, r.accept_exploratory, False)
        have = {a: {m.metric for m in members if m.athlete == a} for a in {m.athlete for m in members}}
        left_out += [dict(athlete=a, metric=None, acceptable=False, reason="Some of the chosen outcomes cannot be forecast for this athlete.") for a, k in sorted(have.items()) if k != set(metrics)]
        athletes = sorted(a for a, k in have.items() if k == set(metrics))
        if len(athletes) < 2:
            raise _none(left_out)("At least two athletes with a usable forecast are needed. " + " ".join(f"{x['athlete']}: {x['reason']}" for x in left_out[:3]))
        mass = {}
        if r.scale == "mass":
            if "body_mass" not in roster.columns or not roster["body_mass"].dtype.is_numeric():
                raise Refusal("Scaling by body mass needs a numeric body_mass column in the roster.")
            mass = {x["athlete"]: x["body_mass"] for x in roster.iter_rows(named=True) if x["body_mass"]}
            if missing := [a for a in athletes if a not in mass]:
                raise Refusal(f"{missing[0]} has no body mass in the roster.")
        outcomes, total, standard = [], 0, []
        for index, metric in enumerate(metrics):
            mine = sorted((m for m in members if m.metric == metric and m.athlete in athletes), key=lambda m: m.athlete)
            value = squad.paths(mine, [r.plan], roster, start, r.on, r.seed + 1000 * index)[0][0]
            usual = np.array([m.usual for m in mine])
            if r.scale == "own":
                value = 100 * (value / usual[:, None] - 1)
            elif r.scale == "mass":
                value = value / np.array([mass[m.athlete] ** r.exponent for m in mine])[:, None]
            outcomes.append(dict(metric=metric, unit="%" if r.scale == "own" else twins[mine[0].digest]["unit"], athletes=[
                dict(athlete=m.athlete, basis=m.basis, usual=m.usual, **squad._interval(value[i]), **place)
                for i, (m, place) in enumerate(zip(mine, squad.ranking(value, r.top)))]))
            centre = value.mean(axis=1)  # standardised by the spread between these athletes, so outcomes in different units can be weighed
            scaled = (value - centre.mean()) / centre.std(ddof=1)
            standard.append(scaled.mean(axis=1))
            if index:  # a pooled and an unpooled outcome can hold different numbers of draws; any prefix is a valid sample
                total, scaled = total[:, :scaled.shape[1]], scaled[:, :total.shape[1]]
            total = total + weights[metric] / sum(weights.values()) * scaled
            tick((index + 1) / len(metrics))
        groups = squad.group(roster, athletes, r.group_by, r.bands)
        combined = [dict(athlete=a, group=groups.get(a), **squad._interval(total[i]), **place) for i, (a, place) in enumerate(zip(athletes, squad.ranking(total, r.top)))]
        if len(metrics) > 1:  # shows how far the answer rests on the user's weights
            for row, share in zip(combined, squad.weight_stability(np.array(standard), r.top, r.seed)):
                row["top_under_any_weights"] = float(share)
        origin = next(iter(twins.values()))["origin"]
        body = dict(twins=sorted(m.digest for m in members if m.athlete in athletes), request=r.model_dump(mode="json"), origin=origin, weights=weights,
                    status="EXPLORATORY" if limits else "WITHIN VALIDATED LIMITS", limits=limits, left_out=left_out, outcomes=outcomes, combined=combined,
                    withheld=[dict(output="below_usual", reason=squad.BELOW_WITHDRAWN)],
                    meaning="The expected level on that date: not one test result, which also varies by chance, and not match performance. Outcomes are treated as independent, and so are athletes apart from what a squad model shares.", environment=environment())
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put("rank", body, "rank/" + "+".join(metrics)), **json.loads(canonical(body)))

    def _group(self, r, need_training: bool, scenarios: list | None = None):
        """The athletes a one-plan question can use, and the parts every such result shares."""
        members, twins, roster = self.members(r.twins, r.pools)
        if len({m.metric for m in members}) != 1:
            raise Refusal("Ask about one outcome at a time.")
        chosen, start = set(squad.select(roster, [m.athlete for m in members], r.who)), squad.first_day(members)
        members, left_out, limits = self._suitable([m for m in members if m.athlete in chosen] or _nobody(), twins, roster, scenarios or [r.plan], start, r.on, r.accept_exploratory, need_training)
        if not members:
            raise _none(left_out)("No chosen athlete can be simulated. " + " ".join(f"{x['athlete']}: {x['reason']}" for x in left_out[:3]))
        first = twins[members[0].digest]
        shared = dict(twins=sorted(m.digest for m in members), request=r.model_dump(mode="json"), origin=first["origin"], metric=first["metric"], unit="%",
                      status="EXPLORATORY" if limits else "WITHIN VALIDATED LIMITS", limits=limits, left_out=left_out)
        return members, twins, roster, start, shared

    def _keep(self, kind: str, shared: dict, result: dict, meaning: str) -> dict:
        body = shared | dict(result=result, meaning=meaning, environment=environment())
        body["precision"] = "canonical-json/1"
        return dict(digest=self.store.put(kind, body, f"{kind}/{shared['metric']}"), **json.loads(canonical(body)))

    def _forecast(self, r: Forecast, tick) -> dict:
        members, _, roster, start, shared = self._group(r, False)
        return self._keep("forecast", shared, squad.forecast(squad.daily(members, r.plan, roster, start, r.on, r.seed), members),
                          "Days hold all chosen athletes together: where one of them, picked at random, is expected to be. One test also varies by chance.")

    def _squad_sweep(self, r: SquadSweep, tick) -> dict:
        members, twins, roster, start, shared = self._group(r, True)
        result, beyond = squad.sweep(members, twins, roster, start, r, RANGE_MARGIN)
        if beyond.any():
            shared |= dict(status="EXPLORATORY", limits=[*shared["limits"], dict(message=f"{int((beyond > 0).sum())} of {len(beyond)} versions take at least one athlete beyond the loads they have done.")])
        return self._keep("squad_sweep", shared, result, "Differences from the plan as given. This kind of model favours long, deep tapers, so an edge of the grid is not a best plan.")

    def _session_value(self, r: SessionValue, tick) -> dict:
        members, _, roster, start, shared = self._group(r, True)
        return self._keep("session_value", shared, squad.session_value(members, roster, start, r.on, r.plan, r.seed), "One session done, compared with the same session missed. A session that costs on this date may still build later.")

    # evidence ---------------------------------------------------------------------------------

    def _workflow(self, r: Workflow, tick):
        # Preserve exact inputs and outputs together. A refused node publishes nothing.
        outputs, tables, cautions = [], [], []
        graph, results = [], []
        numerical = any(isinstance(step, (SummaryStep, TableStep)) for step in r.steps)
        if r.links is not None:
            if len(r.links) != len(r.steps):
                raise Refusal("Assign one evidence record to each analysis.")
            for i, link in enumerate(r.links, 1):
                if len(set(link.requires)) != len(link.requires) or any(j >= i for j in link.requires):
                    raise Refusal("Each dependency must refer to a distinct earlier analysis.")
        if len({canonical(step.model_dump(mode="json")) for step in r.steps}) != len(r.steps):
            raise Refusal("Remove duplicate analyses from the workflow.")
        for index, step in enumerate(r.steps):
            tick(index/len(r.steps))
            def progress(f):
                tick((index+f)/len(r.steps))
            port = step.run if isinstance(step, SummaryStep) else getattr(step, "input", None)
            if port:
                source = port.source-1
                if source >= index or r.links is None or source+1 not in r.links[index].requires:
                    raise Refusal("Declare the earlier numerical source as a dependency.")
                out = (table_port(step, r.steps[source], results[source], progress,
                                  self.store.get(step.sheet, "sheet")["columns"]) if isinstance(step, TableStep) else
                       summarize_port(step, r.steps[source], results[source], self.sheet(step.sheet)[1], progress))
            else:
                if step.run.method not in analyse.RUN:
                    raise Refusal("Choose a supported research analysis for each workflow step.")
                out = self.preview("analyse", step, progress)
            results.append(out)
            if "worker" in out:
                out["worker"] = {k:v for k,v in out["worker"].items() if k!="measured"}
            if r.links is not None:
                link = r.links[index]
                # Include upstream receipts so a change invalidates every descendant.
                node = dict(step=index+1, method=step.run.method, revision=step.sheet,
                            handoff=link.model_dump(), dependencies=[graph[j-1]["receipt"] for j in link.requires])
                if port:
                    node["input"] = dict(source=port.source, port=port.port if isinstance(step, SummaryStep) else results[source]["tables"][port.table-1]["title"],
                                         receipt=graph[port.source-1]["receipt"])
                payload = dict(node=node, analysis={k:v for k,v in out.items() if k not in ("digest","environment")})
                node["receipt"] = hashlib.sha256(canonical(payload).encode()).hexdigest()
                graph.append(node)
            outputs.append({k:v for k,v in out.items() if k not in ("digest","environment","tables","cautions")})
            tables.extend(t | dict(title=f"{index+1}. {t['title']}") for t in out["tables"])
            cautions.extend(f"{index+1}. {note}" for note in out["cautions"])
        tick(1.)
        origins = {out["origin"] for out in outputs}
        body = dict(question=r.question, request=r.model_dump(mode="json"), status="EXPLORATORY",
                    origin=origins.pop() if len(origins)==1 else "MIXED", environment=_analysis_environment(),
                    parents=list(dict.fromkeys(step.sheet for step in r.steps)), nodes=outputs,
                    tables=tables, cautions=cautions, left_out=0, checks=[], figure=None,
                    reading=r.question + " " + " ".join(node["reading"] for node in outputs),
                    handoff=r.handoff)
        if graph:
            body["evidence_graph"] = dict(version=2 if numerical else 1, analyses=graph)
            if numerical:
                body["cautions"].append("Only named ports transfer numerical values. Roles record handoffs only.")
            else:
                body["cautions"].append("Links document evidence dependencies only. Roles are handoffs, not independent approvals.")
        else:
            body["request"].pop("links", None)  # preserve version-one workflow replay
        return dict(digest=self.store.put("workflow",body,"workflow/"+r.question), **json.loads(canonical(body)))

    def _research(self, r: Research, tick):
        try:
            from . import dynamic, mechanics, observations, trial
        except ImportError as exc:
            raise Refusal("The matching DynamisStats research provider is unavailable.") from exc

        protocol = trial.register(r.seed+3)
        plan = dict(origin="SYNTHETIC", protocol=protocol)
        parent = hashlib.sha256(("pulse_protocol\n" + canonical(plan)).encode()).hexdigest()
        tick(.1)
        channels = ("force", "velocity") if r.velocity else ("force",)
        try:
            stream = r.seed + int(r.person[1:]) * 1_000_010
            twin = dynamic.filter_twin(observations.fixture(stream, r.person), r.person, r.cutoff, channels=channels)
            tick(.35)
            scenarios = mechanics.compare(twin, r.budget, r.seed+1, sensitivity=r.sensitivity, impulse_cap=r.impulse_cap,
                                          triple_stress=r.triple_stress)
            tick(.75)
            experiment = trial.conduct(protocol, r.seed+4)
        except (ValueError, ImportError) as error:
            raise Refusal(str(error)) from error
        tick(.95)
        body = rounded(dict(origin="SYNTHETIC", status="exploratory", parents=[parent],
                            request=r.model_dump(), environment=environment(),
                            limits=[dict(message=v) for v in (twin["limits"], scenarios["limits"], protocol["assumptions"])],
                            result=dict(state=twin, scenarios=scenarios, protocol=protocol, trial=experiment)))
        return dict(digest=None, **body)

    def _replay(self, r: Replay, tick) -> dict:
        kind = next((o["kind"] for o in self.store.history() if o["digest"] == r.digest), None)
        if kind not in ("twin", "pool", "simulation", "sensitivity", "sweep", "stress", "sheet", "analyse", *FROM_REQUEST, *DESCRIBED):
            raise Refusal("Only sheets, twins and computed results can be replayed.")
        stored = self.store.get(r.digest, kind)
        if kind == "sheet":
            return self._replay_sheet(r.digest)
        if kind == "twin":
            request = Calibrate(**{k: stored[k] for k in ("dataset", "athlete", "metric", "dose", "unknown", "family", "draws", "seed")})
            again = self._without_storing("_calibrate", request, tick)
        elif kind in ("analyse", *FROM_REQUEST, *DESCRIBED):
            again = self._without_storing(f"_{kind}", CAPABILITIES[kind][0](**stored["request"]), tick)
        else:
            capability, model = {"simulation": ("_simulate", Simulate), "sensitivity": ("_sensitivity", Sensitivity),
                                 "sweep": ("_sweep", Sweep), "stress": ("_stress", Stress)}[kind]
            again = self._without_storing(capability, model(twin=stored["twin"], **stored["request"]), tick)
        ignore = {"digest", "environment", "draws_file", "worker", "earlier_looks", "changed"}
        if kind in ("simulation", "sweep", "sensitivity", "stress", "squad", "rank", "forecast", "squad_sweep", "session_value") and "precision" not in stored:
            ignore.add("precision")
        if kind in ("fit_model", "project_model", "search_plans", "twin", "pool"):
            if "precision" not in stored:
                ignore.add("precision")  # ten-significant-digit history remains a relative comparison
            elif kind in ("fit_model", "twin", "pool"):
                ignore.discard("draws_file")  # the draw archive feeds subsequent projections
        if kind == "research":
            # The initial synthetic fixture had one participant and no sensitivity option.
            for key, original in (("person", "P00"), ("sensitivity", False), ("impulse_cap", None), ("triple_stress", False)):
                if key not in stored["request"] and again["request"].get(key) == original:
                    del again["request"][key]
        if kind == "analyse" and "providers" not in stored:
            ignore.add("providers")  # compare historical numbers without attributing new providers
        withdrawn = withdrawn_from(stored)
        notices = list(dict.fromkeys(restrictions(stored) + restrictions(again)))
        if withdrawn:   # an older record holds numbers the lab no longer computes; the rest must still match
            ignore |= {"withheld"}
            stored = _without_withdrawn_probabilities(stored)
        if "precision" not in stored and kind in ("register_experiment", "analyse_experiment"):
            ignore.add("precision")
        before = {k: v for k, v in stored.items() if k not in ignore}
        after = {k: v for k, v in again.items() if k not in ignore}
        worst, path = _difference(before, after)
        current = again.get("environment") or environment()
        exact = canonical(before) == canonical(after)
        strict = kind in ("analyse", "workflow") or stored.get("precision") == "canonical-json/1"
        return dict(replayed=r.digest, kind=kind, withdrawn=withdrawn, restrictions=notices,
                    comparison="exact-scientific-payload" if strict else "legacy-relative",
                    exact_payload=exact, same_environment=stored["environment"] == current,
                    matches=exact if strict else worst <= 1e-6,
                    largest_relative_difference=worst if np.isfinite(worst) else None, where=path,
                    same_code=_same_code(stored["environment"], current), recorded=stored["environment"], current=current)

    def _replay_sheet(self, digest: str) -> dict:
        """Make the sheet again from its original file or its parents and compare every cell."""
        body, reader = self.store.get(digest, "sheet"), copy.copy(self)
        reader.store = _ReadOnly(self.store)
        made, (stored, columns) = body["made"], self.sheet(digest)
        if made.get("force_request"):
            raw = self.store.get_blob(made["sha256"])
            frame, _ = data.read_bytes(raw, made["file"], made["part"], preserve_text=True)
            spec = sheets.ForceRecording.model_validate_json(made["force_request"])
            again, fields, summary = recordings.prepare(frame, spec, raw, made["part"])
            now = {k: v.model_dump() for k, v in fields.items()} if summary["review"] == made["force"]["review"] else {}
        elif made["how"] == "file":
            frame, _ = data.read_bytes(self.store.get_blob(made["sha256"]), made["file"], made["part"])
            again, now = sheets.admit(frame, {k: sheets.Column(**v) for k, v in columns.items()}, legacy_time=not made.get("preserve_time"))[0], columns
        elif made["how"] == "steps":
            request = sheets.ChangeSheet(sheet=body["parents"][0], steps=made["steps"])
            again, now, _ = sheets.apply(*self.sheet(request.sheet), request.steps, self.sheet)
        else:
            utc = made.get("time_zone") == "UTC"
            found, _, sources = self._ask_sheets(made["sheets"], made["sql"], sheets.MAX_ANSWER, utc=utc)
            again, now = sheets.typed(found, sources, utc=utc)
        same = now == columns and stored.equals(again.select(stored.columns)) if set(stored.columns) <= set(again.columns) else False
        current = environment()
        return dict(replayed=digest, kind="sheet", withdrawn=[], matches=bool(same), largest_relative_difference=0.0 if same else float("inf"), where="" if same else "cells", same_code=_same_code(body["environment"], current), recorded=body["environment"], current=current)

    def preview(self, capability: str, request: Request, tick=lambda fraction: None) -> dict:
        """The same computation and refusals as ``call``, without writing a result or an event."""
        if capability in ("export", "export_sheet"):
            raise Refusal("Exports write files. Use call to export and record the action.")
        return self._without_storing(f"_{capability}", request, tick)

    def _without_storing(self, method, request, tick):
        reader = copy.copy(self)  # a copy, so a calculation on another thread keeps its own store
        reader.store = _ReadOnly(self.store)
        return getattr(reader, method)(request, tick)

    def _lineage(self, roots, kinds, *, exporting=False):
        """Recheck source permissions even for frozen, pre-policy computations."""
        chain, queue = {}, list(roots)
        while queue:
            digest = queue.pop()
            if digest in chain:
                continue
            if digest not in kinds:
                raise Refusal(f"No object {digest[:12]} in this workspace.")
            chain[digest] = self.store.get(digest)
            if archived_forecast(chain[digest]):
                raise Refusal(ARCHIVED_FORECAST)
            if chain[digest].get("origin") == "UNSTATED":
                raise Refusal("Unstated origin is quarantined. Re-admit with permission.")
            if kinds[digest] in ("sheet", "dataset"):
                self._check_source(chain[digest], exporting=exporting)
            try:
                queue.extend(references(kinds[digest], chain[digest], kinds))
            except IntegrityError as error:
                raise Refusal(str(error)) from error
        return chain

    def _export(self, r: Export, tick) -> dict:
        path = Path(r.path)
        if path.suffix != ".zip" or not path.parent.is_dir():
            raise Refusal("Export to a .zip file in an existing folder.")
        if path.exists():
            raise Refusal(f"{path.name} already exists; choose another name.")
        kinds = {o["digest"]: o["kind"] for o in self.store.history()}
        chain = self._lineage([r.digest], kinds, exporting=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            temporary = Path(folder) / "evidence.zip"
            with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as bundle:
                hashes = {}

                def add(name, value):
                    raw = value.encode() if isinstance(value, str) else value
                    hashes[name] = hashlib.sha256(raw).hexdigest()
                    bundle.writestr(name, raw)

                blobs = set()
                for digest, body in chain.items():
                    name = f"{kinds[digest]}-{digest}.json"
                    if withdrawn := withdrawn_from(body):
                        add(f"views/{name}", canonical(dict(source_digest=digest, withdrawn=withdrawn,
                                                          record=_without_withdrawn_probabilities(body))))
                    else:
                        add(f"objects/{name}", canonical(body))
                    blobs.update(_files(body))
                synthetic = all(body.get("origin") == "SYNTHETIC" for body in chain.values())
                for blob in sorted(blobs):
                    data = self.store.get_blob(blob)
                    if synthetic:
                        add(f"blobs/{blob}", data)
                add("summary.md", summary_text(presentation(chain[r.digest]), kinds[r.digest], r.digest))
                add("README.txt", "Objects are identified by SHA-256 of kind, newline and canonical JSON. "
                    "Views omit withdrawn probabilities and retain only the historical source identity. "
                    "Only wholly synthetic chains include source bytes. Other inputs require separate authorized access. "
                    "Records may contain athlete codes and measurements. Keep private.\n")
                bundle.writestr("manifest.json", canonical(dict(format=2, root=r.digest, sha256=hashes,
                                                               external_blobs=[] if synthetic else sorted(blobs))))
            path.hardlink_to(temporary)
        return dict(path=str(path), objects=len(chain))


class _ReadOnly:
    """Lets a replay run the normal code path without writing anything."""
    def __init__(self, store):
        self._store = store

    def __getattr__(self, name):
        return getattr(self._store, name)

    def put(self, *args, **kwargs):
        return None

    def put_blob(self, value):
        return hashlib.sha256(value).hexdigest()


def _source_rights(origin: str, supplied: str) -> str:
    if origin not in ("SYNTHETIC", "EMPIRICAL"):
        raise Refusal("Declare the source as measured or synthetic before admission. Unstated origin is quarantined.")
    rights = supplied.strip()
    if origin == "EMPIRICAL" and (not rights or rights.casefold() in {"not stated", "unknown", "none", "null", "n/a", "unspecified"}):
        raise Refusal("Describe the permission, agreement, or licence for using this measured data.")
    return rights or "Not stated"


def archived_forecast(body: dict) -> bool:
    """Version one evaluated support using exposures unavailable at the forecast origin."""
    return any(node.get("method") == "learned_twin" and node.get("model_version") == "learned-state-space/1"
               for node in [body, *body.get("nodes", [])] if isinstance(node, dict))


ARCHIVED_FORECAST = ("Archived forecast. The historical check used later exposure information. "
                     "Its support labels cannot establish prospective performance. "
                     "Recompute with the current method before citing or exporting.")


SEQUENTIAL_LIMIT = ("In the 800-person recovery study only 2023 of 2048 samples returned estimates, "
                    "below the required 99%. Under informative loss, nominal intervals missed the "
                    "stress truth in every trial. Sensitivity bounds are assumptions, not identification.")


def presentation(body: dict) -> dict:
    """Only the stored source and replay may see the original withdrawn fields."""
    reasons = withdrawn_from(body)
    view = sport.historical_context(body)
    if any(isinstance(node, dict) and node.get("model_version") == "sequential-gformula/2"
           for node in [body, *body.get("nodes", [])]):
        notes = view.get("cautions", [])
        if SEQUENTIAL_LIMIT not in notes:
            view = view | dict(cautions=[*notes, SEQUENTIAL_LIMIT])
    return _without_withdrawn_probabilities(view) | {"withdrawn": reasons} if reasons else view


def withdrawn_from(body: dict) -> list[str]:
    """Why numbers inside a saved record must no longer be used. The record itself is never changed."""
    if body.get("withdrawn") == [squad.BELOW_WITHDRAWN]:
        return [squad.BELOW_WITHDRAWN]
    has_withdrawn = any(
        "below_count" in outcome or any("chance_below" in row for row in outcome.get("athletes", []))
        for outcome in body.get("outcomes", []) if isinstance(outcome, dict)
    )
    return [squad.BELOW_WITHDRAWN] if has_withdrawn else []


def _without_withdrawn_probabilities(body: dict) -> dict:
    outcomes = []
    for source in body["outcomes"]:
        outcome = {key: value for key, value in source.items() if key != "below_count"}
        if "athletes" in outcome:
            outcome["athletes"] = [
                {key: value for key, value in row.items() if key != "chance_below"}
                for row in outcome["athletes"]
            ]
        outcomes.append(outcome)
    return {**body, "outcomes": outcomes}


def _lead(twin: dict, days: int) -> int:
    """Days from the last test to the end of a plan. Forecasts are checked by this lead, not by the length of a plan."""
    return len(twin["series"]["dose"]) - twin["series"]["day"][-1] + days


def _more_is_better(metric: str) -> None:
    if metric not in data.METRICS:
        raise Refusal(f"The lab does not know whether a higher {metric} is better, so it cannot say who is best or what is lost.")


def _none(left_out: list[dict]) -> type[Refusal]:
    return Limit if any(x["acceptable"] for x in left_out) else Refusal


def _nobody():
    raise Refusal("No athlete matches this choice.")


def design_ranges() -> dict:
    """Default sensitivity ranges: modest changes that most athletes have already experienced."""
    return dict(volume=(0.92, 1.08), adherence=(0.9, 1.0), taper_days=(0, 10), taper_cut=(0, 0.3))


def _npz(draws) -> bytes:
    buffer = io.BytesIO()
    np.savez(buffer, **{k: v for k, v in draws.__dict__.items() if k != "now"})
    return buffer.getvalue()


def _plan(s: Scenario) -> simulate.Plan:
    return simulate.Plan(s.name, tuple(s.dose), s.adherence, s.dose_cv, s.begins)


def _difference(a, b, path="") -> tuple[float, str]:
    """Largest relative difference between two results; structural or text differences count as infinite."""
    if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
        pairs = [_difference(a[k], b[k], f"{path}/{k}") for k in a]
    elif isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) and len(a) == len(b):
        pairs = [_difference(x, y, f"{path}/{i}") for i, (x, y) in enumerate(zip(a, b))]
    elif type(a) in (int, float) and type(b) in (int, float):
        return (0.0, "") if a == b else (abs(a - b) / max(abs(a), abs(b), 1e-9), path)
    else:
        return (0.0, "") if a == b else (float("inf"), path)
    return max(pairs, default=(0.0, ""), key=lambda p: p[0])


def restrictions(body: dict) -> list[str]:
    """Interpretive limits travel with the comparison, outside the immutable payload."""
    notes = [ARCHIVED_FORECAST] if archived_forecast(body) else []
    notes.extend(withdrawn_from(body))
    notes.extend(presentation(body).get("cautions", []))
    for key, field in (("withheld", "reason"), ("limits", "message")):
        notes.extend(item.get(field) for item in body.get(key, []) if isinstance(item, dict))
    return list(dict.fromkeys(note for note in notes if isinstance(note, str) and note))


def summary_text(body: dict, kind: str, digest: str) -> str:
    lines = [f"# {kind.replace('_', ' ').capitalize()} {digest[:12]}", "", f"Data origin: **{body['origin']}**", f"Status: **{body.get('status', 'n/a')}**"]
    lines += [f"- {limit['message']}" for limit in body.get("limits", [])]
    lines += [f"- **Do not use `below_count` and `chance_below` in this record.** {reason}" for reason in withdrawn_from(body)]
    lines += [f"- {item['reason']}" for item in body.get("withheld", []) if isinstance(item, dict) and item.get("reason")]
    if kind == "research":
        study = body["result"]
        p = study["state"]["forecast"]["force"]
        fit = study["trial"]["fit"]
        lines += ["", f"Next-day force forecast in N, mean {p['mean']:.2f}, 95% interval [{p['low']:.2f}, {p['high']:.2f}].",
                  f"Separate synthetic crossover B minus A posterior mean {fit['posterior_mean']:.2f} N "
                  f"(SD {fit['posterior_sd']:.2f} N).", "", "Pulses | Mean impulse (N s) | Lower decile mean (N s)", "---|---|---"]
        lines += [f"{d['repetitions']} | {d['mean_ns']:.2f} | {d['lower_tail_ns']:.2f}" for d in study["scenarios"]["designs"]]
        return "\n".join(lines)
    if kind in ("workflow", "analyse", "fit_model", "project_model", "search_plans", "register_experiment", "analyse_experiment", "write_brief"):
        if kind == "workflow":
            lines += [f"Sheet revision {d}" for d in body["parents"]]
            lines += ["", "Handoff", body["handoff"]]
        if kind == "write_brief":
            lines[0] = f"# {body['title']}"
            lines += ["", f"**Question.** {body['question']}", "", "**Conclusion, written by a person.**"]
        lines += ["", body["reading"], ""] + [f"**{t}** {body[k]}\n" for t, k in (("Other explanations.", "alternatives"), ("Next step.", "next_step")) if body.get(k)] + ([f"- Analysed {body['earlier_looks']} times before on other revisions of the data. Looking several times makes false alarms more likely."] if body.get("earlier_looks") else []) + [f"- The sheet {n} had changed after these results were computed." for n in body.get("changed", [])] + [f"- {c}" for c in body["cautions"]]
        for t in body["tables"]:
            lines += ["", f"## {t['title']}", "", "| " + " | ".join(t["head"]) + " |", "|" + " --- |" * len(t["head"])]
            lines += ["| " + " | ".join("" if v is None else f"{v:.4g}" if isinstance(v, float) else str(v).replace("|", "\\|") for v in row) + " |" for row in t["rows"][:200]]
        return "\n".join([*lines, "", f"{body['left_out']} rows left out for missing values. {f"Model `{body['model']}`" if kind in ("project_model", "search_plans") else f"Sheet `{body.get('sheet', 'none')}`"}.", "", f"Environment: `{json.dumps(body['environment'])}`", ""])
    if kind == "simulation":
        s = body["summary"]
        lines += ["", f"Expected {body['metric']} on day {s['day']} after {body['now']}, {body['unit']}. Contrasts are against {s['reference']}.", "",
                  "| Scenario | Expected (95%) | Contrast (95%) | P(contrast > 0) |", "| --- | --- | --- | --- |"]
        lines += [f"| {r['scenario']} | {r['mean']:.2f} ({r['expected_low95']:.2f} to {r['expected_high95']:.2f}) | "
                  + ("reference | |" if r["probability_above_reference"] is None else
                     f"{r['delta_mean']:+.2f} ({r['delta_low95']:+.2f} to {r['delta_high95']:+.2f}) | {r['probability_above_reference']:.2f} |") for r in s["rows"]]
    if kind == "twin":
        g = body["gate"]
        lines += ["", f"{body['athlete']}, {body['metric']}. Held-out log-score gain {g['gain']:.1f} (SE {g['gain_se']:.1f}) over the "
                  f"{g['baseline']} model on {g['forecasts']} forecasts.", "", "Assumptions:"] + [f"- {a}" for a in body["assumptions"]]
    lines += ["", "These are model-implied results from observational training records. They are not causal effects, "
              "a training prescription, or an assessment of readiness or injury risk.", "", f"Environment: `{json.dumps(body['environment'])}`", ""]
    return "\n".join(lines)
