import sys


def test_installed_default_opens_studio(monkeypatch, tmp_path):
    from dynamis_science.desktop import __main__ as desktop
    from dynamis_science.lab.studio import __main__ as studio
    from scripts import desktop_entry
    monkeypatch.setattr(sys, "argv", ["DynamisScience.exe"])
    monkeypatch.setattr(desktop, "chosen_root", lambda: tmp_path)
    monkeypatch.setattr(studio, "main", lambda args: args)
    assert desktop_entry.main() == [str(tmp_path / "lab")]
    monkeypatch.setattr(sys, "argv", ["DynamisScience.exe", "--desktop"])
    monkeypatch.setattr(desktop, "main", lambda args: args)
    assert desktop_entry.main() == []
