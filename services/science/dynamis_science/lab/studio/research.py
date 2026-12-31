"""What the data and statistics page may ask for: the same typed capabilities as everybody else, plus files from the person's own hand."""
from __future__ import annotations

import base64
from hashlib import sha256
import tempfile
from pathlib import Path

import numpy as np
import polars as pl
from pydantic import TypeAdapter

from .. import analyse, brief, engines, experiment, extensions, models, search, sheets
from ..lab import ARCHIVED_FORECAST, archived_forecast, presentation, restrictions
from .conduct import inspect_conduct
from .diagnostics import diagnostics
from .estimates import estimates
from .panels import panels
from .projections import projections
from ..store import canonical
from ..response import Refusal
from ..sheets import rows

READS = ("workflow", "view_sheet", "query_sheets", "analyse", "project_model", "search_plans", "compare_models", "check_model", "plan_question")            # shown, nothing stored
WRITES = ("workflow", "change_sheet", "restore_sheet", "save_query", "analyse", "fit_model", "project_model", "search_plans", "register_experiment", "analyse_experiment", "write_brief")
KINDS = ("workflow", "analyse", "fit_model", "project_model", "search_plans", "register_experiment", "analyse_experiment", "write_brief")            # results that can be opened again
MOST_POINTS = 1500


def requirements() -> dict:
    """Necessary role and worker checks only. The registered provider decides eligibility."""
    timed = {"timetable", "respond", "random_slopes", "trace", "visits", "learned_twin", "registered_curves", "sensor_fusion", "growth",
             "trend", "paired_curve", "functional", "trace_projection", "exposure_twin",
             "checked_exposure", "cohort_forecast", "new_participant", "alignment", "drift_alignment"}
    subjects = timed | {"bayesian_persons", "capacity", "place", "mixed", "reliability", "load_velocity", "heart_variability", "paired_agreement", "standardize", "aipw", "sequential"}
    workers = {"growth": "r", "mixed": "r", "trend": "julia", "respond": "julia"}
    roles = {"subject": subjects, "time": timed | {"device_drift"}, "protocol": {"trace", "visits"}, "trial": {"trace"}}
    return {name: dict(roles=[k for k, methods in roles.items() if name in methods], worker=workers.get(name))
            for name in analyse.RUN}


def distribution(lab, body, tick):
    """Read only the requested revision. Never estimate full-sheet counts from a page."""
    digest, name = body["sheet"], body["column"]
    frame, columns = lab.sheet(digest)
    if not isinstance(name,str) or name not in columns:
        raise Refusal("Choose a column on this sheet revision.")
    tick(.25)
    spec, values = columns[name], frame[name].drop_nulls()
    result = dict(sheet=digest, column=name, rows=len(frame), present=len(values),
                  missing=len(frame)-len(values), distinct=values.n_unique(), bins=[])
    if (spec["role"] in {"subject","trial","session","identifier"} or name in {"session_id","trial_id"}
            or spec["type"] not in {"number","integer"} or not len(values)):
        return result
    v = values.to_numpy().astype(float)
    if not np.isfinite(v).all() or (spec["type"] == "integer" and np.max(np.abs(v)) > 2**53-1):
        raise Refusal("A numeric histogram cannot safely represent this column.")
    if v.min() == v.max():
        result["bins"] = [[float(v[0]),float(v[0]),len(v)]]
        return result
    tick(.65)
    edges = np.linspace(v.min(),v.max(),13)
    if not np.isfinite(edges).all() or not (np.diff(edges)>0).all():
        raise Refusal("The range cannot be divided into 12 distinct bins at this precision.")
    counts = np.histogram(v,bins=edges)[0]
    result["bins"] = [[float(a),float(b),int(n)] for a,b,n in zip(edges,edges[1:],counts)]
    return result


