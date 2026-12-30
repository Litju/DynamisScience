"""Payload mismatch is a qualification failure even when the program executable survives."""
from types import SimpleNamespace

import pytest

from scripts.windows_inventory import checksum, inventory


def test_installed_payload_binding(tmp_path):
    bundle, installed = tmp_path / "bundle", tmp_path / "installed"
    for root in (bundle, installed):
        (root / "_internal").mkdir(parents=True)
        (root / "app.exe").write_bytes(b"test")
        (root / "_internal" / "page.js").write_bytes(b"data")
    installer = tmp_path / "setup.exe"
    installer.write_bytes(b"synthetic")
    receipt = dict(executable=str(bundle/"app.exe"), installer=str(installer), installer_sha256=checksum(installer),
                   app_version="2", source_commit="example", bundle_bytes=8, python_version="3", pyinstaller_version="6")
    dist = SimpleNamespace(metadata={"Name": "dynamis_stats"}, version="0.3.1")
    bom = inventory(receipt, installed, [dist])
    assert bom["components"][0]["name"] == "dynamis-stats"
    assert [c["name"] for c in bom["components"] if c["type"] == "file"] == ["_internal/page.js", "app.exe"]
    assert str(tmp_path) not in str(bom)
    (installed / "_internal" / "page.js").write_bytes(b"gone")
    with pytest.raises(ValueError, match="changed installed payload"):
        inventory(receipt, installed, [dist])


def test_build_versions_are_bound_to_the_inventory_interpreter():
    from scripts.windows_inventory import match_build_versions

    receipt = dict(python_version="Python 3.12.10", pyinstaller_version="6.22.3")
    match_build_versions(receipt, "3.12.10", "6.22.3")
    for key, bad in (("python_version", "warning: different environment Python 3.12.10"),
                     ("pyinstaller_version", "6.22.4")):
        with pytest.raises(ValueError, match=key):
            match_build_versions(receipt | {key: bad}, "3.12.10", "6.22.3")
