"""A failing synthetic smoke must not wait for the hidden console's error dialog."""
import json
import sys

from scripts import desktop_entry


def test_hidden_failure_only_keeps_code_locations(monkeypatch,tmp_path):
    output = tmp_path/"receipt.json"
    failure = tmp_path/"receipt.json.failure.json"
    def broken(folder,path):
        raise NameError("private value "+folder)
    monkeypatch.setattr(desktop_entry,"_lab_recovery_smoke",broken)
    monkeypatch.setattr(sys,"argv",["entry","--lab-recovery-smoke",str(tmp_path),str(output)])
    assert desktop_entry.main()==1
    details = json.loads(failure.read_text())
    assert set(details)=={"error","frames"} and details["error"]=="NameError"
    assert [frame[0] for frame in details["frames"]]==["main","broken"]
    assert not output.exists()
    failure.write_text("preserve")
    assert desktop_entry.main()==1 and failure.read_text()=="preserve"