def start(lab) -> dict:
    """Sheets, results and the forms. Forms come from the request types, so the page cannot offer what the engine does not accept."""
    out = {}
    for entry in lab.store.history("sheet/"):
        out.setdefault(entry["name"][len("sheet/"):], []).append(dict(digest=entry["digest"], at=entry["created_at"]))
    results = [dict(digest=e["digest"], at=e["created_at"], name=e["name"][len("analyse/"):]) for e in lab.store.history("analyse/")[:50]]
    kept = {}
    for entry in lab.store.history("model/"):
        kept.setdefault(entry["name"][len("model/"):], []).append(dict(digest=entry["digest"], at=entry["created_at"]))
    plans = sorted((dict(digest=e["digest"], at=e["created_at"], kind=kind, name=e["name"][len(prefix):]) for prefix, kind in (("projection/", "project_model"), ("search/", "search_plans")) for e in lab.store.history(prefix)[:50]), key=lambda p: p["at"], reverse=True)
    return dict(requirements=requirements(), twins=lab.store.history("twin/"), pools=lab.store.history("pool/"), sheets=out, results=results, models=kept, plans=plans, experiments=[dict(digest=e["digest"], at=e["created_at"], name=e["name"][len("experiment/"):]) for e in lab.store.history("experiment/")], outcomes=[dict(digest=e["digest"], at=e["created_at"], name=e["name"][len("outcome/"):]) for e in lab.store.history("outcome/")[:50]],
                briefs=[dict(digest=e["digest"], at=e["created_at"], name=e["name"][len("brief/"):]) for e in lab.store.history("brief/")], write=brief.WriteBrief.model_json_schema(),
                register=experiment.RegisterExperiment.model_json_schema(), judge=experiment.AnalyseExperiment.model_json_schema(), fit=models.FitModel.model_json_schema(), project=models.ProjectModel.model_json_schema(), search=search.SearchPlans.model_json_schema(), steps=TypeAdapter(sheets.Step).json_schema(), methods=analyse.Analyse.model_json_schema(), titles=extensions.TITLES, units=sorted(sheets.QUANTITY), engines=engines.status())


def design(lab, body: dict, tick=lambda _: None) -> dict:
    """Preview the registered planning calculation without disclosing a draw."""
    preview = lab.look("register_experiment", body["request"], tick)
    return dict(request=preview["request"], reading=preview["reading"], analysis=preview["analysis"],
                cautions=preview["cautions"], power=preview["power"], half_width=preview["half_width"],
                curve=preview["tables"][1])


def cohort(lab, body: dict) -> dict:
    frame, columns = lab.sheet(body["sheet"])
    names = [name for name, meta in columns.items() if meta.get("role") == "subject"]
    if len(names) != 1:
        raise Refusal("Assign one subject column before selecting participants.")
    identities = frame[names[0]]
    if identities.null_count():
        raise Refusal("Resolve missing participant identities first.")
    people = identities.unique(maintain_order=True)
    if not 1 <= len(people) <= 500:
        raise Refusal("Select a cohort of 1 to 500 people using a sheet filter.")
    persons = [str(x) for x in people]
    if any(not x or x.strip() != x or "," in x or "\n" in x or "\r" in x for x in persons):
        raise Refusal("Use stable, single-line identifiers without commas or outer whitespace.")
    return dict(sheet=body["sheet"], persons=persons)


def forecast_context(body):
    """Restrict interpretation in the view without changing any stored payload."""
    if body.get("method")!="learned_twin" or body.get("withdrawn"):
        return body
    if body.get("model_version")=="learned-state-space/1":
        return body | dict(reading="Archived forecast. The historical check used later exposure information.",
                           cautions=["The original support labels cannot establish prospective performance.",
                                     *body.get("cautions",[])])
    if body.get("model_version")=="learned-state-space/2":
        first = body["tables"][0]["rows"]
        supported = [row[0] for row in first if row[4] is True]
        not_supported = [row[0] for row in first if row[4] is not True]
        note = "Each outcome is checked separately. A better score cannot establish an effect of load."
        if supported and not_supported:
            note = "Only " + ", ".join(supported) + " passed. No forecast support for " + ", ".join(not_supported) + ". " + note
        return body | dict(cautions=[note,*body.get("cautions",[])])
    return body


def _history_view(lab, digest, kind):
    record = presentation(lab.store.get(digest, kind))
    if kind == "write_brief" and any(archived_forecast(lab.store.get(d)) for d in record.get("parents", [])):
        return record | dict(cautions=[ARCHIVED_FORECAST, *record.get("cautions", [])])
    return record


