"""Explicit, read-only access to frozen research reports in the configured local archive."""
from contextlib import closing
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
import sqlite3

from ..response import Refusal


class ReportText(HTMLParser):
    """Return readable text to Studio without executing HTML from local reports."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("head", "script", "style"):
            self.hidden += 1
        elif tag in ("section", "h1", "h2", "h3", "p", "tr", "li", "br", "div"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("head", "script", "style"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip() + " ")


def _verified(connection, identity, store):
    if (not isinstance(identity,dict) or not isinstance(identity.get("entity_id"),str)
            or type(identity.get("version")) is not int or not 0 < identity["version"] < 2**63
            or not isinstance(identity.get("content_hash"),str)):
        raise Refusal("Choose a complete frozen report identity.")
    row = connection.execute(
        "SELECT document, content_hash FROM report_versions WHERE entity_id=? AND version=? "
        "AND status='FROZEN' AND content_hash=?",
        (identity["entity_id"], identity["version"], identity["content_hash"])).fetchone()
    if not row:
        raise Refusal("Frozen report unavailable. Refresh the archive.")
    try:
        document = json.loads(row["document"])
    except (TypeError, ValueError) as exc:
        raise Refusal("Unreadable frozen document.") from exc
    if not isinstance(document,dict) or any(document.get(k,v)!=v for k,v in (
            ("version", identity["version"]), ("content_hash", identity["content_hash"]),
            ("entity_id", identity["entity_id"]), ("status","FROZEN"))):
        raise Refusal("Frozen document metadata differs from its archive row.")
    frozen = document.get("frozen_content")
    if not isinstance(frozen, dict) or store._digest(frozen) != row["content_hash"]:
        raise Refusal("This version cannot be verified against its frozen content.")
    if frozen.get("study_id", identity["entity_id"]) != identity["entity_id"]:
        raise Refusal("The archived study identity differs from the selection.")
    return row["document"], frozen


def _changes(current, other, store):
    # Compare canonical JSON in Python before the browser can coerce large integers.
    changes = []
    for key in sorted(current.keys() | other.keys()):
        values = [store._canonical(doc[key]) if key in doc else None for doc in (current,other)]
        if values[0]!=values[1]:
            changes.append(dict(field=key, selected=values[0], compared=values[1]))
    return dict(changes=changes)


def frozen_context(frozen, store):
    """Project only the hash-verified version. Never fill omissions from current selections."""
    def fields(key, *names):
        item = frozen.get(key)
        return {k: item[k] for k in names if k in item} if isinstance(item, dict) else {}

    context = {
        "Study": fields("study", "id", "version", "design", "active_data_revision_id"),
        "Cohort": fields("cohort", "id", "version", "snapshot_id", "status"),
        "Data revision": fields("data_revision", "id", "number", "mode", "snapshot_id", "parent_revision_id"),
        "Snapshot": fields("snapshot", "id", "checksums"),
        "Plan": fields("plan", "id", "version", "primary_estimand", "cohort_id", "snapshot_id"),
        "Protocols": fields("study", "protocols").get("protocols"),
        "Cutoff": fields("plan", "cutoff").get("cutoff"),
    }
    parameters = fields("plan", "parameters").get("parameters")
    if isinstance(parameters, dict) and context["Cutoff"] is None:
        context["Cutoff"] = parameters.get("cutoff")
    if not context["Study"] and "study_id" in frozen:
        context["Study"] = {"id": frozen["study_id"]}
    if not context["Snapshot"] and "snapshot_id" in frozen:
        context["Snapshot"] = {"id": frozen["snapshot_id"]}
    return {k: None if v is None or v == {} or v == [] else store._canonical(v)
            for k, v in context.items()}


def reports(body: dict) -> dict:
    from ...data_root import data_root, DataRootConfigurationError
    from ... import researchstore as store

    try:
        root = data_root()
    except DataRootConfigurationError as error:
        raise Refusal(str(error)) from error
    path = root / "research" / "research.db"
    if not path.is_file():
        return dict(items=[], next=None)
    if not path.resolve().is_relative_to(root):
        raise Refusal("The report archive must be inside the configured data root.")
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=3)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA query_only=ON")
            connection.execute("BEGIN")
            if "identity" not in body:
                if "compare" in body:
                    raise Refusal("Choose the first frozen version.")
                offset = max(0, int(body.get("offset", 0)))
                rows = connection.execute(
                    "SELECT entity_id, version, content_hash, created_at FROM report_versions "
                    "WHERE status='FROZEN' ORDER BY created_at DESC, entity_id, version DESC LIMIT 51 OFFSET ?",
                    (offset,)).fetchall()
                return dict(items=[dict(row) for row in rows[:50]], offset=offset,
                            next=offset+50 if len(rows)>50 else None)
            identity = body["identity"]
            raw, frozen = _verified(connection, identity, store)
            if "compare" in body:
                other = body["compare"]
                if (not isinstance(other,dict) or other.get("entity_id")!=identity["entity_id"]
                        or other.get("version")==identity["version"]):
                    raise Refusal("Choose another frozen version from this study.")
                _, second = _verified(connection, other, store)
                return _changes(frozen, second, store)
            versions = connection.execute(
                "SELECT entity_id, version, content_hash FROM report_versions "
                "WHERE status='FROZEN' AND entity_id=? AND version<>? ORDER BY version DESC",
                (identity["entity_id"],identity["version"])).fetchall()
            result = dict(document=raw, context=frozen_context(frozen, store), title=frozen.get("title") or identity["entity_id"],
                          alternatives=[dict(v) for v in versions])
            required = {"study", "project", "question", "hypotheses", "snapshot", "plan", "cohort"}
            if not required.issubset(frozen):
                return dict(result, text="Incomplete historical context. Only the recorded document is available.")
            # All renderer reads use this same SQLite snapshot, never the writable schema initializer.
            token = store._transaction_connection.set(connection)
            try:
                html = store.export_html(identity["entity_id"], identity["version"])
            finally:
                store._transaction_connection.reset(token)
            parser = ReportText()
            parser.feed(html)
            parser.close()
            content = html.replace("\n", os.linesep)
            return dict(result, text="".join(parser.parts), html=content, sha256=sha256(content.encode()).hexdigest())
    except sqlite3.Error as error:
        raise Refusal("Cannot read the configured frozen reports. No schema changes were made.") from error
