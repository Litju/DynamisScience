"""Build, normalize and probe the pure-Python wheel with the already installed build tools.

The wheel depends only on the committed package content, so Windows and Linux builds of the
same content have the same hash. The source commit is recorded in the receipt, not the wheel.
"""

from __future__ import annotations

import argparse
from base64 import urlsafe_b64encode
import hashlib
from importlib.metadata import version as version_of
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parent
LICENSE = ROOT.parents[1] / "LICENSE"
EPOCH = 315532800  # 1980-01-01, the first date a zip entry can hold.
PROBE = """
import json
import sys
import time

sys.path.insert(0, sys.argv[1])
from dynamis_stats.descriptive import describe
from dynamis_stats.contracts import contracts
from dynamis_stats.registry import REGISTRY, historical
from dynamis_stats.research import RESEARCH

start = time.perf_counter()
assert describe([1, 2, 2, 5])['variance'] == 3
assert not any(name in sys.modules for name in ['numpy', 'scipy', 'dynamis_science'])
assert historical('0.1.0')['catalogue_sha256'].startswith('b3408643')
print(json.dumps({'opt_in_catalogue_sha256': RESEARCH.catalogue()['catalogue_sha256'], 'catalogue_sha256': REGISTRY.catalogue()['catalogue_sha256'], 'contract_sha256': contracts()['contract_sha256'], 'probe_seconds': time.perf_counter() - start}))
"""


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _text(contents: bytes) -> bytes:
    return contents.replace(b"\r\n", b"\n")


def _normalize(built: Path, target: Path) -> None:
    """Rewrite the archive with fixed order, dates, modes and newlines, and a matching RECORD."""
    with zipfile.ZipFile(built) as archive:
        entries = {i.filename: _text(archive.read(i)) for i in archive.infolist() if not i.is_dir()}
    record, = (name for name in entries if name.endswith(".dist-info/RECORD"))
    del entries[record]
    lines = [f"{name},sha256={urlsafe_b64encode(hashlib.sha256(entries[name]).digest()).rstrip(b'=').decode()},{len(entries[name])}"
             for name in sorted(entries)]
    entries[record] = "\n".join([*lines, f"{record},,", ""]).encode()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:  # Stored, because deflate output varies with zlib.
        for name in sorted(entries, key=lambda n: (n == record, n)):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system, info.external_attr = 3, 0o644 << 16
            archive.writestr(info, entries[name])


def build(output: Path) -> None:
    output = output.resolve(strict=True)
    if (output / "build-receipt.json").exists():
        raise SystemExit("Use a new private output directory for each build.")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    changes = subprocess.check_output(["git", "status", "--porcelain", "--", ".", str(LICENSE)], cwd=ROOT, text=True)
    if changes.strip():
        raise SystemExit("Commit the package inputs before producing a pinned wheel.")
    env = os.environ | {"SOURCE_DATE_EPOCH": str(EPOCH), "PYTHONDONTWRITEBYTECODE": "1"}
    inputs = [ROOT / "pyproject.toml", ROOT / "inference.lock.txt", *sorted((ROOT / "src").rglob("*.py"))]
    canonical_inputs = {p.relative_to(ROOT): _text(p.read_bytes()) for p in inputs}
    canonical_inputs[Path("LICENSE")] = _text(LICENSE.read_bytes())
    version = tomllib.loads(canonical_inputs[Path("pyproject.toml")].decode())["project"]["version"]
    handoff = {p.relative_to(ROOT): _text(p.read_bytes()) for p in
               [ROOT / "README.md", ROOT / "COMPATIBILITY.md", *sorted((ROOT / "fixtures").glob("*.json")), *sorted((ROOT / "fixtures").glob("*.ts"))]}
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
        built, = wheels.glob("*.whl")
        wheel = scratch / built.name
        _normalize(built, wheel)
        began = perf_counter()
        observed = json.loads(subprocess.check_output([sys.executable, "-I", "-S", "-c", PROBE, str(wheel)], env=env, text=True))
        receipt = {
            "version": version,
            "source_commit": source,
            "package_tree": subprocess.check_output(["git", "rev-parse", "HEAD:packages/dynamis-stats"], cwd=ROOT, text=True).strip(),
            "status": "private candidate, independent approval pending",
            "scratch_bytes_before_copy": sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file()),
            "source_date_epoch": EPOCH,
            "source_sha256": hashlib.sha256("".join(
                f"{hashlib.sha256(c).hexdigest()}  {p.as_posix()}\n" for p, c in sorted(canonical_inputs.items(), key=lambda i: i[0].as_posix())).encode()).hexdigest(),
            "inputs": {p.as_posix(): hashlib.sha256(contents).hexdigest() for p, contents in canonical_inputs.items()},
            "wheel": {"name": wheel.name, "sha256": _digest(wheel), "bytes": wheel.stat().st_size,
                      "installed_bytes": sum(i.file_size for i in zipfile.ZipFile(wheel).infolist())},
            "handoff": {p.as_posix(): hashlib.sha256(contents).hexdigest() for p, contents in handoff.items()},
            "tools": {"setuptools": version_of("setuptools"), "uv": subprocess.check_output(["uv", "--version"], text=True).split()[1]},
            "platform": platform.platform(),
            "python": platform.python_version(),
            "core_probe_seconds_in_fresh_process": perf_counter() - began,
            **observed,
        }
        target = output / wheel.name
        if target.exists():
            raise SystemExit(f"Refusing to replace {target}.")
        shutil.copyfile(wheel, target)
        for path, contents in {**handoff, Path("LICENSE"): canonical_inputs[Path("LICENSE")], Path("inference.lock.txt"): canonical_inputs[Path("inference.lock.txt")]}.items():
            copy = output / path
            copy.parent.mkdir(exist_ok=True)
            copy.write_bytes(contents)
        (output / "build-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="existing private output directory")
    build(parser.parse_args().output)
