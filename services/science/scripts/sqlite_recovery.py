"""Create, verify, and stage a private SQLite Online Backup API recovery."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path
from typing import Any

from dynamis_science.data_root import DataRootConfigurationError, ROOT, data_root


class RecoveryError(RuntimeError):
    """Raised when a private research-store backup cannot be trusted."""


MAX_SNAPSHOT_BYTES = 10_000_000_000
SNAPSHOT_ID = re.compile(r"(?:DATA-U-[A-F0-9]{8}|DS-ADMITTED-[A-F0-9]{12})\Z")


def _snapshot_references(database: Path) -> tuple[set[str], dict[str, dict]]:
    """Read references from the backup, including historical revisions."""
    ids, snapshots = set(), {}

    def visit(value):
        if isinstance(value, dict):
            if value.get("checksums") and SNAPSHOT_ID.fullmatch(str(value.get("id", ""))):
                snapshots[value["id"]] = value
            for key, child in value.items():
                if key in {"snapshot_id", "dataset_snapshot_id", "dataset_snapshot_ids", "input_snapshot_ids"}:
                    for item in child if isinstance(child, list) else [child]:
                        if isinstance(item, str) and SNAPSHOT_ID.fullmatch(item):
                            ids.add(item)
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    connection = _readonly(database)
    try:
        tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for table in tables:
            quoted = '"' + table.replace('"', '""') + '"'
            columns = {row[1] for row in connection.execute(f"PRAGMA table_info({quoted})")}
            if "snapshot_id" in columns:
                ids.update(row[0] for row in connection.execute(f"SELECT snapshot_id FROM {quoted}") if isinstance(row[0], str) and SNAPSHOT_ID.fullmatch(row[0]))
            if "document" in columns:
                for (document,) in connection.execute(f"SELECT document FROM {quoted}"):
                    visit(json.loads(document))
    finally:
        connection.close()
    return ids, snapshots


def _restore_snapshots(source_root: Path, destination_root: Path, database: Path, *, verify_only=False) -> None:
    """Copy only referenced analytical snapshots, checking hashes while streaming."""
    ids, recorded = _snapshot_references(database)
    remaining = min(MAX_SNAPSHOT_BYTES, shutil.disk_usage(destination_root).free)

    def copy(source: Path, target: Path, expected: str | None = None):
        nonlocal remaining
        if source.is_symlink() or not source.is_file() or any(p.is_symlink() or p.is_junction() for p in source.parents if p != source_root.parent):
            raise RecoveryError(f"Missing or linked snapshot asset: {source}")
        if source.stat().st_size > remaining:
            raise RecoveryError("Referenced snapshot assets exceed the available restore budget")
        if verify_only:
            if expected is not None and _hash(source) != expected:
                raise RecoveryError("Restored snapshot checksum mismatch")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with source.open("rb") as src, target.open("xb") as dst:
            while chunk := src.read(min(1024**2, remaining + 1)):
                remaining -= len(chunk)
                if remaining < 0:
                    raise RecoveryError("Referenced snapshot assets exceed the available restore budget")
                digest.update(chunk)
                dst.write(chunk)
        if expected is not None and digest.hexdigest() != expected:
            raise RecoveryError(f"Snapshot asset failed its recorded checksum: {source}")

    admitted = False
    for identity in sorted(ids):
        workspace = identity.startswith("DATA-U-")
        relative = Path("research/data" if workspace else "admitted") / identity
        source = source_root / relative
        if workspace:
            snapshot = recorded.get(identity)
            if snapshot is None:
                raise RecoveryError(f"No recorded snapshot metadata for {identity}")
            checksums = snapshot.get("checksums", {})
        else:
            admitted = True
            try:
                if source.is_symlink() or any(p.is_symlink() for p in source.parents):
                    raise RecoveryError(f"Linked snapshot directory: {source}")
                for name in ("snapshot.json", "provenance_manifest.json"):
                    metadata = source / name
                    if metadata.is_symlink() or not metadata.is_file() or metadata.stat().st_size > 16 * 1024**2:
                        raise RecoveryError(f"Missing, linked or oversized snapshot metadata: {metadata}")
                manifest = json.loads((source / "provenance_manifest.json").read_text(encoding="utf-8"))
                snapshot = json.loads((source / "snapshot.json").read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise RecoveryError(f"Missing or invalid admitted snapshot metadata for {identity}") from exc
            if snapshot.get("id") != identity:
                raise RecoveryError(f"Snapshot identity does not match {identity}")
            checksums = manifest.get("content_hashes", {})
            if identity in recorded and recorded[identity]["checksums"] != checksums:
                raise RecoveryError(f"Snapshot manifest differs from the backup for {identity}")
            for name in ("snapshot.json", "provenance_manifest.json"):
                copy(source / name, destination_root / relative / name)
        if not checksums:
            raise RecoveryError(f"No recorded checksums for {identity}")
        for name, checksum in checksums.items():
            if not re.fullmatch(r"[A-Za-z0-9_]+\.parquet", name) or not re.fullmatch(r"[a-fA-F0-9]{64}", str(checksum)):
                raise RecoveryError(f"Invalid snapshot checksum entry for {identity}")
            copy(source / name, destination_root / relative / name, checksum.lower())
    if admitted:
        # The application resolves admitted snapshots through these local registries.
        for name in ("admission_sources.json", "admission_source_artifacts.json", "admission_records.json", "admission_instruments.json", "admission_protocols.json"):
            source = source_root / "artifacts" / name
            if source.exists():
                copy(source, destination_root / "artifacts" / name)


def _within(path: Path, parent: Path) -> bool:
    return path == parent or path.is_relative_to(parent)


def _private_path(value: str | Path, root: Path, label: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise RecoveryError(f"{label} must be an absolute path")
    if path.is_symlink():
        raise RecoveryError(f"{label} cannot be a symbolic link")
    path = path.resolve()
    if not _within(path, root) or path.is_relative_to(ROOT):
        raise RecoveryError(f"{label} must remain inside the private data root")
    return path


def _readonly(database: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=30)


def inspect_database(database: Path) -> dict[str, Any]:
    if not database.is_file():
        raise RecoveryError(f"Research database not found: {database}")
    connection = _readonly(database)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        integrity = [row[0] for row in connection.execute("PRAGMA integrity_check")]
        violations = len(connection.execute("PRAGMA foreign_key_check").fetchall())
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        required = {"projects", "entities", "runs", "evidence", "audit"}
        if missing := required.difference(tables):
            raise RecoveryError(f"Research schema is missing tables: {', '.join(sorted(missing))}")
        counts = {}
        for name in tables:
            table = '"' + name.replace('"', '""') + '"'
            counts[name] = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        record_counts = {
            "projects": counts["projects"],
            "studies": connection.execute(
                "SELECT COUNT(*) FROM entities WHERE kind='STUDY'"
            ).fetchone()[0],
            "monitoring_programs": connection.execute(
                "SELECT COUNT(*) FROM entities WHERE kind='MONITORING'"
            ).fetchone()[0],
            "runs": counts["runs"],
            "evidence": counts["evidence"],
            "audit_records": counts["audit"],
        }
        digest = hashlib.sha256()
        for line in connection.iterdump():
            digest.update(line.encode("utf-8"))
            digest.update(b"\n")
        summary = {
            "database": str(database),
            "bytes": database.stat().st_size,
            "integrity_check": integrity,
            "foreign_key_violations": violations,
            "foreign_keys": connection.execute("PRAGMA foreign_keys").fetchone()[0],
            "journal_mode": connection.execute("PRAGMA journal_mode").fetchone()[0],
            "schema_version": connection.execute("PRAGMA user_version").fetchone()[0],
            "tables": tables,
            "table_count": len(tables),
            "row_counts": counts,
            "record_counts": record_counts,
            "logical_sha256": digest.hexdigest(),
        }
    finally:
        connection.close()
    if integrity != ["ok"] or violations or summary["foreign_keys"] != 1:
        raise RecoveryError(f"SQLite integrity or foreign-key check failed: {summary}")
    if summary["schema_version"] < 1:
        raise RecoveryError("Research database has no recognized schema version")
    return summary


def _same_database_state(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return all(
        left[key] == right[key]
        for key in ("schema_version", "tables", "row_counts", "record_counts", "logical_sha256")
    )


def _backup_sqlite(destination: Path) -> dict[str, Any]:
    root = data_root()
    source = root / "research" / "research.db"
    destination = _private_path(destination, root, "Backup path")
    if destination == source.resolve():
        raise RecoveryError("Backup path must be separate from the operational database")
    if destination.exists() or destination.is_symlink():
        raise RecoveryError(f"Refusing to overwrite existing backup: {destination}")

    before = inspect_database(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    source_connection = _readonly(source)
    target_connection = sqlite3.connect(str(destination), timeout=30)
    try:
        target_connection.execute("PRAGMA synchronous=FULL")
        source_connection.backup(target_connection)
        checkpoint = target_connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if checkpoint is None or checkpoint[0] != 0:
            raise RecoveryError("Backup WAL could not be checkpointed")
        journal_mode = target_connection.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
        if str(journal_mode).lower() != "delete":
            raise RecoveryError("Backup database could not be closed out as a standalone file")
    finally:
        target_connection.close()
        source_connection.close()

    after = inspect_database(source)
    backup = inspect_database(destination)
    if not _same_database_state(before, after):
        raise RecoveryError("Operational database records changed while taking the backup")
    if not _same_database_state(before, backup):
        raise RecoveryError("Online backup does not match the operational database")
    return {"source": after, "backup": backup}


def _copy_recovery_assets(source_root: Path, destination_root: Path) -> None:
    remaining = min(MAX_SNAPSHOT_BYTES, shutil.disk_usage(destination_root).free)
    for name in ("snapshots", "manifests", "qualification", "reports"):
        source = source_root / name
        if not source.exists():
            continue
        if source.is_symlink() or source.is_junction():
            raise RecoveryError(f"Refusing to copy a symlinked private recovery directory: {source}")
        if any(path.is_symlink() or path.is_junction() for path in source.rglob("*")):
            raise RecoveryError(f"Refusing to follow a symlink in private recovery data: {source}")
        remaining -= sum(path.stat().st_size for path in source.rglob("*") if path.is_file())
        if remaining < 0:
            raise RecoveryError("Private recovery assets exceed the storage budget")
        shutil.copytree(source, destination_root / name)


def _reopen_through_application(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    previous_root = os.environ.get("DYNAMISSCIENCE_DATA_ROOT")
    os.environ["DYNAMISSCIENCE_DATA_ROOT"] = str(root)
    try:
        from dynamis_science import researchstore

        projects = researchstore.list_projects(include_archived=True)
        studies = researchstore.list_entities(kind="STUDY")
        programs = researchstore.list_entities(kind="MONITORING")
        runs = researchstore.list_runs()
        evidence = researchstore.list_evidence()
        counts = {
            "projects": len(projects),
            "studies": len(studies),
            "monitoring_programs": len(programs),
            "runs": len(runs),
            "evidence": len(evidence),
        }
        for key, value in counts.items():
            if value != expected["record_counts"][key]:
                raise RecoveryError(f"Application reopened {key}={value}; expected {expected['record_counts'][key]}")
        lineage_counts = [len(researchstore.lineage(item["id"])["nodes"]) for item in evidence]
        return {"record_counts": counts, "evidence_lineage_node_counts": lineage_counts}
    finally:
        if previous_root is None:
            os.environ.pop("DYNAMISSCIENCE_DATA_ROOT", None)
        else:
            os.environ["DYNAMISSCIENCE_DATA_ROOT"] = previous_root


def _restore_sqlite(backup: Path, destination_root: Path) -> dict[str, Any]:
    root = data_root()
    backup = _private_path(backup, root, "Backup path")
    destination_root = data_root(destination_root)
    destination_root = _private_path(destination_root, root / "tmp", "Restore root")
    if not backup.is_file():
        raise RecoveryError(f"Backup not found: {backup}")
    if backup == (root / "research" / "research.db").resolve():
        raise RecoveryError("Restore source must be a separate backup file")
    if destination_root == root or destination_root.exists() or destination_root.is_symlink():
        raise RecoveryError(f"Refusing to replace existing restore root: {destination_root}")

    expected = inspect_database(backup)
    destination_root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".restore-", dir=destination_root.parent) as temporary:
        staging = Path(temporary) / "workspace"
        staging.mkdir()
        _copy_recovery_assets(root, staging)
        _restore_snapshots(root, staging, backup)
        destination = staging / "research" / "research.db"
        destination.parent.mkdir(parents=True, exist_ok=True)
        source_connection = _readonly(backup)
        try:
            target_connection = sqlite3.connect(str(destination), timeout=30)
            try:
                source_connection.backup(target_connection)
            finally:
                target_connection.close()
        finally:
            source_connection.close()

        restored = inspect_database(destination)
        if not _same_database_state(expected, restored):
            raise RecoveryError("Restored database does not match the backup")
        application = _reopen_through_application(staging, expected)
        reopened = inspect_database(destination)
        if not _same_database_state(expected, reopened):
            raise RecoveryError("Application reopening changed restored database records")
        if destination_root.exists():
            raise RecoveryError(f"Refusing to replace existing restore root: {destination_root}")
        staging.rename(destination_root)
        reopened["database"] = str(destination_root / "research" / "research.db")
    return {
        "backup": expected,
        "restored": reopened,
        "application_reopen": application,
        "restore_root": str(destination_root),
    }


def _hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _lab_check(folder: Path) -> dict:
    from dynamis_science.lab.store import FORMAT, SCHEMA, Workspace

    database = folder / "lab.sqlite3"
    if not database.is_file():
        raise RecoveryError("Missing Lab database")
    # A valid user_version and healthy pages do not prove that history and
    # append-only triggers survived. Compare against the actual format DDL.
    query = "SELECT type, name, sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY type, name"
    with closing(_readonly(database)) as db, closing(sqlite3.connect(":memory:")) as reference:
        reference.executescript(SCHEMA)
        if db.execute(query).fetchall() != reference.execute(query).fetchall():
            raise RecoveryError("Incomplete or incompatible Lab schema")
        if db.execute("PRAGMA user_version").fetchone()[0] != FORMAT or db.execute("PRAGMA foreign_key_check").fetchone():
            raise RecoveryError("Unsupported Lab schema or broken references")
    result = Workspace(folder).verify()
    if result["sqlite"] != "ok" or result["damaged"] or result["missing"]:
        raise RecoveryError("Lab integrity or blob checksum failed")
    return result


def _snapshot_lab(root: Path, stage: Path) -> dict:
    source = root / "lab.sqlite3"
    if source.is_symlink() or not source.is_file():
        raise RecoveryError("Missing or linked Lab database")
    database = stage / source.name
    with closing(_readonly(source)) as db, closing(sqlite3.connect(database)) as target:
        db.backup(target)
        target.execute("PRAGMA journal_mode=DELETE")
    blobs = root / "blobs"
    if blobs.is_symlink() or blobs.is_junction() or not blobs.is_dir():
        raise RecoveryError("Missing or linked Lab blob directory")
    (stage / "blobs").mkdir()
    remaining = MAX_SNAPSHOT_BYTES - database.stat().st_size
    for path in blobs.iterdir():
        if path.suffix == ".partial":
            continue
        if not re.fullmatch("[0-9a-f]{64}", path.name) or path.is_symlink() or not path.is_file():
            raise RecoveryError("Unrecognized or linked Lab blob")
        remaining -= path.stat().st_size
        if remaining < 0:
            raise RecoveryError("Lab backup exceeds the storage budget")
        shutil.copyfile(path, stage / "blobs" / path.name)
    return _lab_check(stage)


def _member(kind: str, name: str) -> bool:
    if kind == "lab":
        return name == "lab.sqlite3" or bool(re.fullmatch("blobs/[0-9a-f]{64}", name))
    parts = name.split("/")
    if name == "research/research.db":
        return True
    return (len(parts) > 1 and (parts[0] in {"snapshots", "manifests", "qualification", "reports", "admitted", "artifacts"}
                              or parts[:2] == ["research", "data"])
            and all(part and part not in (".", "..") and not part.endswith((" ", ".")) and not Path(part).is_reserved()
                    and not any(c in part for c in "\\\x00:") for part in parts))


def _publish(source: Path, target: Path):
    if target.exists() or target.is_symlink():
        raise RecoveryError("Refusing to overwrite a workspace or backup")
    if source.is_file():
        os.link(source, target)  # exclusive, same-volume publication
    else:
        source.rename(target)


def backup_workspace(root: Path, destination: Path, kind: str) -> dict:
    """Publish a single verified, private archive. Never include other workspaces or scratch."""
    root = data_root(root)
    if kind not in ("research", "lab") or (kind == "research" and root != data_root()):
        raise RecoveryError("Unknown or unconfigured workspace")
    if destination.is_symlink() or destination.exists() or not destination.is_absolute():
        raise RecoveryError("Choose a new absolute backup path")
    destination = destination.resolve()
    if destination.is_relative_to(ROOT) or (destination.is_relative_to(root) and destination.parent != root / "backups"):
        raise RecoveryError("Choose a private backup location outside the application and workspace data")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".backup-") as tmp:
        stage = Path(tmp) / "contents"
        stage.mkdir()
        if kind == "research":
            database = stage / "research/research.db"
            receipt = _backup_sqlite(database)
            _copy_recovery_assets(root, stage)
            _restore_snapshots(root, stage, database)
            receipt["backup"]["database"] = str(destination)
        else:
            receipt = {"backup": _snapshot_lab(root, stage)}
        packed = Path(tmp) / "package"
        hashes, count = {}, 0
        with zipfile.ZipFile(packed, "x") as archive:
            for path in sorted(stage.rglob("*")):
                if path.is_dir():
                    continue
                name = path.relative_to(stage).as_posix()
                count += path.stat().st_size
                if not _member(kind, name) or count > MAX_SNAPSHOT_BYTES:
                    raise RecoveryError("Unsupported workspace asset or backup too large")
                hashes[name] = _hash(path)
                archive.write(path, name)
            manifest = json.dumps(dict(format=1, kind=kind, sha256=hashes), sort_keys=True)
            if len(manifest.encode()) > 16 * 1024**2:
                raise RecoveryError("Backup inventory too large")
            archive.writestr("manifest.json", manifest)
        with zipfile.ZipFile(packed) as archive:
            for name, expected in hashes.items():
                with archive.open(name) as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                        raise RecoveryError("Backup checksum mismatch")
        receipt.update(sha256=_hash(packed), bytes=packed.stat().st_size, files=len(hashes))
        _publish(packed, destination)
        return receipt


def restore_workspace(backup: Path, destination: Path, kind: str) -> dict:
    if kind not in ("research", "lab") or backup.is_symlink() or not backup.is_file():
        raise RecoveryError("Choose a private workspace backup")
    if destination.exists() or destination.is_symlink():
        raise RecoveryError("Refusing to replace an existing workspace")
    destination = data_root(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    archive_hash = _hash(backup)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".restore-") as tmp:
        stage = Path(tmp) / "workspace"
        stage.mkdir()
        try:
            with zipfile.ZipFile(backup) as archive:
                names = archive.namelist()
                if len(set(names)) != len(names) or archive.getinfo("manifest.json").file_size > 16 * 1024**2:
                    raise RecoveryError("Invalid backup inventory")
                meta = json.loads(archive.read("manifest.json"))
                hashes = meta["sha256"]
                if meta["format"] != 1 or meta["kind"] != kind or not isinstance(hashes, dict) or set(names) != set(hashes) | {"manifest.json"}:
                    raise RecoveryError("Incompatible or incomplete backup")
                if sum(item.file_size for item in archive.infolist()) > MAX_SNAPSHOT_BYTES + 16 * 1024**2:
                    raise RecoveryError("Restore exceeds the storage budget")
                for name, expected in hashes.items():
                    if not _member(kind, name):
                        raise RecoveryError("Unexpected backup member")
                    target = stage / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as src, target.open("xb") as dst:
                        shutil.copyfileobj(src, dst, 1024**2)
                    if _hash(target) != expected:
                        raise RecoveryError("Asset checksum mismatch")
        except (ValueError, TypeError, KeyError, zipfile.BadZipFile) as exc:
            raise RecoveryError("Unreadable workspace backup") from exc
        if kind == "lab":
            checked = _lab_check(stage)
            receipt = dict(restored=checked)
        else:
            db = stage / "research/research.db"
            expected = inspect_database(db)
            expected["database"] = str(backup)
            _restore_snapshots(stage, stage, db, verify_only=True)
            reopened = _reopen_through_application(stage, expected)
            checked = inspect_database(db)
            if not _same_database_state(expected, checked):
                raise RecoveryError("Application changed restored records")
            checked["database"] = str(destination / "research/research.db")
            receipt = dict(backup=expected, restored=checked, application_reopen=reopened)
        if archive_hash != _hash(backup):
            raise RecoveryError("Backup changed during restore")
        _publish(stage, destination)
        return receipt | dict(restore_root=str(destination), sha256=archive_hash)


def backup_database(destination: Path) -> dict:
    return backup_workspace(data_root(), _private_path(destination, data_root(), "Backup path"), "research")


def restore_database(backup: Path, destination_root: Path) -> dict:
    root = data_root()
    backup = _private_path(backup, root, "Backup path")
    destination_root = _private_path(destination_root, root / "tmp", "Restore root")
    if backup.suffix.lower() in (".sqlite3", ".db") and not zipfile.is_zipfile(backup):
        return _restore_sqlite(backup, destination_root)  # pre-archive backups require their original assets
    return restore_workspace(backup, destination_root, "research")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify private SQLite Online Backup API recovery")
    subparsers = parser.add_subparsers(dest="command", required=True)
    backup = subparsers.add_parser("backup", help="create a private database backup")
    backup.add_argument("--destination", required=True, type=Path)
    verify = subparsers.add_parser("verify", help="check a private SQLite database read-only")
    verify.add_argument("--database", required=True, type=Path)
    restore = subparsers.add_parser("restore", help="restore to a new private tmp root and reopen it")
    restore.add_argument("--backup", required=True, type=Path)
    restore.add_argument("--destination-root", required=True, type=Path)
    lab_backup = subparsers.add_parser("lab-backup", help="archive a Lab database and blobs")
    lab_backup.add_argument("--workspace", required=True, type=Path)
    lab_backup.add_argument("--destination", required=True, type=Path)
    lab_restore = subparsers.add_parser("lab-restore", help="verify and reopen a private Lab archive")
    lab_restore.add_argument("--backup", required=True, type=Path)
    lab_restore.add_argument("--destination-root", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "lab-backup":
            result = backup_workspace(args.workspace, args.destination, "lab")
        elif args.command == "lab-restore":
            result = restore_workspace(args.backup, args.destination_root, "lab")
        elif args.command == "backup":
            result = backup_database(args.destination)
        elif args.command == "verify":
            database = _private_path(args.database, data_root(), "Database path")
            if zipfile.is_zipfile(database):
                with tempfile.TemporaryDirectory(dir=database.parent) as tmp:
                    result = restore_workspace(database, Path(tmp) / "check", "research")["backup"]
            else:
                result = inspect_database(database)
        else:
            result = restore_database(args.backup, args.destination_root)
        print(json.dumps(result, indent=2))
        return 0
    except (DataRootConfigurationError, RecoveryError, OSError, sqlite3.Error, shutil.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
