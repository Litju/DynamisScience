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
            if not body.get("identity"):
                offset = max(0, int(body.get("offset", 0)))
                rows = connection.execute(
                    "SELECT entity_id, version, content_hash, created_at FROM report_versions "
                    "WHERE status='FROZEN' ORDER BY created_at DESC, entity_id, version DESC LIMIT 51 OFFSET ?",
                    (offset,)).fetchall()
                return dict(items=[dict(row) for row in rows[:50]], offset=offset,
                            next=offset+50 if len(rows)>50 else None)
            identity = body["identity"]
            row = connection.execute(
                "SELECT document, content_hash FROM report_versions WHERE entity_id=? AND version=? "
                "AND status='FROZEN' AND content_hash=?",
                (identity["entity_id"], identity["version"], identity["content_hash"])).fetchone()
            if not row:
                raise Refusal("Frozen report unavailable. Refresh the archive.")
            document = json.loads(row["document"])
            frozen = document.get("frozen_content")
            if not isinstance(frozen, dict) or store._digest(frozen) != row["content_hash"]:
                raise Refusal("This version cannot be verified against its frozen content.")
            if frozen.get("study_id", identity["entity_id"]) != identity["entity_id"]:
                raise Refusal("The archived study identity differs from the selection.")
            result = dict(document=row["document"], title=frozen.get("title") or identity["entity_id"])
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
