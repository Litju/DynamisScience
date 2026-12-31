"""Only manufactured files and owned child processes. No private data in failure tests."""
import ast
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
    for key in ("issues", "methods", "operations"):
        assert len({row["id"] for row in registry[key]}) == len(registry[key])
    current = {line.split("\t")[1]: line.split()[2] for line in
               subprocess.check_output(["git", "ls-tree", "-r", "HEAD"], cwd=root, encoding="utf8").splitlines()}
    for path, blob in registry["blobs"].items():
        assert current[path] == blob, "Reconcile register against " + path
    for row in registry["methods"]:
        module = ast.parse((root/row["path"]).read_text(encoding="utf8"))
        names = {f.name: f.lineno for f in module.body if hasattr(f, "name")}
        assert names[row["request"]] == row["classLine"]
        assert names[row["provider"].split(".")[-1]] == row["handlerLine"]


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


def test_unexpected_hosted_skips_and_duplicate_cases(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "_git", lambda *args: "fixture")
    path = tmp_path / "results.xml"
    case = '<testcase classname="tests.test_service" name="pass"/>'
    skipped = '<testcase classname="tests.test_service" name="unapproved"><skipped/></testcase>'
    path.write_text(f"<testsuite>{case}{skipped}</testsuite>")
    with pytest.raises(ValueError, match="Unexpected"):
        product.native_result(path, True)
    path.write_text(f"<testsuite>{case}{case}</testsuite>")
    with pytest.raises(ValueError, match="Duplicate"):
        product.native_result(path, True)


def test_report_missing_gates(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(product, "identity", lambda: dict(commit="source", stats=product.STATS))
    assert product.report("RES-1103", tmp_path) != 0
    result = json.loads(capsys.readouterr().out)
    assert result["decision"] == "HOLD" and not result["gates"]["Q0"]["wheel_verified"]
    assert all(any(b.startswith(k) for b in result["blockers"]) for k in ("Q1", "Q2", "Q3", "Q4-Q5"))


def test_receipt_requires_exact_junit_and_artifacts(tmp_path):
    xml = tmp_path/"results.xml"
    xml.write_text('<testsuite><testcase classname="suite" name="case"/></testsuite>')
    source = {k: "exact" for k in ("commit", "tree", "data", "stats", "lock", "protocols", "python")}
    commands = product.plan("affected")
    steps = {k: dict(command=v, code=0) for k, v in commands.items()}
    steps["Q0-wheel"]["sha256"] = product.WHEEL
    steps["Q1-python"]["tests"] = ["suite.case"]
    files = {"results.xml": product.digest(xml)}
    for key in commands:
        path = tmp_path/(key+".log")
        path.write_text("done")
        files[path.name] = product.digest(path)
    receipt = dict(issue="RES-1103", status="executed", source=source, steps=steps, artifacts=files,
                   profile="affected", study=None, node="v22.22.2",
                   workers=dict(r=dict(version="4.6.2"), julia=dict(version="1.13.5")))
    budget = dict(exit_code=0, stop_reason=None, job_peak_mib=32, limits=dict(memory_mib=512))
    resources = tmp_path/"resources.json"
    resources.write_text(json.dumps(budget))
    def check(expected):
        (tmp_path/"receipt.json").write_text(json.dumps(receipt))
        return product.check_receipt(tmp_path, "RES-1103", "affected", expected)
    assert check(source)
    resources.write_text(json.dumps(budget | dict(exit_code=1)))
    steps["Q1-python"]["code"] = 1
    with pytest.raises(ValueError, match="Nonzero step exit: Q1-python"):
        check(source)
    resources.write_text(json.dumps(budget | dict(exit_code=125, stop_reason="disk reserve")))
    with pytest.raises(ValueError, match="Guard stop: disk reserve"):
        check(source)
    steps["Q1-python"]["code"] = 0
    resources.write_text(json.dumps(budget))
    with pytest.raises(ValueError, match="Stale"):
        check(source | dict(commit="other"))
    steps["Q1-python"]["tests"] = ["suite.other"]
    with pytest.raises(ValueError, match="inventory"):
        check(source)
    steps["Q1-python"]["tests"] = ["suite.case"]
    (tmp_path/"Q1-python.log").write_text("edited")
    with pytest.raises(ValueError, match="Artifact"):
        check(source)
    del files["results.xml"]
    with pytest.raises(ValueError, match="inventory"):
        check(source)


def test_study_summaries_preserve_refusals_and_signed_gains():
    data = dict(mechanism="curve", phase="confirm", count=2, refused=1, rows=[dict(whole=True)])
    assert product.arm_results("multimodal", data)["whole"][0] == .5
    data["rows"] = [dict(gain_over_simple=-.2)]
    assert product.arm_results("learned", data)["means_among_evaluated"]["gain_over_simple"] == -.2
    data.update(rows=[], refused=2)
    assert not product.arm_results("learned", data)["estimable"]


def test_recovery_requires_reopen_order_and_matching_binaries():
    initial = "clean-install cold warm research-recovery lab-recovery same-version-repair restore-after-repair uninstall"
    migration = "baseline baseline-reopen upgrade upgrade-reopen rollback rollback-reopen rollback-uninstall"
    def record(seq):
        return dict(steps=[dict(step=k) for k in seq.split()])
    result = record(initial)
    steps = initial + " " + migration
    product.verify_phases(result, record(steps))
    for change in ("", "upgrade-reopen upgrade-reopen", "rollback"):
        with pytest.raises(ValueError, match="phase"):
            product.verify_phases(result, record(steps.replace("upgrade-reopen", change)))
    build = dict(source="head", tree="tree", installer_sha256="a"*64, executable_sha256="b"*64)
    installed = build | dict(inventory_sha256="C"*64)
    product.verify_build(installed, build, "c"*64)
    with pytest.raises(ValueError, match="SBOM"):
        product.verify_build(installed, build, "d"*64)
    for k in build:
        with pytest.raises(ValueError, match="mismatch"):
            product.verify_build(installed, build | {k:"e"*64}, "c"*64)


def test_failed_study_remains_inspectable_without_promotion(tmp_path):
    source = dict(commit="abc", tree="def")
    path = tmp_path/"slopes"/"summary.json"
    path.parent.mkdir()
    path.write_text('{"triple_noise":{"passed":false}}')
    receipt = dict(status="incomplete", source=source, study="slopes", artifacts={"slopes/summary.json":product.digest(path)})
    (tmp_path/"receipt.json").write_text(json.dumps(receipt))
    result = product.retained_summaries(tmp_path, "slopes", source)
    assert result["slopes/summary.json"]["triple_noise"]["passed"] is False
    with pytest.raises(ValueError, match="Stale"):
        product.retained_summaries(tmp_path, "slopes", source | dict(commit="other"))
    path.write_text("{}")
    with pytest.raises(ValueError, match="Damaged"):
        product.retained_summaries(tmp_path, "slopes", source)
