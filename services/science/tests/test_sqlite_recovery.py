from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import polars as pl
import pytest

from dynamis_science import data_root, researchstore
from scripts import sqlite_recovery
from scripts.sqlite_recovery import backup_database, inspect_database, restore_database


@pytest.fixture(autouse=True)
def installed_application_boundary(monkeypatch, tmp_path):
    # Exercise an installed application boundary even when pytest scratch is in a checkout.
    installed = tmp_path / "installed-app"
    monkeypatch.setattr(data_root, "ROOT", installed)
    monkeypatch.setattr(sqlite_recovery, "ROOT", installed)


def test_wal_online_backup_restores_and_reopens_separately(monkeypatch, tmp_path):
    root = tmp_path / "private-store"
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(root))
    researchstore.create_project("Recovery fixture", "Synthetic backup test")
    source = inspect_database(root / "research" / "research.db")

    backup_path = root / "backups" / "research-test.sqlite3"
    backup = backup_database(backup_path)
    assert backup["backup"]["journal_mode"].lower() == "delete"
    assert not Path(f"{backup_path}-wal").exists()
    assert not Path(f"{backup_path}-shm").exists()
    restored = restore_database(backup_path, root / "tmp" / "restore-test")
    restored_path = root / "tmp" / "restore-test" / "research" / "research.db"
    verified = inspect_database(restored_path)

    assert backup["source"]["logical_sha256"] == source["logical_sha256"]
    assert restored["backup"]["logical_sha256"] == verified["logical_sha256"]
    assert restored["application_reopen"]["record_counts"]["projects"] == 1
    assert verified["record_counts"]["projects"] == 1
    assert verified["journal_mode"].lower() == "wal"


def test_recovery_paths_use_installed_application_boundary(monkeypatch, tmp_path):
    install_dir = tmp_path / "installed-app"
    private_root = tmp_path / "private-data"
    install_dir.mkdir()
    private_root.mkdir()
    monkeypatch.setattr(sqlite_recovery, "ROOT", install_dir)
    backup = private_root / "backups" / "research.sqlite3"
    backup.parent.mkdir()

    assert sqlite_recovery._private_path(backup, private_root, "Backup path") == backup
    with pytest.raises(sqlite_recovery.RecoveryError, match="private data root"):
        sqlite_recovery._private_path(install_dir / "research.sqlite3", private_root, "Backup path")


def test_restore_recovers_and_checks_historical_workspace_snapshot(monkeypatch, tmp_path):
    root = tmp_path / "private-store"
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(root))
    researchstore.create_project("Recovery fixture", "Synthetic snapshot test")
    identity = "DATA-U-12345678"
    data = root / "research" / "data" / identity
    data.mkdir(parents=True)
    table = data / "measurements.parquet"
    frame = pl.DataFrame({"person": ["A", "B"], "value": [1.0, 2.0]})
    frame.write_parquet(table)
    checksum = hashlib.sha256(table.read_bytes()).hexdigest()
    snapshot = dict(id=identity, workspace_snapshot=True, tables={"measurements": {"file": table.name, "rows": 2}}, checksums={table.name: checksum})
    admitted_id = "DS-ADMITTED-ABCDEF123456"
    admitted = root / "admitted" / admitted_id
    admitted.mkdir(parents=True)
    admitted_table = "cmj_trials.parquet"
    frame.write_parquet(admitted / admitted_table)
    admitted_checksum = hashlib.sha256((admitted / admitted_table).read_bytes()).hexdigest()
    (admitted / "snapshot.json").write_text(json.dumps(dict(id=admitted_id, table="cmj_trials", row_count=2,
                                                            source_artifact_id="ART-TEST", rights_status="FIXTURE_ONLY")), encoding="utf-8")
    (admitted / "provenance_manifest.json").write_text(json.dumps(dict(content_hashes={admitted_table: admitted_checksum})), encoding="utf-8")
    registry = root / "artifacts"
    registry.mkdir(exist_ok=True)
    (registry / "admission_source_artifacts.json").write_text(json.dumps([dict(id="ART-TEST", source_id="SRC-TEST")]), encoding="utf-8")
    (registry / "admission_sources.json").write_text(json.dumps([dict(id="SRC-TEST", name="Synthetic", publisher="Tests", dataset_identity="TEST")]), encoding="utf-8")
    revision = dict(id=identity, snapshot_id=identity, snapshot=snapshot,
                    inputs=[dict(id=admitted_id, checksums={admitted_table: admitted_checksum})], input_snapshot_ids=[admitted_id])
    with sqlite3.connect(root / "research" / "research.db") as db:
        db.execute("INSERT INTO workspace_revisions VALUES (?, ?, ?, ?)", (identity, "fixture", 1, json.dumps(revision)))
    (data / "unreferenced.parquet").write_bytes(b"not part of the snapshot")
    backup = root / "backups" / "research.sqlite3"
    backup_database(backup)
    destination = root / "tmp" / "restored"
    result = restore_database(backup, destination)
    assert Path(result["restored"]["database"]).is_file()
    restored_table = destination / "research" / "data" / identity / table.name
    assert hashlib.sha256(restored_table.read_bytes()).hexdigest() == checksum
    assert not (restored_table.parent / "unreferenced.parquet").exists()
    assert hashlib.sha256((destination / "admitted" / admitted_id / admitted_table).read_bytes()).hexdigest() == admitted_checksum
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(destination))
    assert researchstore.read_snapshot_table(identity, "measurements").equals(frame)
    assert researchstore.read_snapshot_table(admitted_id, "cmj_trials").equals(frame)
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(root))
    table.write_bytes(b"changed")
    with pytest.raises(sqlite_recovery.RecoveryError, match="checksum"):
        restore_database(backup, root / "tmp" / "corrupt")
    assert not (root / "tmp" / "corrupt").exists()
