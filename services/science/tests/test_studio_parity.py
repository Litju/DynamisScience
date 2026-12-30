"""Guard the retired test inventory even on source archives without Git history."""
import ast
import csv
import hashlib
from pathlib import Path
import shutil
import subprocess

TESTS = Path(__file__).resolve().parent
REGISTER = TESTS.parents[2] / "docs/lab/studio-parity.tsv"
BASE = "f81f855a7490257a47dc35b85bb2d4c0d42e6223"
KEYS = "200b7d9f8fdda40712496f9d485ec91abb1a206cfd329864d9ae0103caa78919"


def definitions(source):
    return {node.name: ast.dump(node) for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")}


def test_removed_cases_have_a_live_review_target():
    with REGISTER.open(encoding="utf8", newline="") as table:
        rows = list(csv.DictReader(table, delimiter="\t"))
    keys = sorted(row["retired"] for row in rows)
    assert len(keys) == len(set(keys)) == 166
    assert hashlib.sha256("\n".join(keys).encode()).hexdigest() == KEYS
    history = shutil.which("git") and subprocess.run(
        ["git", "cat-file", "-e", BASE], cwd=TESTS, capture_output=True
    ).returncode == 0
    original = {}
    current = {}
    for row in rows:
        assert row["destination"]
        assert row["standing"] in {"verify-interaction", "same-body", "owner-review", "service-only"}
        file, _, name = row["check"].partition("::")
        assert (TESTS / file).is_file()
        if name:
            if file not in current:
                current[file] = definitions((TESTS / file).read_bytes())
            assert name in current[file]
        if row["standing"] == "same-body" and history:
            old, case = row["retired"].split("::")
            if old not in original:
                original[old] = definitions(subprocess.check_output(
                    ["git", "show", f"{BASE}:services/science/tests/{old}"], cwd=TESTS
                ))
            assert original[old][case] == current[file][name]


def test_archive_rejects_changed_content_without_initializing_or_mutating_store(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing

    import pytest
    from dynamis_science import researchstore as store
    from dynamis_science.lab.response import Refusal
    from dynamis_science.lab.studio.archive import reports

    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(tmp_path))
    assert reports({})["items"] == []
    folder = tmp_path / "research"
    folder.mkdir(exist_ok=True)
    db = folder / "research.db"
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("CREATE TABLE report_versions(entity_id, version, content_hash, created_at, status, document)")
        connection.executemany("INSERT INTO report_versions VALUES(?, 1, ?, 0, ?, ?)", [
            (str(i), store._digest({"title": "original"}), "FROZEN" if i < 51 else "DRAFT",
             '{"frozen_content":{"title":"changed"}}') for i in range(52)
        ])
        connection.commit()
    original = db.read_bytes()
    first = reports({})
    last = reports(dict(offset=first["next"]))
    assert len(first["items"]) == 50 and len(last["items"]) == 1 and last["next"] is None
    assert {r["entity_id"] for r in first["items"] + last["items"]} == set(map(str, range(51)))
    with pytest.raises(Refusal, match="cannot be verified"):
        reports(dict(identity=first["items"][0]))
    with pytest.raises(Refusal, match="unavailable"):
        reports(dict(identity=dict(first["items"][0], entity_id="51")))
    assert db.read_bytes() == original


def test_context_uses_frozen_revision_and_exact_cutoff():
    import json
    from dynamis_science import researchstore
    from dynamis_science.lab.studio.archive import frozen_context

    state = dict(study_id="A", plan=dict(parameters=dict(cutoff=2**58+1)),
                 data_revision=dict(id="revision-a", number=3),
                 cohort=dict(id="cohort-a", version=2))
    scope = frozen_context(state, researchstore)
    assert scope["Cutoff"] == str(2**58+1)
    assert json.loads(scope["Study"]) == {"id": "A"}
    assert json.loads(scope["Cohort"]) == state["cohort"]
    assert json.loads(scope["Data revision"]) == state["data_revision"]
    assert scope["Protocols"] is None and scope["Snapshot"] is None
