"""The one governed interface to the lab. The desktop, the command line and the assistant all call it.

Each capability has a typed request, runs deterministic code, stores its result by content digest
and appends an event naming who asked. Refusals are results too: they are logged with their reasons.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import platform
import zipfile
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import data, response, simulate
from .response import LOAD_FREE, Priors, Refusal
from .store import Workspace, canonical, rounded

RANGE_MARGIN = 0.15   # tolerated departure from the athlete's observed 7- and 28-day dose range
MAX_HORIZON = 84
SOURCES = ("data.py", "response.py", "simulate.py", "lab.py")


class Cancelled(Exception):
    pass


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class ImportData(Request):
    """Import a training file and a testing file as one immutable dataset revision."""
    name: Annotated[str, Field(min_length=1, max_length=80)]
    exposures: str
    tests: str
    origin: Literal["SYNTHETIC", "EMPIRICAL", "UNSTATED"] = "UNSTATED"
    rights: Annotated[str, Field(max_length=500)] = ""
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


class Simulate(Request):
    """Simulate alternative training plans from a twin and compare them on one day."""
    twin: str
    scenarios: Annotated[list[Scenario], Field(min_length=1, max_length=8)]
    reference: str
    day: Annotated[int, Field(ge=1, le=MAX_HORIZON)] | None = None
    difference: Annotated[float, Field(gt=0)] | None = None
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1
    accept_exploratory: bool = False


class Sensitivity(Request):
    """Apportion outcome variance between design choices and model uncertainty (Sobol indices)."""
    twin: str
    weeks: Annotated[int, Field(ge=1, le=12)]
    weekdays: Annotated[list[Annotated[int, Field(ge=0, le=6)]], Field(min_length=1, max_length=7)] = [0, 2, 4]
    ranges: dict[Literal["weekly", "adherence", "taper_days", "taper_cut"], tuple[float, float]]
    seed: int = 1
    accept_exploratory: bool = False


class Sweep(Request):
    """Map a final taper's length and depth against holding the habitual dose."""
    twin: str
    weeks: Annotated[int, Field(ge=1, le=12)]
    weekdays: Annotated[list[Annotated[int, Field(ge=0, le=6)]], Field(min_length=1, max_length=7)] = [0, 2, 4]
    weekly: Annotated[float, Field(gt=0)] | None = None
    taper_days: list[Annotated[int, Field(ge=0, le=42)]] = [0, 4, 7, 10, 14, 18, 21]
    taper_cuts: list[Annotated[float, Field(ge=0, le=1)]] = [0.2, 0.3, 0.4, 0.5, 0.6, 0.7]
    seed: int = 1
    accept_exploratory: bool = False


class Stress(Request):
    """Find the exact worst case for one plan under missed sessions and dose deviations."""
    twin: str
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


CAPABILITIES = {  # name -> (request type, writes to the workspace or disk)
    "import_data": (ImportData, True), "check_data": (CheckData, False), "calibrate": (Calibrate, True),
    "simulate": (Simulate, True), "sensitivity": (Sensitivity, True), "sweep": (Sweep, True),
    "stress": (Stress, True), "replay": (Replay, False), "export": (Export, True),
}


def tool_schemas() -> list[dict]:
    """JSON Schema for every capability, ready for any future assistant provider or tool protocol."""
    return [dict(name=n, description=t.__doc__.strip(), input_schema=t.model_json_schema(), writes=w)
            for n, (t, w) in CAPABILITIES.items()]


def environment() -> dict:
    here = Path(__file__).parent
    code = hashlib.sha256(b"".join((here / n).read_bytes().replace(b"\r\n", b"\n") for n in SOURCES)).hexdigest()
    import scipy
    return dict(code=code, response=response.VERSION, simulate=simulate.VERSION, python=platform.python_version(),
                numpy=np.__version__, scipy=scipy.__version__)


