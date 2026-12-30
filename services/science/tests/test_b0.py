"""Only manufactured files and owned child processes. No private data in failure tests."""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import qa_run as qa, qualify_product as product
from dynamis_science import qa_cleanup


def test_registered_plans():
    files = {p.stem.removeprefix("qualify_") for p in (qa.SERVICE_ROOT/"scripts").glob("qualify_*.py")}
    assert files == set(product.STUDIES) - set(product.LEGACY) | {"product"}
    assert len(product.STUDIES) == len(set(product.STUDIES))
    for study in product.STUDIES:
        steps = product.plan("scientific", study)
        assert any(k.startswith("Q3-") for k in steps)
        for command in steps.values():
            if "-m" in command:
                assert (qa.SERVICE_ROOT / (command[3].replace(".", "/") + ".py")).is_file()
    with pytest.raises(ValueError):
        product.plan("scientific", "missing")


def test_governance_and_register():
    root = qa.REPOSITORY_ROOT
    skills = list((root/".agents/skills").glob("*/SKILL.md"))
    assert len(skills) == 10
    for skill in skills:
        name = skill.parent.name
        assert f"name: {name}" in skill.read_text(encoding="utf8")
        assert skill.relative_to(root).as_posix() in (root/".claude/skills"/name/"SKILL.md").read_text()
    registry = json.loads((root/"docs/lab/b0-register.json").read_text(encoding="utf8"))
    for key, count in dict(issues=58, methods=57, variants=13, operations=41, interactions=179,
                           journeys=8, workspaces=9).items():
        assert len(registry[key]) == count
    assert len({row["id"] for row in registry["issues"]}) == 58


@pytest.mark.parametrize("xml", ["<testsuite/>", "<testsuite><testcase><skipped/></testcase></testsuite>",
                                 "<testsuite><testcase><failure/></testcase></testsuite>"])
def test_missing_evidence(tmp_path, xml):
    path = tmp_path/"results.xml"
    path.write_text(xml)
    with pytest.raises(ValueError):
        product.test_ids(path)


def test_scratch_cannot_be_redirected():
    with pytest.raises(qa.QaRunError):
        qa._command_with_pytest_scratch(["pytest", "--basetemp=elsewhere"], Path("owned"))


def test_reserve_before_spawn(monkeypatch):
    args = SimpleNamespace(hosted=False, min_free_mib=20480, scratch_parent="D:/owned/scratch")
    free = {"C:/": 14*qa.GIB, "D": 21*qa.GIB}
    monkeypatch.setattr(qa.shutil, "disk_usage", lambda path: SimpleNamespace(free=free.get(path, free["D"])))
    with pytest.raises(qa.QaRunError, match="C:"):
        qa.check_disk(args)
    free["C:/"] = 15*qa.GIB
    with pytest.raises(qa.QaRunError, match="Scratch"):
        qa.check_disk(args, 2*qa.GIB)
    qa.check_disk(args, qa.GIB)


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object")
def test_wrong_checkout_before_child(monkeypatch, tmp_path):
    monkeypatch.setattr(qa, "REPOSITORY_ROOT", tmp_path)
    monkeypatch.setattr(qa.subprocess, "Popen", lambda *a, **kw: pytest.fail("spawned"))
    args = qa.build_parser().parse_args(["run", "--issue", "RES-1103", "--dataset-root",
                                         str(qa.DEFAULT_DATASET_ROOT), "--", "unused"])
    with pytest.raises(qa.QaRunError, match="Wrong checkout"):
        qa.run_command(args)


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object")
@pytest.mark.parametrize("mode", ["ok", "source", "protected", "timeout", "cancel", "concurrent"])
def test_owned_job(monkeypatch, tmp_path, mode):
    dataset = tmp_path/"synthetic"
    dataset.mkdir()
    target = dataset/"observation"
    target.write_text("old")
    scratch = tmp_path/"scratch"
    owner = tmp_path/"mock-source"
    owner.write_text("before")
    monkeypatch.setattr(qa, "preflight", lambda _: scratch)
    monkeypatch.setattr(qa, "check_disk", lambda *a: None)
    monkeypatch.setattr(qa, "_source_state", lambda: dict(head="mock", content=owner.read_text()))
    code = "print(1)"
    if mode in ("protected", "source"):
        code = f"from pathlib import Path; Path({str(target if mode == 'protected' else owner)!r}).write_text('new')"
    if mode in ("timeout", "cancel"):
        code = "import time,subprocess,sys; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); print(p.pid,flush=True); time.sleep(60)"
    args = qa.build_parser().parse_args(["run", "--issue", "RES-1103", "--scratch-parent", str(scratch),
        "--dataset-root", str(dataset), "--max-scratch-mib", "5", "--min-free-mib", "1",
        "--timeout-seconds", "2" if mode == "timeout" else "20", "--", sys.executable, "-c", code])
    args.hosted = True
    monkeypatch.setattr(qa, "_worktree_snapshot", lambda: [])
    if mode == "cancel":
        def stop(_):
            raise KeyboardInterrupt
        monkeypatch.setattr(qa.time, "sleep", stop)
    if mode == "concurrent":
        scratch.mkdir()
        with (scratch/"dynamis-heavy.lock").open("a+b") as handle:
            assert qa._try_lock(handle)
            with pytest.raises(qa.QaRunError, match="Another"):
                qa.run_command(args)
        return
    status = qa.run_command(args)
    root, = scratch.glob(qa.RUN_PREFIX + "*")
    marker = qa.read_marker(root)
    assert marker["state"] == "AWAITING_LINEAR_RECORD"
    assert bool(status) == (mode != "ok")
    assert status == marker["exit_code"]
    assert marker["log_sha256"] == product.digest(root/"run.log")
    assert not qa_cleanup.pid_is_alive(marker["child_pid"])
    if mode == "timeout":
        assert not qa_cleanup.pid_is_alive(int((root/"run.log").read_text().strip()))
    assert not qa.stale_run_roots(scratch, older_than_seconds=0)
