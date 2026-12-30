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


def test_ids(path):
    tests = ET.parse(path).findall(".//testcase")
    if not tests or any(any(t.find(tag) is not None for tag in ("skipped", "failure", "error")) for t in tests):
        raise ValueError("Absent, skipped or failed tests")
    return [t.attrib["classname"] + "." + t.attrib["name"] for t in tests]


def execute(profile, study):
    from dynamis_science.lab import engines

    scratch = Path(os.environ["DYNAMISSCIENCE_QA_RUN_ROOT"])
    if qa.read_marker(scratch)["run_id"] != os.environ["DYNAMISSCIENCE_QA_RUN_ID"]:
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
                   assurance="automated synthetic only", restrictions=[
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
                result = subprocess.run(command, stdout=f, stderr=subprocess.STDOUT)
            step = receipt["steps"][key] = dict(command=raw, code=result.returncode, seconds=time.monotonic()-start)
            if result.returncode:
                print(log.read_text(encoding="utf8", errors="replace")[-2400:], flush=True)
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
                step.update(n=n, refused=data["refused"])
            if "--part" in raw:
                part = raw[raw.index("--part") + 1]
                target = Path(command[command.index("--parts") - 1])
                ext = "json" if target.stem == "joint" else "jsonl"
                if not target.with_suffix(f".part{part}.{ext}").stat().st_size:
                    raise ValueError("Missing shard")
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
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--junit", type=Path)
    sources.add_argument("--studies", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"RES-[1-9][0-9]*", args.issue):
        parser.error("Expected Linear issue")
    if args.profile == "report":
        if args.dry_run:
            print(json.dumps(dict(studies=STUDIES, requires=["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"])))
            return 0
        if args.junit:
            return shard(args.junit)
        if args.studies:
            return reconcile(args.issue, args.studies)
        return report(args.issue)
    steps = plan(args.profile, args.study)
    if args.dry_run:
        print(json.dumps(steps, indent=2))
        return 0
    if args.profile in ("studio", "candidate") and not args.hosted:
        parser.error("Installed rehearsal requires isolated hosted Windows")
    options = ["run", "--issue", args.issue]
    if args.hosted:
        options += ["--hosted", "--scratch-parent", str(Path(os.environ["RUNNER_TEMP"])/"ds-rehearsal"),
                    "--min-free-mib", "4096"]
    options += ["--max-scratch-mib", "8192" if args.profile in ("studio", "candidate") else "2048",
                "--timeout-seconds", "8400", "--", sys.executable, "-B", "-c",
                f"from scripts.qualify_product import execute; execute({args.profile!r}, {args.study!r})"]
    return qa.run_command(qa.build_parser().parse_args(options))


PRIVATE_CASES = {
    "test_real_mendeley_movesmart_runs_evidence_waveforms_and_exports": "Verified private Mendeley and MoveSmart snapshots are not available",
    "test_raw_archive_r_pipeline_reproduces_reliability_and_trial_selection": "R and the extracted MoveSmart archive are required",
    "test_raw_source_r_pipeline_reproduces_mixedlm_fit_and_residuals": "R and the Mendeley source workbook are required",
}


def shard(path):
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
            if (os.getenv("RUNNER_ENVIRONMENT") != "github-hosted" or name not in PRIVATE_CASES
                    or not test.attrib["classname"].endswith("test_service")
                    or skip.attrib.get("message") != PRIVATE_CASES[name]):
                raise ValueError("Unexpected skip: " + name)
            omissions.append(name)
    if len(omissions) >= len(tests):
        raise ValueError("Entire shard skipped")
    print(json.dumps(dict(commit=qa._git("rev-parse", "HEAD"), tree=qa._git("rev-parse", "HEAD^{tree}"),
                          sha256=digest(path), passed=len(tests)-len(omissions), private_pending=omissions)))
    return 0


def check_receipt(folder, issue, selection, expected):
    r = json.loads((folder/"receipt.json").read_text(encoding="utf8"))
    budget = json.loads((folder/"resources.json").read_text(encoding="utf-8-sig"))
    if budget["exit_code"] != 0 or budget["stop_reason"] or not budget["job_peak_mib"]:
        raise ValueError("Resource failure")
    if r["issue"] != issue or r["status"] != "executed":
        raise ValueError("Incomplete evidence")
    for key in ("commit", "tree", "data", "stats", "lock", "protocols", "python"):
        if r["source"][key] != expected[key]:
            raise ValueError("Stale " + key)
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
        if (step["code"] != 0 or step["command"][1:] != command[1:]
                or key + ".log" not in r["artifacts"] or ("pytest" in command and not step.get("tests"))):
            raise ValueError("Missing or failed step " + key)
    if "results.xml" in r["artifacts"]:
        test_ids(folder/"results.xml")
    for name, sha in r["artifacts"].items():
        path = (folder/name).resolve()
        if not path.is_relative_to(folder.resolve()) or digest(path) != sha:
            raise ValueError("Artifact mismatch")
    return digest(folder/"receipt.json")


def reconcile(issue, root):
    from scripts.combine_studies import GROUPS, combine
    source = identity()
    verified, failures = {}, {}
    for key in ["affected", "numerical", *STUDIES]:
        try:
            verified[key] = check_receipt(root/("synthetic-" + key), issue, key, source)
        except (KeyError, OSError, ValueError, TypeError) as exc:
            failures[key] = str(exc)
    for group in GROUPS:
        try:
            combine(root, group, source["commit"], source["tree"])
        except (KeyError, OSError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
            failures["join-" + group] = str(exc)
    summary = dict(source=source, verified=verified, failures=failures,
                   scientific_acceptance="pending protocol review", below_usual="withdrawn")
    (root/"reconciliation.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    print(json.dumps(failures))
    return int(bool(failures))


def report(issue):
    """Record missing acceptance separately from successful command execution."""
    print(json.dumps(dict(issue=issue, source=identity(), decision="HOLD",
                          requires=["Q1-Q5 exact receipts and review of failures", "Q6 independent review",
                                    "RES-977 owner acceptance"]), indent=2))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
