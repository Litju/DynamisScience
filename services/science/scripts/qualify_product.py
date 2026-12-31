"""RES-1103. Execute only through the shared QA guard, retaining negative outcomes."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts import qa_run as qa

ROOT = qa.REPOSITORY_ROOT
SERVICE = qa.SERVICE_ROOT
STATS = "19165190ab1e7869e774bd381e280487542a6413"
WHEEL = "87471874812ba87ee2cb0c7a0569a9c1674e1aa3f04248d54136666ddd134c55"
ARMS = {
    "general": "binary count conditions skewed studies",
    "capacity": "squad one_person three_efforts not_maximal",
    "inference": "series_0 series_4 series_7 calibration missing spread blocked factorial",
    "gaps": "lift work heart heart_lost precision holes still_0 still_4 still_7 still_trend jump control_clean control_hidden",
    "multimodal": "curve curves_equal fusion fusion_triple device",
    "planning": "exact fidelity moving_together knowing",
    "learned": "nominal triple saturating fatigue no_effect",
}
STDOUT = "research extensions grid carryover res1083".split()
FOLDERS = "cohort forecast_origins nn_boundary recovery_speed saturation sequential slopes".split()
LEGACY = ["individual", "squads", "below", "workers", "search", "independent",
          *(f"models{i}" for i in range(3)), *(f"joint{i}" for i in range(10))]
STUDIES = [*ARMS, *STDOUT, *FOLDERS, *LEGACY]
PROFILES = ("preflight", "affected", "regression", "numerical", "scientific", "studio", "candidate", "report")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def identity():
    if qa._git("status", "--porcelain") or qa._git("rev-parse", "HEAD:packages/dynamis-stats") != STATS:
        raise qa.QaRunError("Dirty source or wrong DynamisStats provider")
    return dict(commit=qa._git("rev-parse", "HEAD"), tree=qa._git("rev-parse", "HEAD^{tree}"),
                data=qa._git("rev-parse", "HEAD:data"), stats=STATS, lock=digest(SERVICE/"uv.lock"),
                protocols={p.name: digest(p) for p in sorted((ROOT/"docs/lab").glob("*protocol*.md"))},
                python=sys.version, runner=os.getenv("ImageVersion", "local"))


def plan(profile, study=None):
    if study and (profile != "scientific" or study not in STUDIES):
        raise ValueError("Invalid study selection")
    py = [sys.executable, "-B", "-m"]
    steps = {"Q0-wheel": [sys.executable, "-B", "../../packages/dynamis-stats/build_offline.py", "@out/wheel"]}
    if profile in ("affected", "regression"):
        selected = ["tests/test_qa_cleanup.py", "tests/test_b0.py"] if profile == "affected" else ["tests"]
        if profile == "regression":
            steps["Q1-fixtures"] = [*py, "dynamis_science.generate"]
        steps["Q1-python"] = [*py, "pytest", *selected, "--junitxml=@out/results.xml",
                              "--basetemp=@out/pytest", "-o", "cache_dir=@out/cache"]
        if profile == "regression":
            steps["Q1-node"] = ["node", "--test", *[str(p.relative_to(SERVICE)) for p in sorted((SERVICE/"tests").glob("*.cjs"))]]
    if profile == "numerical":
        steps["Q2-contrasts"] = [*py, "scripts.contrast_reference.check"]
        steps["Q2-analytical"] = [*py, "pytest", "tests/test_slopes_reference.py", "tests/test_split_reference.py",
                                  "--junitxml=@out/results.xml", "--basetemp=@out/pytest", "-o", "cache_dir=@out/cache"]
    if profile == "scientific":
        for name in [study] if study else STUDIES:
            if name in LEGACY:
                steps.update(legacy_steps(py, name))
                continue
            module = [*py, "scripts.qualify_" + name]
            if name in ARMS:
                for arm in ARMS[name].split():
                    args = [] if name == "general" else ["0"]
                    steps[f"Q3-{name}-{arm}"] = [*module, arm, "confirm", *args, "100" if name == "learned" else "2000"]
            else:
                args = ["@out/" + name] if name in FOLDERS else []
                steps["Q3-" + name] = [*module, *args, *(["--confirmation"] if name == "saturation" else [])]
    if profile in ("studio", "candidate"):
        steps["Q4-Q5-installed"] = ["pwsh", "-NoProfile", "-File", "scripts/rehearse_candidate.ps1"]
    return steps


def legacy_steps(py, name):
    prefix = "dynamis_science.lab.qualify"
    key = "Q3-" + name
    if name in ("individual", "squads", "workers"):
        suffix, args = {"individual": ("", ["40"]), "squads": ("", ["20", "squads"]),
                        "workers": ("_workers", ["100"])}[name]
        return {key: [*py, prefix + suffix, "@out/" + name + ".json", *args]}
    if name == "below":
        return {key + "-develop": [*py, prefix + "_below", "develop", "@out/develop.json", "6"],
                key + "-holdout": [*py, prefix + "_below", "holdout", "@out/holdout.json", "14", "@out/develop.json"]}
    group = name.rstrip("0123456789")
    first = int(name[len(group):] or 0) * 3
    parts = {"models": 9, "joint": 30, "search": 3, "independent": 3}[group]
    module = "search" if group == "independent" else group
    return {f"{key}-{i}": [*py, prefix + "_" + module, "@out/" + group + ".json",
                            "--parts", str(parts), "--part", str(i),
                            *(["--holdout"] if group == "independent" else [])]
            for i in range(first, first + 3)}


def arm_results(name, data):
    """Use registered denominators. Signed forecast gains are not Bernoulli outcomes."""
    if name == "general":
        return data
    if not data["rows"]:
        return dict(n=data["count"], refused=data["refused"], estimable=False)
    if name != "learned":
        from scripts.qualify_inference import summary
        return summary([data])
    from statistics import mean
    rows = data["rows"]
    return dict(n=data["count"], refused=data["refused"], evaluated=len(rows),
                means_among_evaluated={k: mean(float(row[k]) for row in rows) for k in rows[0]})


def test_ids(path):
    tests = ET.parse(path).findall(".//testcase")
    if not tests or any(any(t.find(tag) is not None for tag in ("skipped", "failure", "error")) for t in tests):
        raise ValueError("Absent, skipped or failed tests")
    return [t.attrib["classname"] + "." + t.attrib["name"] for t in tests]


def execute(profile, study):
    from dynamis_science.lab import engines

    scratch = Path(os.environ["DYNAMISSCIENCE_QA_RUN_ROOT"])
    marker = qa.read_marker(scratch)
    if (marker["run_id"] != os.environ["DYNAMISSCIENCE_QA_RUN_ID"] or marker["state"] != "RUNNING"
            or Path(marker["repository"]) != ROOT or not qa.pid_is_alive(marker["owner_pid"])):
        raise qa.QaRunError("Wrong run root")
    out = scratch / "evidence"
    out.mkdir()
    (out/"wheel").mkdir()
    if study in LEGACY:
        (out/f"{study}-source.json").write_text(json.dumps(dict(
            commit=qa._git("rev-parse", "HEAD"), tree=qa._git("rev-parse", "HEAD^{tree}"),
            study=study)), encoding="utf8")
    os.environ["DYNAMISSCIENCE_FIXTURE_DIR"] = str(scratch/"fixtures")
    receipt = dict(source=identity(), issue=os.environ["DYNAMISSCIENCE_QA_ISSUE_ID"],
                   profile=profile, study=study, steps={}, status="incomplete",
                   input_copy=marker.get("source_copy"),
                   assurance="private regression" if marker.get("source_copy") else "automated synthetic only",
                   restrictions=[
                       "No empirical, prospective or human acceptance inferred",
                       "Below-usual probability withdrawn. Preserve negative and stress arms",
                       "Historical learned model scores conditional on realized doses"])
    try:
        receipt["workers"] = {k: dict(version=r.version, sha256=digest(r.path))
                              for k in ("julia", "r") for r in [engines.find(k)]}
        receipt["node"] = subprocess.check_output(["node", "--version"], text=True).strip()
        for key, raw in plan(profile, study).items():
            command = [s.replace("@out", str(out)) for s in raw]
            start = time.monotonic()
            log = out / (key + ".log")
            with log.open("xb") as f:
                with (out / (key + ".stderr")).open("xb") as errors:
                    result = subprocess.run(command, stdout=f, stderr=errors)
            step = receipt["steps"][key] = dict(command=raw, code=result.returncode, seconds=time.monotonic()-start)
            if result.returncode:
                for path in (log, out / (key + ".stderr")):
                    with path.open("rb") as stream:
                        stream.seek(max(0, path.stat().st_size - 2400))
                        print(stream.read().decode("utf8", errors="replace"), flush=True)
                if key.startswith("Q3-"):
                    continue
                raise RuntimeError(f"{key} failed")
            if key == "Q0-wheel":
                wheels = list((out/"wheel").glob("*.whl"))
                if len(wheels) != 1 or digest(wheels[0]) != WHEEL:
                    raise ValueError("Offline wheel drift")
                step["sha256"] = WHEEL
            if "pytest" in raw:
                step["tests"] = test_ids(out/"results.xml")
            if key == "Q1-node" and not re.search(r"skipped 0\b", log.read_text(encoding="utf8")):
                raise ValueError("Unverified Node skips")
            if key.startswith("Q3-") and key.split("-")[1] in ARMS:
                data = json.loads(log.read_text(encoding="utf8"))
                if data["mechanism"] != raw[4] or data["phase"] != "confirm":
                    raise ValueError("Wrong arm")
                n = int(raw[-1])
                if key.startswith("Q3-general-"):
                    counts = [v["n"] for v in data.values() if isinstance(v, dict) and "n" in v]
                    if not counts or max(counts) != n:
                        raise ValueError("Wrong denominator")
                elif data["start"] or data["count"] != n or len(data["rows"]) + data["refused"] != n:
                    raise ValueError("Missing simulations")
                step.update(n=n, refused=data["refused"], outcomes=arm_results(key.split("-")[1], data))
                json.dumps(step, allow_nan=False)
            if "--part" in raw:
                part = raw[raw.index("--part") + 1]
                target = Path(command[command.index("--parts") - 1])
                ext = "json" if target.stem == "joint" else "jsonl"
                if not target.with_suffix(f".part{part}.{ext}").stat().st_size:
                    raise ValueError("Missing shard")
            elif key.startswith("Q3-") and key.split("-")[1] in LEGACY:
                target = next(Path(c) for c in command if c.endswith(".json"))
                if not read_json(target):
                    raise ValueError("Missing study report")
            elif key.startswith("Q3-") and not log.stat().st_size and not list((out/key[3:]).glob("*")):
                raise ValueError("Missing study output")
            if key.startswith("Q4"):
                for name in ("rehearsal.json", "upgrade.json", "windows.cdx.json", "review-parity.json", "build-hashes.json"):
                    if not json.loads((scratch/name).read_text(encoding="utf-8-sig")):
                        raise ValueError("Missing installed evidence " + name)
                    step[name] = digest(scratch/name)
        if identity() != receipt["source"] or any(s["code"] for s in receipt["steps"].values()):
            raise RuntimeError("Source drift or unsuccessful study")
        receipt["status"] = "executed"
    finally:
        receipt["artifacts"] = {p.relative_to(out).as_posix(): digest(p) for p in out.rglob("*")
                                if p.is_file() and p.relative_to(out).parts[0] not in {"pytest", "cache", "wheel"}}
        (out/"receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("--issue", required=True)
    parser.add_argument("--study", choices=STUDIES)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--hosted", action="store_true")
    parser.add_argument("--copy-source", action="store_true", help="Authorized local regression on a disposable copy")
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--junit", type=Path)
    sources.add_argument("--studies", type=Path)
    sources.add_argument("--evidence", type=Path, help="Directory of downloaded artifacts, one folder per artifact")
    args = parser.parse_args()
    if not re.fullmatch(r"RES-[1-9][0-9]*", args.issue):
        parser.error("Expected Linear issue")
    if args.copy_source and (args.hosted or args.profile != "regression"):
        parser.error("Only an authorized local regression may copy research sources")
    if args.profile == "report":
        if args.dry_run:
            print(json.dumps(dict(studies=STUDIES, requires=["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"])))
            return 0
        if args.junit:
            return shard(args.junit)
        if args.studies:
            return reconcile(args.issue, args.studies)
        return report(args.issue, args.evidence)
    steps = plan(args.profile, args.study)
    if args.dry_run:
        print(json.dumps(steps, indent=2))
        return 0
    if args.profile in ("studio", "candidate") and not args.hosted:
        parser.error("Installed rehearsal requires isolated hosted Windows")
    options = ["run", "--issue", args.issue, "--memory-mib",
               "6144" if args.profile in ("studio", "candidate") else "4096"]
    if args.copy_source:
        options += ["--copy-source"]
    if args.hosted:
        options += ["--hosted", "--scratch-parent", str(Path(os.environ["RUNNER_TEMP"])/"ds-rehearsal"),
                    "--min-free-mib", "4096"]
    budget = "16384" if args.copy_source else "8192" if args.profile in ("studio", "candidate") else "2048"
    options += ["--max-scratch-mib", budget,
                "--timeout-seconds", "8400", "--", sys.executable, "-B", "-c",
                f"from scripts.qualify_product import execute; execute({args.profile!r}, {args.study!r})"]
    return qa.run_command(qa.build_parser().parse_args(options))


PRIVATE_CASES = {
    "test_real_mendeley_movesmart_runs_evidence_waveforms_and_exports": "Verified private Mendeley and MoveSmart snapshots are not available",
    "test_raw_archive_r_pipeline_reproduces_reliability_and_trial_selection": "R and the extracted MoveSmart archive are required",
    "test_raw_source_r_pipeline_reproduces_mixedlm_fit_and_residuals": "R and the Mendeley source workbook are required",
}


def native_result(path, hosted):
    tests = ET.parse(path).findall(".//testcase")
    if not tests:
        raise ValueError("No regression evidence")
    omissions = []
    for test in tests:
        name = test.attrib["name"]
        if test.find("failure") is not None or test.find("error") is not None:
            raise ValueError(name)
        skip = test.find("skipped")
        if skip is not None:
            if (not hosted or name not in PRIVATE_CASES
                    or not test.attrib["classname"].endswith("test_service")
                    or skip.attrib.get("message") != PRIVATE_CASES[name]):
                raise ValueError("Unexpected skip: " + name)
            omissions.append(name)
    if len(omissions) >= len(tests):
        raise ValueError("Entire shard skipped")
    ids = [t.attrib["classname"] + "." + t.attrib["name"] for t in tests]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate JUnit cases")
    return dict(commit=qa._git("rev-parse", "HEAD"), tree=qa._git("rev-parse", "HEAD^{tree}"),
                lock=digest(SERVICE/"uv.lock"), tests=ids, sha256=digest(path),
                passed=len(tests)-len(omissions), private_pending=omissions)


def shard(path):
    result = native_result(path, os.getenv("RUNNER_ENVIRONMENT") == "github-hosted")
    path.with_suffix(".json").write_text(json.dumps(result), encoding="utf8")
    print(json.dumps({k: v for k, v in result.items() if k != "tests"}))
    return 0


def check_receipt(folder, issue, selection, expected):
    r = json.loads((folder/"receipt.json").read_text(encoding="utf8"))
    budget = json.loads((folder/"resources.json").read_text(encoding="utf-8-sig"))
    if r["issue"] != issue or r.get("input_copy"):
        raise ValueError("Wrong issue or source copy")
    for key in ("commit", "tree", "data", "stats", "lock", "protocols", "python"):
        if r["source"][key] != expected[key]:
            raise ValueError("Stale " + key)
    if budget["stop_reason"]:
        raise ValueError("Guard stop: " + str(budget["stop_reason"]))
    if not budget["job_peak_mib"] or budget["job_peak_mib"] > budget["limits"]["memory_mib"]:
        raise ValueError("Missing or excessive job memory measurement")
    if {k: v["version"] for k, v in r["workers"].items()} != {"r": "4.6.2", "julia": "1.13.5"}:
        raise ValueError("Unexpected workers")
    if r["node"] != "v22.22.2" or r["steps"]["Q0-wheel"]["sha256"] != WHEEL:
        raise ValueError("Dependency drift")
    profile, study = ("scientific", selection) if selection in STUDIES else (selection, None)
    required = plan(profile, study)
    if (r["profile"], r["study"]) != (profile, study) or set(required) != set(r["steps"]):
        raise ValueError("Wrong selection")
    for key, command in required.items():
        step = r["steps"][key]
        if (step["command"][1:] != command[1:]
                or key + ".log" not in r["artifacts"] or ("pytest" in command and not step.get("tests"))):
            raise ValueError("Missing or failed step " + key)
        if "pytest" in command and ("results.xml" not in r["artifacts"] or
                                    test_ids(folder/"results.xml") != step["tests"]):
            raise ValueError("Test inventory differs from JUnit")
    if study in FOLDERS and not any(k.startswith(study + "/") for k in r["artifacts"]):
        raise ValueError("Study outputs missing")
    if study in ARMS:
        for key, command in required.items():
            if key.startswith("Q3-") and r["steps"][key].get("n") != int(command[-1]):
                raise ValueError("Missing denominator")
            if key.startswith("Q3-"):
                arm = read_json(folder/(key + ".log"))
                if arm_results(study, arm) != r["steps"][key]["outcomes"]:
                    raise ValueError("Outcome differs from raw study")
    for name, sha in r["artifacts"].items():
        path = (folder/name).resolve()
        if not path.is_relative_to(folder.resolve()) or digest(path) != sha:
            raise ValueError("Artifact mismatch")
    failed = [k for k, step in r["steps"].items() if step["code"] != 0]
    if failed:
        raise ValueError("Nonzero step exit: " + ", ".join(failed))
    if budget["exit_code"] != 0 or r["status"] != "executed":
        raise ValueError("Incomplete execution")
    return digest(folder/"receipt.json")


def retained_summaries(folder, key, source):
    """Retain negative screens even when a study exits nonzero. Never promote them to a pass."""
    r = read_json(folder/"receipt.json")
    if (r["source"]["commit"], r["source"]["tree"], r["study"]) != (source["commit"], source["tree"], key):
        raise ValueError("Stale study record")
    files = {"slopes": ["slopes/summary.json"],
             "sequential": ["sequential/800/summary.json", "sequential/1600/summary.json"],
             "extensions": ["Q3-extensions.log"], "res1083": ["Q3-res1083.log"],
             "recovery_speed": ["recovery_speed/summary.json"]}[key]
    result = {}
    for name in files:
        if digest(folder/name) != r["artifacts"][name]:
            raise ValueError("Damaged study summary")
        data = read_json(folder/name)
        result[name] = data["summary"] if name.endswith(".log") else data
    return result


def reconcile(issue, root):
    from scripts.combine_studies import GROUPS, combine
    source = identity()
    verified, failures, outcomes = {}, {}, {}
    for key in ["affected", "numerical", *STUDIES]:
        try:
            folder = root/("synthetic-" + key)
            if key in ("slopes", "sequential", "extensions", "res1083", "recovery_speed"):
                outcomes[key] = retained_summaries(folder, key, source)
            verified[key] = check_receipt(folder, issue, key, source)
            if key in ARMS:
                outcomes[key] = {k: v["outcomes"] for k, v in read_json(folder/"receipt.json")["steps"].items()
                                 if k.startswith("Q3-")}
        except (KeyError, OSError, ValueError, TypeError, ET.ParseError) as exc:
            failures[key] = str(exc)
    for group in GROUPS:
        try:
            combine(root, group, source["commit"], source["tree"])
        except (KeyError, OSError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
            failures["join-" + group] = str(exc)
    joined = {k: digest(root/(k+".json")) for k in GROUPS if (root/(k+".json")).is_file()}
    summary = dict(source=source, verified=verified, failures=failures, joined=joined, outcomes=outcomes,
                   scientific_acceptance="pending protocol review", below_usual="withdrawn")
    (root/"reconciliation.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    print(json.dumps(failures))
    return int(bool(failures))


def report(issue, evidence):
    """Verify downloaded artifacts. Automated receipts cannot grant human approval."""
    source = identity()
    gates = {}
    missing = []
    report = dict(issue=issue, source=source, decision="HOLD", gates=gates, blockers=missing)
    if evidence is None:
        missing.append("Provide --evidence with named workflow artifacts")
        print(json.dumps(report, indent=2))
        return 1
    for gate, verify in [
        ("Q1", lambda: verify_native(evidence)),
        ("Q2", lambda: check_receipt(evidence/"synthetic-numerical", issue, "numerical", source)),
        ("Q3", lambda: verify_studies(evidence, issue, source)),
        ("Q4-Q5", lambda: verify_install(evidence/"windows-synthetic-receipt", issue, source)),
    ]:
        try:
            gates[gate] = verify()
        except (OSError, KeyError, TypeError, ValueError, AssertionError, ET.ParseError) as exc:
            missing.append(f"{gate}: {exc}")
    gates["Q0"] = dict(source=source["commit"], stats=source["stats"], expected_wheel=WHEEL,
                       wheel_verified="Q2" in gates)
    try:
        summary = read_json(evidence/"study-summary"/"reconciliation.json")
        if summary["source"]["commit"] == source["commit"]:
            report["study_failures"] = summary["failures"]
            report["study_observations_pending_review"] = summary["outcomes"]
    except (KeyError, ValueError, TypeError, OSError):
        missing.append("Missing or incomplete study reconciliation")
    if gates.get("Q1", {}).get("private_pending"):
        missing.append("Private snapshot cases require separate exact-source receipts")
    if gates.get("Q4-Q5", {}).get("partial"):
        missing.append("Installed journeys have open observations")
    gates["Q6"] = "Independent human engineering and scientific review and owner walkthrough pending"
    missing.extend(["Review all stress failures and register restrictions", gates["Q6"],
                    "Confirm exact PR approvals and owner authority before integration"])
    print(json.dumps(report, indent=2))
    return 1


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def verify_native(root):
    seen, omitted, hashes = set(), [], []
    for i in range(5):
        xml = root/f"scientific-regression-results-{i}"/"scientific-results.xml"
        result = native_result(xml, True)
        if result != read_json(xml.with_suffix(".json")) or seen.intersection(result["tests"]):
            raise ValueError("Stale or duplicated regression cases")
        seen.update(result["tests"])
        omitted.extend(result["private_pending"])
        hashes.append(result["sha256"])
    modules = {name.split(".")[1] for name in seen if name.startswith("tests.")}
    absent = {p.stem for p in (SERVICE/"tests").glob("test_*.py")} - modules
    if absent:
        raise ValueError("Missing test modules " + str(sorted(absent)))
    for file in (SERVICE/"tests").glob("*.cjs"):
        if f"tests.test_lab_studio.test_the_pages_pass_their_own_checks[{file.stem}]" not in seen:
            raise ValueError("Missing JavaScript suite " + file.name)
    return dict(passed=len(seen)-len(omitted), private_pending=omitted, junit=hashes)


def verify_studies(root, issue, source):
    summary = read_json(root/"study-summary"/"reconciliation.json")
    if summary["failures"] or summary["source"]["commit"] != source["commit"]:
        raise ValueError("Incomplete study join")
    verified = {name: check_receipt(root/("synthetic-" + name), issue, name, source)
                for name in ["affected", "numerical", *STUDIES]}
    if verified != summary["verified"]:
        raise ValueError("Study manifest differs from receipts")
    for name in ("joint", "models", "search", "independent"):
        path = root/"study-summary"/(name + ".json")
        if digest(path) != summary["joined"][name] or read_json(path)["commit"] != source["commit"]:
            raise ValueError("Unverified joined study " + name)
    return dict(verified=verified, restrictions="Review each protocol. Below-usual withdrawn")


def verify_build(result, build, sbom):
    for key in ("source", "tree", "installer_sha256", "executable_sha256"):
        if result[key].lower() != build[key].lower():
            raise ValueError("Build mismatch " + key)
    if (result["inventory_sha256"].lower() != sbom or
            not all(re.fullmatch("[0-9a-fA-F]{64}", build[k]) for k in ("installer_sha256", "executable_sha256"))):
        raise ValueError("Binary or SBOM mismatch")


def verify_phases(result, upgrade):
    initial = ["clean-install", "cold", "warm", "research-recovery", "lab-recovery", "same-version-repair",
               "restore-after-repair", "uninstall"]
    expected = initial + ["baseline", "baseline-reopen", "upgrade", "upgrade-reopen",
                          "rollback", "rollback-reopen", "rollback-uninstall"]
    if [s["step"] for s in result["steps"]] != initial or [s["step"] for s in upgrade["steps"]] != expected:
        raise ValueError("Missing or reordered recovery phase")


def verify_install(root, issue, source):
    paths = list(root.rglob("rehearsal.json"))
    if len(paths) != 1:
        raise ValueError("Expected a single installed rehearsal")
    folder = paths[0].parent
    result = read_json(paths[0])
    receipt = read_json(folder/"evidence"/"receipt.json")
    budget = read_json(root/"resources.json")
    fields = ("commit", "tree", "data", "stats", "lock", "protocols", "python")
    if (any(receipt["source"][k] != source[k] for k in fields) or receipt.get("input_copy")
            or budget["stop_reason"] or not budget["job_peak_mib"] or not budget["limits"]["hosted"]
            or budget["job_peak_mib"] > budget["limits"]["memory_mib"]
            or receipt["status"] != "executed" or receipt["issue"] != issue
            or receipt["profile"] != "candidate" or budget["exit_code"] != 0
            or receipt["source"]["commit"] != source["commit"] or result["source"] != source["commit"]
            or result["tree"] != source["tree"] or receipt["steps"]["Q0-wheel"]["sha256"] != WHEEL):
        raise ValueError("Stale or failed install")
    step = receipt["steps"]["Q4-Q5-installed"]
    for name in ("rehearsal.json", "upgrade.json", "windows.cdx.json", "review-parity.json", "build-hashes.json"):
        if step["code"] or step[name] != digest(folder/name):
            raise ValueError("Invalid installed evidence " + name)
    upgrade = read_json(folder/"upgrade.json")
    verify_build(result, read_json(folder/"build-hashes.json"), step["windows.cdx.json"])
    verify_phases(result, upgrade)
    hashes = upgrade["logical_hashes"]
    if (len(hashes) != 3 or not hashes[0] or len(set(hashes)) != 1
            or upgrade["source"] != source["commit"]):
        raise ValueError("Missing phase or inconsistent restoration")
    studio = result["studio"]
    journeys = studio["journeys"]
    from scripts.walk_installed_studio import journey_receipts
    register = read_json(ROOT/"docs/lab/b0-register.json")
    methods = {m["id"] for m in register["methods"]}
    aliases = {"log ratio": "bayesian_persons_log", "shared level": "bayesian_persons_shared"}
    variants = {aliases.get(m["option"], m["method"]): m["method"] for m in register["variants"]}
    if (not __debug__ or set(studio["registry"]) != methods or set(studio["variants"]) != set(variants)
            or any(v["method"] != k for k, v in studio["registry"].items())
            or any(v["method"] != variants[k] for k, v in studio["variants"].items())
            or journeys != journey_receipts(studio)
            or not all(studio[key] for case in journeys.values() for key in case["observations"])):
        raise ValueError("Studio coverage mismatch")
    cases = [*studio["registry"].values(), *studio["variants"].values()]
    if not all(c["form_recalculation_matches"] and c["cli_review_matches"] and c["unknown_option_refused"]
               and c["display"]["keyboard_return"] and all(re.fullmatch("[0-9a-f]{64}", c[key])
                   for key in ("export_sha256", "result_file_sha256")) for c in cases):
        raise ValueError("Incomplete installed parity")
    return dict(installer=result["installer_sha256"], executable=result["executable_sha256"],
                sbom=step["windows.cdx.json"], restored=hashes[0], limitations=result["limits"],
                partial={k: v["remaining"] for k, v in journeys.items() if v["status"] != "complete"})


if __name__ == "__main__":
    raise SystemExit(main())
