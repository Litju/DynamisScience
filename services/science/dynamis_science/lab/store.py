"""Append-only, content-addressed workspace: one folder with a SQLite file and Parquet blobs.

An object is identified by the SHA-256 of its kind and content, so history cannot be edited without
changing identity, and recomputing the same result yields the same digest. Names point at a
growing list of versions; the event log records who asked for what.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

FORMAT = 1
SCHEMA = """
CREATE TABLE objects(digest TEXT PRIMARY KEY, kind TEXT NOT NULL, created_at TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE versions(name TEXT NOT NULL, version INTEGER NOT NULL, digest TEXT NOT NULL REFERENCES objects(digest),
                      created_at TEXT NOT NULL, PRIMARY KEY(name, version));
CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
                    status TEXT NOT NULL, detail TEXT NOT NULL);
""" + "".join(
    f"CREATE TRIGGER {table}_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT, 'append-only'); END;\n"
    for table in ("objects", "versions", "events") for verb in ("UPDATE", "DELETE"))


class IntegrityError(RuntimeError):
    pass


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def rounded(value):
    """Ten significant digits: enough for science, coarse enough to hide last-bit BLAS differences."""
    if isinstance(value, float):
        return float(f"{value:.10g}")
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(v) for v in value]
    return value


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


_WRITING = threading.Lock()


def _files(body) -> set[str]:
    """Digests of the stored files that an object refers to."""
    if not isinstance(body, dict):
        return set()
    named = {v for k, v in body.items() if k in ("draws_file", "sha256") and isinstance(v, str)}
    if isinstance(body.get("tables"), dict):
        named.update(v for v in body["tables"].values() if isinstance(v, str))
    return named.union(*map(_files, body.values()))


def references(kind: str, body: dict, kinds: dict[str, str]) -> set[str]:
    """Resolve scientific edges, including inputs omitted from filtered results."""
    found = set()

    def require(key, expected):
        if not isinstance(key, str) or key not in kinds or (expected and kinds[key] != expected):
            raise IntegrityError(f"Missing or incompatible {expected or 'parent'} reference in {kind}.")
        found.add(key)

    required = {"analyse": ("sheet",), "fit_model": ("sheet",), "twin": ("dataset",),
                "analyse_experiment": ("experiment", "sheet"), "project_model": ("model",),
                "search_plans": ("model",), "simulation": ("twin",), "sensitivity": ("twin",),
                "stress": ("twin",), "sweep": ("twin",)}
    if any(key not in body for key in required.get(kind, ())):
        raise IntegrityError(f"Incomplete lineage in {kind}.")
    for record in (body, body.get("request", {})):
        for key, expected in (("dataset", "dataset"), ("sheet", "sheet"), ("twin", "twin"),
                              ("model", "fit_model"), ("experiment", "register_experiment"),
                              ("pool", "pool"), ("exposure_sheet", "sheet")):
            if record.get(key) is not None:
                require(record[key], expected)
        for key, expected in (("twins", "twin"), ("pools", "pool"), ("results", None)):
            if key == "results" and (kind != "write_brief" or record is body):
                continue
            for digest in record.get(key, []):
                require(digest, expected)
    if kind == "workflow":
        steps = body["request"]["steps"]
        if not steps or list(dict.fromkeys(step["sheet"] for step in steps)) != body.get("parents"):
            raise IntegrityError("Workflow inputs differ from its lineage.")
    if kind == "research" and len(body.get("parents", [])) != 1:
        raise IntegrityError("Missing study protocol.")
    for parent in body.get("parents", []):
        require(parent, {"workflow": "sheet", "research": "pulse_protocol", "sheet": "sheet", "fit_model": "sheet", "search_plans": "fit_model"}.get(kind))
    return found


class Workspace:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder).resolve()
        database = self.folder / "lab.sqlite3"
        if not database.exists() and self.folder.exists() and any(self.folder.iterdir()):
            raise IntegrityError(f"{self.folder} is not empty and is not a lab workspace.")
        (self.folder / "blobs").mkdir(parents=True, exist_ok=True)
        self._path = database
        self._local = threading.local()
        with self._connect() as db:
            found = db.execute("PRAGMA user_version").fetchone()[0]
            if found > FORMAT:
                raise IntegrityError("This workspace was written by a newer version of DynamisScience.")
            if found == 0:
                db.executescript(f"BEGIN IMMEDIATE; {SCHEMA} PRAGMA user_version={FORMAT}; COMMIT;")

    @contextmanager
    def publication(self):
        """One writer transaction for a reviewed calculation, versions and event."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._local.writer = db
            try:
                yield
            finally:
                del self._local.writer

    @contextmanager
    def _connect(self):
        if writer := getattr(self._local, "writer", None):
            yield writer
            return
        # One short connection per call: safe from worker threads, and never holds the file open.
        db = sqlite3.connect(self._path, timeout=10)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def put(self, kind: str, body: dict, name: str | None = None) -> str:
        # New analyses contain exact provider evidence. Historical objects are read verbatim.
        text = canonical(body if kind in ("analyse", "workflow") or body.get("precision") == "canonical-json/1" else rounded(body))
        digest = hashlib.sha256(f"{kind}\n{text}".encode()).hexdigest()
        with self._connect() as db:
            if not db.in_transaction:
                db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO objects VALUES(?,?,?,?)", (digest, kind, _now(), text))
            if name:
                last = db.execute("SELECT version, digest FROM versions WHERE name=? ORDER BY version DESC LIMIT 1", (name,)).fetchone()
                if last is None or last[1] != digest:
                    db.execute("INSERT INTO versions VALUES(?,?,?,?)", (name, (last[0] if last else 0) + 1, digest, _now()))
        return digest

    def get(self, digest: str, kind: str | None = None) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT kind, body FROM objects WHERE digest=?", (digest,)).fetchone()
        if row is None:
            raise KeyError(f"No object {digest[:12]} in this workspace.")
        if hashlib.sha256(f"{row[0]}\n{row[1]}".encode()).hexdigest() != digest:
            raise IntegrityError(f"Object {digest[:12]} does not match its digest.")
        if kind and row[0] != kind:
            raise KeyError(f"Object {digest[:12]} is a {row[0]}, not a {kind}.")
        return json.loads(row[1])

    def put_blob(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        path = self.folder / "blobs" / digest
        with _WRITING:  # also repairs a lost or damaged file when the same content is stored again
            if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                temporary = path.with_name(f"{uuid.uuid4().hex}.partial")
                temporary.write_bytes(data)
                temporary.replace(path)
        return digest

    def get_blob(self, digest: str) -> bytes:
        try:
            data = (self.folder / "blobs" / digest).read_bytes()
        except FileNotFoundError:
            raise IntegrityError(f"Stored file {digest[:12]} is missing from this workspace.") from None
        if hashlib.sha256(data).hexdigest() != digest:
            raise IntegrityError(f"Stored file {digest[:12]} does not match its digest.")
        return data

    def log(self, actor: str, action: str, status: str, detail: dict) -> None:
        with self._connect() as db:
            db.execute("INSERT INTO events(at, actor, action, status, detail) VALUES(?,?,?,?,?)",
                       (_now(), actor, action, status, canonical(rounded(detail))))

    def export_receipt(self, request: dict) -> dict | None:
        with self._connect() as db:
            for (detail,) in db.execute("SELECT detail FROM events WHERE action IN ('export','export_sheet') "
                                        "AND status='done' ORDER BY id DESC"):
                event = json.loads(detail)
                if event.get("request") == request:
                    return event.get("receipt")
        return None

    def events(self, limit: int = 200) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT id, at, actor, action, status, detail FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(("id", "at", "actor", "action", "status"), r[:5]), detail=json.loads(r[5])) for r in rows]

    def history(self, prefix: str = "") -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT v.name, v.version, v.digest, v.created_at, o.kind FROM versions v JOIN objects o USING(digest) "
                              "WHERE substr(v.name, 1, ?) = ? ORDER BY v.created_at DESC, v.version DESC", (len(prefix), prefix)).fetchall()
        return [dict(zip(("name", "version", "digest", "created_at", "kind"), r)) for r in rows]

    def latest(self, name: str) -> str | None:
        return next((r["digest"] for r in self.history(name) if r["name"] == name), None)

    def verify(self, tick=lambda _: None) -> dict:
        """Re-hash everything; also reports damage SQLite itself can detect."""
        tick(0.)
        with self._connect() as db:
            sqlite = db.execute("PRAGMA integrity_check").fetchone()[0]
            digests = dict(db.execute("SELECT digest, kind FROM objects"))
        bad, needed = [], set()
        for i, digest in enumerate(digests):
            tick(.5 * i / len(digests))
            try:
                body = self.get(digest)
                needed |= _files(body)
                references(digests[digest], body, digests)
            except (IntegrityError, KeyError, TypeError, AttributeError, ValueError):
                bad.append(digest)
        blobs = [p for p in (self.folder / "blobs").iterdir() if p.suffix != ".partial"]
        for i, path in enumerate(blobs):
            progress = .5 + .5*i/len(blobs)
            tick(progress)
            if path.is_symlink() or not path.is_file():
                bad.append(path.name)
                continue
            with path.open("rb") as stream:
                h = hashlib.sha256()
                while block := stream.read(1024*1024):
                    tick(progress)
                    h.update(block)
                if h.hexdigest() != path.name:
                    bad.append(path.name)
        tick(1.)
        return dict(sqlite=sqlite, objects=len(digests), files=len(blobs), damaged=bad, missing=sorted(needed - {p.name for p in blobs}))
