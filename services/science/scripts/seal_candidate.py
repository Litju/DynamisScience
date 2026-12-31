"""Seal the successful hosted rehearsal for the local recipient. Synthetic builds only."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile


def seal(root, commit):
    hashes = json.loads((root / "build-hashes.json").read_text(encoding="utf-8-sig"))
    if hashes["source"] != commit or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != commit:
        raise ValueError("Wrong rehearsal source")
    installer = Path(hashes["installer_path"])
    exe = Path(hashes["executable_path"])
    source = root / "source.zip"
    subprocess.run(["git", "-C", "../..", "archive", "--format=zip", "-o", source, commit], check=True)
    measurements = root / "packaging-measurements.json"
    version = json.loads(measurements.read_text(encoding="utf-8-sig"))["app_version"]
    if not version or any(c not in "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.-" for c in version):
        raise ValueError("Invalid installer version")
    setup = f"installer/DynamisScience-{version}-{commit[:12]}-Setup-x64.exe"
    paths = {"source.zip": source, setup: installer, "evidence/packaging-measurements.json": measurements}
    for item in exe.parent.rglob("*"):
        if item.is_file():
            paths["portable/" + item.relative_to(exe.parent).as_posix()] = item
    for name in ("studio-light.png", "studio-dark.png", "rehearsal.json", "build-hashes.json", "upgrade.json", "windows.cdx.json", "review-parity.json"):
        paths["evidence/" + name] = root / name
    package = root / "private.zip"
    with zipfile.ZipFile(package, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as bundle:
        manifest = {}
        for name, item in sorted(paths.items()):
            if not item.resolve().is_relative_to(root.resolve()):
                raise ValueError("File outside isolated build")
            with item.open("rb") as stream:
                manifest[name] = hashlib.file_digest(stream, "sha256").hexdigest()
            bundle.write(item, name)
        for key, name in (("installer", setup), ("executable", "portable/" + exe.name)):
            if manifest[name] != hashes[key + "_sha256"].lower():
                raise ValueError("Changed binary")
        bundle.writestr("sha256.json", json.dumps(manifest, indent=2))
    key = Path(__file__).with_name("rehearsal-recipient.asc")
    # Relative paths work with both native Gpg4win and Git for Windows GnuPG.
    import shutil
    shutil.copyfile(key, root / key.name)
    home = root / "recipient"
    home.mkdir()
    subprocess.run(["gpg", "--homedir", home.name, "--batch", "--import", key.name], cwd=root, check=True)
    subprocess.run(["gpg", "--homedir", home.name, "--batch", "--trust-model", "always",
                    "--recipient", "F5FD886C53B7AEB80131338D3B7B5383E1D64782", "--compress-algo", "none",
                    "--output", "candidate.zip.gpg", "--encrypt", package.name], cwd=root, check=True)


if __name__ == "__main__":
    seal(Path(sys.argv[1]), sys.argv[2])
