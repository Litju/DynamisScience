"""Build and probe the pure-Python wheel with the already installed build tools."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter


ROOT = Path(__file__).resolve().parent
PROBE = """
import json
import sys
import time

sys.path.insert(0, sys.argv[1])
from dynamis_stats.descriptive import describe
from dynamis_stats.registry import REGISTRY

start = time.perf_counter()
assert describe([1, 2, 2, 5])['variance'] == 3
assert not any(name in sys.modules for name in ['numpy', 'scipy', 'dynamis_science'])
print(json.dumps({'catalogue': REGISTRY.catalogue(), 'probe_seconds': time.perf_counter() - start}))
"""


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(output: Path) -> None:
    output = output.resolve(strict=True)
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    changes = subprocess.check_output(["git", "status", "--porcelain", "--", "."], cwd=ROOT, text=True)
    if changes.strip():
        raise SystemExit("Commit the package inputs before producing a pinned wheel.")
    epoch = subprocess.check_output(["git", "show", "-s", "--format=%ct", source], cwd=ROOT, text=True).strip()
    env = os.environ | {"SOURCE_DATE_EPOCH": epoch, "PYTHONDONTWRITEBYTECODE": "1"}
    inputs = [ROOT / "pyproject.toml", ROOT / "inference.lock.txt", *sorted((ROOT / "src").rglob("*.py"))]
    canonical_inputs = {p.relative_to(ROOT): p.read_bytes().replace(b"\r\n", b"\n") for p in inputs}
    with tempfile.TemporaryDirectory(prefix="stats-build-", dir=output) as temporary:
        scratch = Path(temporary)
        stage, wheels = scratch / "source", scratch / "wheels"
        stage.mkdir()
        wheels.mkdir()
        for path, contents in canonical_inputs.items():
            target = stage / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)
        if not shutil.which("uv"):
            raise SystemExit("The existing uv CLI is required to build this wheel offline.")
        env |= {"TMP": str(scratch), "TEMP": str(scratch), "TMPDIR": str(scratch), "UV_CACHE_DIR": str(scratch / "uv-cache")}
        subprocess.run(["uv", "build", "--offline", "--no-python-downloads", "--no-build-isolation",
                        "--wheel", "--out-dir", str(wheels), "--python", sys.executable], cwd=stage, env=env, check=True)
        wheel, = wheels.glob("*.whl")
        began = perf_counter()
        observed = json.loads(subprocess.check_output([sys.executable, "-I", "-S", "-c", PROBE, str(wheel)], env=env, text=True))
        receipt = {
            "source_commit": source,
            "source_date_epoch": int(epoch),
            "inputs": {p.as_posix(): hashlib.sha256(contents).hexdigest() for p, contents in canonical_inputs.items()},
            "wheel": {"name": wheel.name, "sha256": _digest(wheel)},
            "platform": platform.platform(),
            "python": platform.python_version(),
            "core_probe_seconds_in_fresh_process": perf_counter() - began,
            **observed,
        }
        target = output / wheel.name
        if target.exists():
            raise SystemExit(f"Refusing to replace {target}.")
        shutil.copyfile(wheel, target)
        (output / "build-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="existing private output directory")
    build(parser.parse_args().output)
