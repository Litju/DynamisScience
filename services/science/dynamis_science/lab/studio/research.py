"""What the data and statistics page may ask for: the same typed capabilities as everybody else, plus files from the person's own hand."""
from __future__ import annotations

import base64
import tempfile
from pathlib import Path

import numpy as np
import polars as pl
from pydantic import TypeAdapter

from .. import analyse, engines, sheets
from ..response import Refusal
from ..sheets import rows

READS = ("view_sheet", "query_sheets", "analyse")            # shown, nothing stored
WRITES = ("change_sheet", "restore_sheet", "save_query", "analyse")
MOST_POINTS = 1500


def start(lab) -> dict:
    """Sheets, results and the forms. Forms come from the request types, so the page cannot offer what the engine does not accept."""
    out = {}
    for entry in lab.store.history("sheet/"):
        out.setdefault(entry["name"][len("sheet/"):], []).append(dict(digest=entry["digest"], at=entry["created_at"]))
    results = [dict(digest=e["digest"], at=e["created_at"], name=e["name"][len("analyse/"):]) for e in lab.store.history("analyse/")[:50]]
    return dict(sheets=out, results=results, steps=TypeAdapter(sheets.Step).json_schema(), methods=analyse.Analyse.model_json_schema(), units=sorted(sheets.QUANTITY), engines=engines.status())


def from_file(lab, body: dict) -> dict:
    """A file chosen on the page. It is written beside the workspace only for as long as it is read."""
    if body.get("capability") not in ("read_file", "add_sheet"):
        raise Refusal("The studio has no such action.")
    name = Path(str(body.get("file") or "data")).name
    with tempfile.TemporaryDirectory(dir=lab.store.folder) as scratch:
        path = Path(scratch) / name
        path.write_bytes(base64.b64decode(str(body.get("data") or ""), validate=True))
        return lab.call(body["capability"], dict(body.get("request") or {}) | dict(path=str(path)), actor="studio")


def ask(lab, body: dict) -> dict:
    kind, request = str(body.get("capability")), dict(body.get("request") or {})
    if body.get("keep"):
        if kind not in WRITES:
            raise Refusal("The studio has no such action.")
        out = lab.call(kind, request, actor="studio")
    else:
        if kind not in READS:
            raise Refusal("The studio has no such action.")
        out = lab.look(kind, request)
    return out | dict(drawing=drawing(lab, out)) if kind == "analyse" else out


def result(lab, digest: str) -> dict:
    body = lab.store.get(digest, "analyse")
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


def export(lab, body: dict) -> dict:
    """Files go to one folder of the workspace, under a name that is still free."""
    folder = lab.store.folder / "exports"
    folder.mkdir(exist_ok=True)
    digest, kind = str(body.get("digest")), str(body.get("kind"))
    if kind not in (".csv", ".xlsx", ".parquet", ".zip"):
        raise Refusal("Choose CSV, Excel, Parquet or a complete record.")
    path = folder / f"{digest[:12]}{kind}"
    if path.exists():
        return dict(path=str(path), already=True)
    return lab.call(*(("export", dict(digest=digest, path=str(path))) if kind == ".zip" else ("export_sheet", dict(sheet=digest, path=str(path)))), actor="studio")