class Lab:
    def __init__(self, folder: str | Path):
        self.store = Workspace(folder)

    def call(self, capability: str, request: dict | Request, actor: str = "researcher", tick=lambda fraction: None) -> dict:
        """Validate, run and log one capability. Raises Refusal with a readable reason."""
        if capability not in CAPABILITIES:
            raise Refusal(f"There is no capability called {capability!r}.")
        kind = CAPABILITIES[capability][0]
        try:
            request = request if isinstance(request, kind) else kind.model_validate(request)
        except ValidationError as error:
            first = error.errors()[0]
            raise Refusal(f"{'.'.join(map(str, first['loc'])) or capability}: {first['msg']}") from error
        asked = request.model_dump(mode="json")
        try:
            result = getattr(self, f"_{capability}")(request, tick)
        except (Refusal, KeyError) as error:
            reason = str(error.args[0]) if error.args else str(error)
            self.store.log(actor, capability, "refused", dict(request=asked, reason=reason))
            raise error if isinstance(error, Refusal) else Refusal(reason) from error
        except Cancelled:
            self.store.log(actor, capability, "cancelled", dict(request=asked))
            raise
        self.store.log(actor, capability, "done", dict(request=asked, result=result.get("digest")))
        return result

    # data -------------------------------------------------------------------------------------

    def _import_data(self, r: ImportData, tick) -> dict:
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
        body = dict(name=r.name, origin=r.origin, rights=r.rights or "Not stated", tables=tables, sources=sources, set_aside=aside)
        digest = self.store.put("dataset", body, f"dataset/{r.name}")
        return dict(digest=digest, **body)

    def tables(self, dataset: str) -> tuple[pl.DataFrame, pl.DataFrame]:
        body = self.store.get(dataset, "dataset")
        read = [pl.read_parquet(io.BytesIO(self.store.get_blob(body["tables"][role]))) for role in ("tests", "exposures")]
        return read[0], read[1]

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
            start=found.start.isoformat(), now=found.now.isoformat(), habitual=found.habitual, dose_range=found.support(),
            priors=asdict(priors), parameters=parameters, gate=gate, leads=leads, horizon=response.validated_horizon(leads),
            status="SUPPORTED" if gate["supported"] else "NOT SUPPORTED",
            within_session_sd=found.within_session_sd, assumptions=found.assumptions,
            series=dict(day=found.series.day.tolist(), value=found.series.y.tolist(), trials=found.trials, dose=found.dose.tolist(),
                        fitted=fitted.mean.tolist()),
            forecasts={f: [x for x in validation[f]["forecasts"] if x["step"] == 1] for f in (r.family, gate["baseline"])},
            environment=environment())
        digest = self.store.put("twin", body, f"twin/{r.athlete}/{r.metric}/{r.dose}")
        return dict(digest=digest, **rounded(body))

    def draws(self, twin: dict) -> simulate.Draws:
        with np.load(io.BytesIO(self.store.get_blob(twin["draws_file"]))) as stored:
            return simulate.Draws(len(twin["series"]["dose"]), **{k: stored[k] for k in stored.files})

    def limits(self, twin: dict, scenarios: list[Scenario]) -> list[dict]:
        """Everything that makes these scenarios exploratory for this twin."""
        found = []
        if twin["status"] != "SUPPORTED":
            g = twin["gate"]
            found.append(dict(code="NO_TRAINING_SIGNAL", scenario=None, message=(
                f"Held-out tests do not show that dose predicts {twin['metric']} for {twin['athlete']} "
                f"(log-score gain {g['gain']:.1f} over the {g['baseline']} model; more than 4 is needed).")))
        horizon = max(len(s.dose) for s in scenarios)
        if horizon > twin["horizon"]:
            found.append(dict(code="BEYOND_VALIDATED_HORIZON", scenario=None, message=(
                f"The plan runs {horizon} days; forecasts for this twin are validated to {twin['horizon']} days.")))
        past = np.asarray(twin["series"]["dose"])
        for s in scenarios:
            path = np.r_[past, s.dose]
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
            raise Refusal(" ".join(f["message"] for f in found) + " Run it as exploratory to see model output anyway.")
        return ("EXPLORATORY" if found else "WITHIN VALIDATED LIMITS"), found

    # simulation -------------------------------------------------------------------------------

    def _simulate(self, r: Simulate, tick) -> dict:
        twin = self.store.get(r.twin, "twin")
        status, limits = self._status(twin, r.scenarios, r.accept_exploratory)
        plans = [_plan(s) for s in r.scenarios]
        horizon = len(plans[0].dose)
        day = r.day or horizon
        paths = simulate.run(self.draws(twin), plans, twin["habitual"], r.seed)
        tick(0.6)
        summary = simulate.summarise(paths, day, r.reference, r.difference)
        series = response.Series(np.asarray(twin["series"]["dose"]) / twin["habitual"] - 1, np.asarray(twin["series"]["day"]), np.asarray(twin["series"]["value"]))
        baseline = response.fit(series, twin["gate"]["baseline"], Priors(**{**twin["priors"], "lambdas": tuple(twin["priors"]["lambdas"])}))
        ahead = baseline.predict(np.arange(len(series.dose), len(series.dose) + horizon + 1))
        body = dict(twin=r.twin, request=r.model_dump(mode="json", exclude={"twin"}), status=status, limits=limits, origin=twin["origin"],
                    metric=twin["metric"], unit=twin["unit"], now=twin["now"], summary=summary,
                    bands={p.name: simulate.bands(paths[p.name]).tolist() for p in plans},
                    baseline=dict(model=twin["gate"]["baseline"], low80=ahead.quantile(0.1).tolist(), median=ahead.quantile(0.5).tolist(),
                                  high80=ahead.quantile(0.9).tolist()),
                    environment=environment())
        digest = self.store.put("simulation", body, f"simulation/{twin['athlete']}/{twin['metric']}")
        return dict(digest=digest, **rounded(body))

    def _design(self, twin, weeks, weekdays, weekly=None, name="Hold", **kwargs) -> simulate.Plan:
        start = date.fromisoformat(twin["now"]).weekday()
        return simulate.block(name, weekly if weekly is not None else twin["habitual"] * 7, weeks, tuple(weekdays), start, **kwargs)

    def _corner_status(self, twin, plans, accept):
        return self._status(twin, [Scenario(name=p.name, dose=list(p.dose)) for p in plans], accept)

    def _sensitivity(self, r: Sensitivity, tick) -> dict:
        twin = self.store.get(r.twin, "twin")
        value = lambda key, end, default: r.ranges[key][end] if key in r.ranges else default  # noqa: E731
        light = dict(weekly=value("weekly", 0, twin["habitual"] * 7) * value("adherence", 0, 1.0),
                     taper_days=round(value("taper_days", 1, 0)), taper_cut=min(1.0, max(0.0, value("taper_cut", 1, 0))))
        corners = [self._design(twin, r.weeks, r.weekdays, name="Lightest corner", **light),
                   self._design(twin, r.weeks, r.weekdays, name="Heaviest corner", weekly=value("weekly", 1, twin["habitual"] * 7))]
        status, limits = self._corner_status(twin, corners, r.accept_exploratory)
        result = simulate.sensitivity(self.draws(twin), twin["habitual"], r.weeks, tuple(r.weekdays),
                                      date.fromisoformat(twin["now"]).weekday(), dict(r.ranges), r.seed)
        body = dict(twin=r.twin, request=r.model_dump(mode="json", exclude={"twin"}), status=status, limits=limits, origin=twin["origin"],
                    unit=twin["unit"], result=result, environment=environment())
        return dict(digest=self.store.put("sensitivity", body, f"sensitivity/{twin['athlete']}/{twin['metric']}"), **rounded(body))

    def _sweep(self, r: Sweep, tick) -> dict:
        twin = self.store.get(r.twin, "twin")
        make = lambda d, c: self._design(twin, r.weeks, r.weekdays, r.weekly, taper_days=int(d), taper_cut=float(c))  # noqa: E731
        hold = make(0, 0)
        cells = [self.limits(twin, [Scenario(name="cell", dose=list(make(d, c).dose))]) for c in r.taper_cuts for d in r.taper_days]
        outside = [any(f["code"] == "OUTSIDE_DOSE_RANGE" for f in cell) for cell in cells]
        status, limits = self._corner_status(twin, [hold], r.accept_exploratory)
        result = simulate.sweep(self.draws(twin).take(slice(0, 2000)), make, r.taper_days, r.taper_cuts, twin["habitual"], r.seed, hold)
        result["outside"] = np.reshape(outside, (len(r.taper_cuts), len(r.taper_days))).tolist()
        if not r.accept_exploratory:  # cells the athlete's record cannot support stay empty, not coloured
            for key in ("delta", "probability"):
                result[key] = [[None if o else v for v, o in zip(row, mask)] for row, mask in zip(result[key], result["outside"])]
        body = dict(twin=r.twin, request=r.model_dump(mode="json", exclude={"twin"}), status=status, limits=limits, origin=twin["origin"],
                    unit=twin["unit"], result=result, environment=environment())
        return dict(digest=self.store.put("sweep", body, f"sweep/{twin['athlete']}/{twin['metric']}"), **rounded(body))

    def _stress(self, r: Stress, tick) -> dict:
        twin = self.store.get(r.twin, "twin")
        status, limits = self._status(twin, [r.scenario], r.accept_exploratory)
        result = simulate.worst_case(self.draws(twin), _plan(r.scenario), twin["habitual"], r.day or len(r.scenario.dose), r.missed, r.deviation)
        body = dict(twin=r.twin, request=r.model_dump(mode="json", exclude={"twin"}), status=status, limits=limits, origin=twin["origin"],
                    unit=twin["unit"], result=result, environment=environment())
        return dict(digest=self.store.put("stress", body, f"stress/{twin['athlete']}/{twin['metric']}"), **rounded(body))

    # evidence ---------------------------------------------------------------------------------

    def _replay(self, r: Replay, tick) -> dict:
        kind = next((o["kind"] for o in self.store.history() if o["digest"] == r.digest), None)
        if kind not in ("twin", "simulation", "sensitivity", "sweep", "stress"):
            raise Refusal("Only twins and computed results can be replayed.")
        stored = self.store.get(r.digest, kind)
        if kind == "twin":
            request = Calibrate(**{k: stored[k] for k in ("dataset", "athlete", "metric", "dose", "unknown", "family", "draws", "seed")})
            again = self._without_storing("_calibrate", request, tick)
        else:
            capability, model = {"simulation": ("_simulate", Simulate), "sensitivity": ("_sensitivity", Sensitivity),
                                 "sweep": ("_sweep", Sweep), "stress": ("_stress", Stress)}[kind]
            again = self._without_storing(capability, model(twin=stored["twin"], **stored["request"]), tick)
        ignore = {"digest", "environment", "draws_file"}
        worst, path = _difference({k: v for k, v in stored.items() if k not in ignore}, {k: v for k, v in again.items() if k not in ignore})
        return dict(replayed=r.digest, kind=kind, matches=worst <= 1e-6, largest_relative_difference=worst, where=path,
                    same_code=stored["environment"]["code"] == environment()["code"], recorded=stored["environment"], current=environment())

    def preview(self, capability: str, request: Request, tick=lambda fraction: None) -> dict:
        """The same computation and refusals as ``call``, without writing a result or an event."""
        return self._without_storing(f"_{capability}", request, tick)

    def _without_storing(self, method, request, tick):
        reader = copy.copy(self)  # a copy, so a calculation on another thread keeps its own store
        reader.store = _ReadOnly(self.store)
        return getattr(reader, method)(request, tick)

    def _export(self, r: Export, tick) -> dict:
        path = Path(r.path)
        if path.suffix != ".zip" or not path.parent.is_dir():
            raise Refusal("Export to a .zip file in an existing folder.")
        if path.exists():
            raise Refusal(f"{path.name} already exists; choose another name.")
        chain, queue = {}, [r.digest]
        kinds = {o["digest"]: o["kind"] for o in self.store.history()}
        while queue:
            digest = queue.pop()
            if digest in chain:
                continue
            if digest not in kinds:
                raise Refusal(f"No object {digest[:12]} in this workspace.")
            chain[digest] = self.store.get(digest)
            queue += [chain[digest][k] for k in ("twin", "dataset") if k in chain[digest]]
        temporary = path.with_suffix(".partial")
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as bundle:
            for digest, body in chain.items():
                bundle.writestr(f"objects/{kinds[digest]}-{digest}.json", canonical(body))
            bundle.writestr("summary.md", summary_text(chain[r.digest], kinds[r.digest], r.digest))
            bundle.writestr("README.txt", "Each object is named by the SHA-256 of its kind, a newline, and its JSON. "
                            "Twins contain the daily doses and test means they were fitted to, with athlete codes. "
                            "The original files are referenced by digest and are not included.\n")
        temporary.replace(path)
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


def design_ranges(twin: dict) -> dict:
    """Default sensitivity ranges: modest changes that most athletes have already experienced."""
    weekly = twin["habitual"] * 7
    return dict(weekly=(0.92 * weekly, 1.08 * weekly), adherence=(0.9, 1.0), taper_days=(0, 10), taper_cut=(0, 0.3))


def _npz(draws) -> bytes:
    buffer = io.BytesIO()
    np.savez(buffer, **{k: v for k, v in draws.__dict__.items() if k != "now"})
    return buffer.getvalue()


def _plan(s: Scenario) -> simulate.Plan:
    return simulate.Plan(s.name, tuple(s.dose), s.adherence, s.dose_cv)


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


def summary_text(body: dict, kind: str, digest: str) -> str:
    lines = [f"# {kind.capitalize()} {digest[:12]}", "", f"Data origin: **{body['origin']}**", f"Status: **{body.get('status', 'n/a')}**"]
    lines += [f"- {limit['message']}" for limit in body.get("limits", [])]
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