def records(lab, body: dict, tick=lambda _: None) -> dict:
    """Inspect the ledger through the same withdrawal filter as other Studio views."""
    if body.get("action") == "integrity":
        return lab.store.verify(tick)
    if body.get("action") == "programme":
        return lab.call("programme", body["request"], actor="studio", tick=tick)
    entries = lab.store.history()
    if not body.get("digest"):
        return {"entries": entries}
    digest = str(body["digest"])
    entry = next((e for e in entries if e["digest"] == digest), None)
    if not entry:
        raise Refusal("No saved record with that identity.")
    if body.get("action") == "replay":
        return lab.call("replay", dict(digest=digest), actor="studio", tick=tick)
    record = forecast_context(_history_view(lab, digest, entry["kind"]))
    keys = ("status", "origin", "request", "limits", "withdrawn", "providers", "environment", "nodes", "handoff")
    if entry["kind"] in KINDS and not record.get("withdrawn") and isinstance(record.get("tables"), list):
        keys += ("tables", "checks", "cautions", "reading", "sheet", "left_out", "method")
    details = {k: record[k] for k in keys if k in record}
    if notes := restrictions(record):
        details["restrictions"] = notes
    if not record.get("withdrawn"):
        from .plan_history import comparison_tables
        if tables := comparison_tables(entry["kind"],record):
            details.update(tables=tables,left_out=record.get("left_out",[]),
                           cautions=["Stored simulation intervals apply to the plans and models at this revision."])
        if entry["kind"] == "sheet":
            lab._check_source(record)
            quality = record.get("quality", {})
            details.update(rows=record["rows"], columns=record["columns"], issues=quality.get("issues", []),
                           transformation=record.get("made", {}).get("how"),
                           tables=[dict(title="Variables and completeness",
                                        head=["Variable", "Role", "Unit", "Type", "Missing", "Distinct"],
                                        rows=[[c["name"], c.get("role"), c.get("unit"), c["type"],
                                               c.get("missing"), c.get("distinct")] for c in quality.get("columns", [])])])
        request = record.get("request") or {}
        if isinstance(request, dict):
            sources = [*record.get("parents", []), record.get("sheet"), record.get("model"),
                       record.get("experiment"), record.get("twin"), request.get("pool"), request.get("sheet"), request.get("exposure_sheet")]
            sources += [s.get("sheet") for s in request.get("steps") or [] if isinstance(s, dict)]
            sources += list(request.get("results") or [])
            if entry["kind"] in {"squad","rank"}:
                sources += list(record.get("twins") or []) + list(request.get("pools") or [])
            by_digest = {e["digest"]: e for e in entries}
            details["sources"] = [by_digest[d] for d in dict.fromkeys(x for x in sources if isinstance(x, str))
                                  if d in by_digest and d != digest]
    return {"entry": entry, "details": details,
            "programme": record.get("result") if entry["kind"] == "programme" else None}


def pulse(lab, body: dict, tick=lambda _: None, *, reviewed=False) -> dict:
    """Synthetic studies only. A freeze binds the exact preview, including provider identity."""
    action = body["action"]
    if action == "history":
        return {"runs": [dict(digest=e["digest"], at=e["created_at"], version=e["version"])
                         for e in lab.store.history("Pulse study") if e["kind"] == "research"][:100]}
    if action in ("open", "replay"):
        digest = str(body["digest"])
        record = lab.store.get(digest, "research")
        if action == "open":
            return dict(digest=digest, **presentation(record))
        return lab.call("replay", dict(digest=digest), actor="studio", tick=tick)
    if action not in ("preview", "freeze"):
        raise Refusal("Unknown study action.")
    request = body["request"]
    if action == "preview":
        result = lab.look("research", request, tick)
        return dict(preview=sha256(canonical(result).encode()).hexdigest(), **result)
    if not body.get("preview"):
        raise Refusal("Review the study before freezing.")
    if reviewed:
        return lab._perform("research", request, "local-agent", tick, approval=body["preview"],
                            review=dict(tool="research", proposal="synthetic-default/1", preview=body["preview"]))
    return lab.call("research", request, actor="studio",
                    tick=tick, approval=body["preview"])


def from_file(lab, body: dict, tick=lambda _: None) -> dict:
    """A file chosen on the page. It is written beside the workspace only for as long as it is read."""
    if body.get("capability") not in ("read_file", "add_sheet"):
        raise Refusal("The studio has no such action.")
    name = Path(str(body.get("file") or "data")).name
    with tempfile.TemporaryDirectory(dir=lab.store.folder) as scratch:
        path = Path(scratch) / name
        path.write_bytes(base64.b64decode(str(body.get("data") or ""), validate=True))
        return lab.call(body["capability"], dict(body.get("request") or {}) | dict(path=str(path)), actor="studio", tick=tick)


