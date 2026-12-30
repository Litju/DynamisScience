import sys


def test_the_program_opens_studio_and_nothing_else(monkeypatch, tmp_path):
    from dynamis_science.lab.studio import __main__ as studio, folder
    from scripts import desktop_entry
    monkeypatch.setattr(folder, "chosen_root", lambda: tmp_path)
    monkeypatch.setattr(studio, "main", lambda args: args)
    monkeypatch.setattr(sys, "argv", ["DynamisScience.exe"])
    assert desktop_entry.main() == [str(tmp_path / "lab")]
    monkeypatch.setattr(sys, "argv", ["DynamisScience.exe", "--desktop"])
    assert desktop_entry.main() == 2


def test_the_data_folder_is_remembered(monkeypatch, tmp_path):
    from dynamis_science.lab.studio import folder
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("DYNAMISSCIENCE_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(tmp_path / "private"))
    first = folder.chosen_root()
    monkeypatch.delenv("DYNAMISSCIENCE_DATA_ROOT")
    assert first == folder.chosen_root() == (tmp_path / "private").resolve()
