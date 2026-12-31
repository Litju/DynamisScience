"""CycloneDX inventory of verified installed payload and resolved Python runtime packages."""
import hashlib
import json
from pathlib import Path
import sys

from packaging.utils import canonicalize_name


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def match_build_versions(receipt, python_version, pyinstaller_version):
    expected = {"python_version": "Python " + python_version, "pyinstaller_version": pyinstaller_version}
    for name, version in expected.items():
        if receipt.get(name) != version:
            raise ValueError(f"Build receipt {name} differs from the isolated inventory environment")


def inventory(receipt, installation, distributions):
    bundle = Path(receipt["executable"]).parent
    installer = Path(receipt["installer"])
    if checksum(installer) != receipt["installer_sha256"].lower():
        raise ValueError("Installer differs from packaging receipt")
    components = []
    for dist in distributions:
        name = canonicalize_name(dist.metadata["Name"])
        components.append({"type": "library", "name": name, "version": dist.version,
                           "bom-ref": "python-"+name, "description": "Resolved Python runtime dependency"})
    size = 0
    for path in sorted(bundle.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(bundle)
        key = relative.as_posix()
        copy = installation / relative
        digest = checksum(path)
        if not copy.is_file() or checksum(copy) != digest:
            raise ValueError(f"Missing or changed installed payload: {key}")
        size += path.stat().st_size
        components.append({"type": "file", "name": key, "bom-ref": "payload-"+key,
                           "hashes": [{"alg": "SHA-256", "content": digest}]})
    if size != receipt["bundle_bytes"]:
        raise ValueError("Payload size differs from packaging receipt")
    app = {"type": "application", "name": "DynamisScience Windows installer", "bom-ref": "installer",
           "version": receipt["app_version"],
           "hashes": [{"alg": "SHA-256", "content": receipt["installer_sha256"].lower()}],
           "properties": [{"name": "dynamisscience:source-commit", "value": receipt["source_commit"]},
                          {"name": "dynamisscience:python", "value": receipt["python_version"]},
                          {"name": "dynamisscience:pyinstaller", "value": receipt["pyinstaller_version"]}]}
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
            "metadata": {"component": app}, "components": components}


if __name__ == "__main__":
    from build_third_party_notices import _runtime_distributions

    report, installation, target = map(Path, sys.argv[1:])
    runtime = _runtime_distributions(Path(__file__).resolve().parents[1] / "pyproject.toml")
    if not any(canonicalize_name(d.metadata["Name"]) == "dynamis-stats" and d.version == "0.3.1" for d in runtime):
        raise ValueError("Expected DynamisStats 0.3.1")
    import platform
    from importlib.metadata import version

    receipt = json.loads(report.read_text(encoding="utf-8-sig"))
    match_build_versions(receipt, platform.python_version(), version("pyinstaller"))
    result = inventory(receipt, installation, runtime)
    target.write_text(json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2), encoding="utf8", newline="\n")
    print("Installed inventory verified", len(result["components"]), checksum(target))
