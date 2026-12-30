import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal
from dynamis_science.lab.studio import research


def test_stale_preview_cannot_publish_but_original_still_replays(tmp_path):
    path = tmp_path / "readings.csv"
    lab = Lab(tmp_path / "lab")
    path.write_text("measurement\n1\n3\n")
    def add(unit):
        return lab.call("add_sheet", dict(name="Readings", path=str(path), origin="SYNTHETIC",
                                          columns=dict(measurement=dict(type="number", unit=unit))))["digest"]
    first = add("N")
    request = dict(sheet=first, run=dict(method="describe", columns=["measurement"]))
    body = dict(capability="analyse", request=request)
    preview = research.ask(lab, body)
    kept = research.ask(lab, dict(body, keep=True, preview=preview["preview"]))
    assert kept["source_context"]["current"]
    assert add("W") != first
    before = lab.store.history(), lab.store.events()
    with pytest.raises(Refusal, match="sheet changed"):
        research.ask(lab, dict(body, keep=True, preview=preview["preview"]))
    assert before == (lab.store.history(), lab.store.events())
    source = research.result(lab, kept["digest"])["source_context"]
    assert not source["current"] and source["revision"] == first
    assert source["columns"]["measurement"]["unit"] == "N"
    assert lab.call("replay", dict(digest=kept["digest"]))["matches"]


def test_event_keeps_exact_reviewed_numbers(tmp_path):
    lab = Lab(tmp_path / "lab")
    for x in (1.00000000001, 1.00000000002):
        lab.store.log("researcher", "analyse", "refused", dict(request=dict(threshold=x)))
        assert lab.store.events(1)[0]["detail"]["request"]["threshold"] == x
