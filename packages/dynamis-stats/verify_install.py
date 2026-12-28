"""Install the wheel offline in a new environment, exercise it, roll back and upgrade again.

Example: python verify_install.py <build directory> --previous <0.1.0 wheel> --output receipt.json
Add --wheelhouse <directory> to check the pinned inference runtime from local wheels too.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

CHECK = r"""
import json, sys, time, tracemalloc
from importlib.metadata import version
from pathlib import Path
start = time.perf_counter()
import dynamis_stats
from dynamis_stats import contracts, registry
import_seconds = time.perf_counter() - start
assert Path(dynamis_stats.__file__).is_relative_to(sys.prefix), dynamis_stats.__file__
assert version("dynamis-stats") == registry.REVISION
vectors = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
inference = sys.argv[2] == "inference"
checked = 0
for group in vectors.values():
    for case in group:
        result = contracts.evaluate(case["request"])
        if "expected" in case:
            assert result["status"] == case["expected"]["status"], case["name"]
            assert (result["refusal"] or {}).get("code") == (case["expected"]["refusal"] or {}).get("code"), case["name"]
        elif inference:
            assert result["status"] == "ok", (case["name"], result["refusal"])
        else:
            assert result["refusal"]["code"] == case["expected_code_without_inference"], case["name"]
        checked += 1
sample = [float(i % 977) for i in range(200_000)]
def cost(call):
    start = time.perf_counter(); call(); seconds = time.perf_counter() - start
    tracemalloc.start(); call(); peak = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
    return {"seconds": round(seconds, 4), "peak_bytes": peak}
from dynamis_stats import agreement, descriptive
ids = list(range(1000)); a = [float(i * 37 % 1009) for i in ids]; b = [v * 1.02 + i % 7 for i, v in enumerate(a)]
pairs = dict(pair_ids=ids, candidate_ids=ids, reference_unit="u", candidate_unit="u")
print(json.dumps({"revision": registry.REVISION, "catalogue_sha256": registry.REGISTRY.catalogue()["catalogue_sha256"],
    "vectors_checked": checked, "import_seconds": round(import_seconds, 4),
    "resources": {"describe, 200000 values": cost(lambda: descriptive.describe(sample)),
                  "trend, 1000 points": cost(lambda: descriptive.trend(ids, a)),
                  "Passing-Bablok, 1000 pairs": cost(lambda: agreement.passing_bablok(a, b, **pairs)),
                  "evaluate, 4 values": cost(lambda: contracts.evaluate(vectors["positive"][0]["request"]))}}))
"""
PREVIOUS = r"""
import json
from importlib.metadata import version
from dynamis_stats.registry import REGISTRY, REVISION
from dynamis_stats.descriptive import describe
assert version("dynamis-stats") == REVISION in ("0.1.0", "0.2.0", "0.3.0") and describe([1, 2, 2, 5])["variance"] == 3
print(json.dumps({"revision": REVISION, "catalogue_sha256": REGISTRY.catalogue()["catalogue_sha256"]}))
"""


def verify(release: Path, previous: Path | None, wheelhouse: Path | None) -> dict:
    receipt = json.loads((release / "build-receipt.json").read_text(encoding="utf-8"))
    wheel = release / receipt["wheel"]["name"]
    vectors = release / "fixtures" / "vectors.json"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    steps = {}
    with tempfile.TemporaryDirectory(prefix="stats-install-", dir=release) as scratch:
        env |= {"TMP": scratch, "TEMP": scratch, "TMPDIR": scratch}
        home = Path(scratch) / "env"
        subprocess.run(["uv", "venv", "--offline", "--no-python-downloads", "--python", sys.executable, str(home)], check=True, env=env, capture_output=True)
        python = home / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

        def install(*arguments):
            subprocess.run(["uv", "pip", "install", "--offline", "--no-index", "--no-cache", "--python", str(python), *map(str, arguments)], check=True, env=env)

        def run(code, *arguments):
            return json.loads(subprocess.check_output([str(python), "-I", "-c", code, *map(str, arguments)], env=env, text=True))

        assert hashlib.sha256(wheel.read_bytes()).hexdigest() == receipt["wheel"]["sha256"]
        for name, digest in {**receipt["handoff"], **{n: receipt["inputs"][n] for n in ("LICENSE", "inference.lock.txt")}}.items():
            assert hashlib.sha256((release / name).read_bytes()).hexdigest() == digest, f"{name} differs from the build receipt"
        install(wheel)
        steps["install"] = run(CHECK, vectors, "core")
        assert steps["install"]["catalogue_sha256"] == receipt["catalogue_sha256"]
        if previous:
            install(previous)
            steps["rollback"] = run(PREVIOUS)
            assert steps["rollback"]["revision"] in previous.name
            install(wheel)
            steps["upgrade"] = run(CHECK, vectors, "core")
        if wheelhouse:
            install("--find-links", wheelhouse, "--require-hashes", "-r", release / "inference.lock.txt")
            steps["inference"] = run(CHECK, vectors, "inference")
    return dict(wheel_sha256=receipt["wheel"]["sha256"], platform=platform.platform(), python=platform.python_version(), steps=steps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, help="output directory of build_offline.py")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--output", type=Path)
    a = parser.parse_args()
    result = verify(a.release.resolve(strict=True), a.previous and a.previous.resolve(strict=True), a.wheelhouse and a.wheelhouse.resolve(strict=True))
    text = json.dumps(result, indent=2) + "\n"
    if a.output:
        a.output.write_text(text, encoding="utf-8")
    print(text)