def ask(lab, body: dict, tick=lambda _: None) -> dict:
    kind, request = str(body.get("capability")), dict(body.get("request") or {})
    if body.get("keep"):
        if kind not in WRITES:
            raise Refusal("The studio has no such action.")
        if kind in READS:
            out = lab.publish_preview(kind, request, body.get("preview"), tick)
        else:
            out = lab.call(kind, request, actor="studio", tick=tick)
    else:
        if kind not in READS:
            raise Refusal("The studio has no such action.")
        out = lab.look(kind, request, tick)
        if kind in WRITES:
            out["preview"] = lab.preview_id(kind, out)
    if kind == "analyse_experiment":
        return out | dict(conduct_detail=inspect_conduct(lab, out))
    return _analysis_view(lab, out) if kind == "analyse" else out


def _analysis_view(lab, body: dict) -> dict:
    body = forecast_context(presentation(body))
    view = body | dict(drawing=drawing(lab, body)) | projections(lab, body)
    # Always describe the revision used for the computation, even when another
    # sheet is selected. Do not attribute a Lab file to a researchstore cohort.
    if sheet := body.get("sheet"):
        source = lab.store.get(sheet, "sheet")
        lab._check_source(source)
        run = body["request"]["run"]
        view["source_context"] = dict(
            revision=sheet, name=source["name"], origin=source["origin"], rows=source["rows"],
            current=lab.store.latest("sheet/" + source["name"]) == sheet,
            columns={key: {field: c.get(field) for field in ("role", "unit", "type")}
                     for key, c in source["columns"].items() if c.get("role") or c.get("unit")},
            scope={k: run[k] for k in ("cutoff", "until", "protocol", "cohort", "participants", "where")
                   if run.get(k) is not None})
    if figure := estimates(lab, body):
        view["estimates"] = figure
    if summary := diagnostics(body):
        view["diagnostics"] = summary
    if charts := panels(lab, body):
        view["panels"] = dict(schema="scientific-panels/1", method=body["method"], plots=charts)
    return view


def result(lab, digest: str, kind: str = "analyse") -> dict:
    if kind not in KINDS:
        raise Refusal("The studio has no such action.")
    body = _history_view(lab, digest, kind)
    if kind == "analyse":
        return dict(digest=digest, **_analysis_view(lab, body))
    if kind == "analyse_experiment":
        body = body | dict(conduct_detail=inspect_conduct(lab, body))
    return dict(digest=digest, **body, drawing=drawing(lab, body))


def drawing(lab, body: dict) -> dict | None:
    """The rows behind a result's picture. Above the limit a fixed sample is drawn, and the page says so."""
    figure = body.get("figure")
    if not figure or "x" not in figure or not isinstance(figure["x"], str) or figure["kind"] == "level":
        return None
    frame, columns = lab.sheet(body["sheet"])
    names = list(dict.fromkeys(n for n in (figure["x"], figure["y"], figure.get("subject")) if n))
    if only := figure.get("only"):       # the comparison group, not the whole sheet
        frame = frame.filter(pl.col(only[0]) == only[1])
    used = frame.select(names).drop_nulls()
    keep = used if len(used) <= MOST_POINTS else used[np.sort(np.random.default_rng(1).choice(len(used), MOST_POINTS, replace=False))]
    return dict(names=names, rows=rows(keep), all=len(used), units={n: columns[n]["unit"] for n in names}, types={n: columns[n]["type"] for n in names})


def export(lab, body: dict, tick=lambda _: None) -> dict:
    """Files go to one folder of the workspace, under a name that is still free."""
    folder = lab.store.folder / "exports"
    folder.mkdir(exist_ok=True)
    digest, kind = str(body.get("digest")), str(body.get("kind"))
    if kind not in (".csv", ".xlsx", ".parquet", ".zip"):
        raise Refusal("Choose CSV, Excel, Parquet or a complete record.")
    path = folder / f"{digest[:12]}{kind}"
    if path.exists():
        lab._lineage([digest], {o["digest"]: o["kind"] for o in lab.store.history()}, exporting=True)
        request = {"digest" if kind == ".zip" else "sheet": digest, "path": str(path)}
        if lab.store.export_receipt(request) != lab.export_receipt(path):
            raise Refusal("Damaged or obsolete export. Move it aside before exporting again.")
        return dict(path=str(path), already=True)
    return lab.call(*(("export", dict(digest=digest, path=str(path))) if kind == ".zip" else ("export_sheet", dict(sheet=digest, path=str(path)))), actor="studio", tick=tick)
