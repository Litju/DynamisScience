"""Briefs keep the words of the results, say what kind of evidence they are, and do not change."""
import numpy as np
import polars as pl
import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal
from dynamis_science.lab.studio import research


@pytest.fixture
def lab(tmp_path):
    lab, rng = Lab(tmp_path / "ws"), np.random.default_rng(0)
    pl.DataFrame(dict(who=[f"P{i}" for i in range(12)], squad=["A", "B"] * 6, power=rng.normal(50, 5, 12), day=["2026-01-05"] * 12, mat=["plate"] * 8 + ["mat"] * 4)).write_csv(tmp_path / "a.csv")
    lab.sheet_ = lab.call("add_sheet", dict(path=str(tmp_path / "a.csv"), name="Jumps", origin="SYNTHETIC", columns=dict(
        who=dict(type="category", role="subject"), squad=dict(type="category", role="group"), power=dict(type="number", role="outcome", unit="W"), day=dict(type="date", role="time"), mat=dict(type="category", role="protocol"))))["digest"]
    return lab


def test_a_brief_is_kept_as_written_and_replays(lab, tmp_path):
    keep = lab.call("change_sheet", dict(sheet=lab.sheet_, steps=[dict(do="exclude", where=[dict(column="mat", op="is", value="mat")], reason="other device")]))["digest"]
    seen = lab.call("analyse", dict(sheet=keep, run=dict(method="compare", outcome="power", by="squad")))
    ask = dict(title="Squads", question="Do the squads differ?", results=[seen["digest"]], conclusion="We cannot tell yet.", alternatives="Few persons.")
    out = research.ask(lab, dict(capability="write_brief", request=ask, keep=True))
    assert out["tables"][0]["rows"][0][:3] == ["Seen in the records", seen["reading"], "Synthetic"] and out["changed"] == []
    assert "does not show that one thing causes another" in out["cautions"][0] and any("synthetic data" in c for c in out["cautions"])
    assert set(seen["cautions"]) <= set(out["cautions"])
    lab.call("change_sheet", dict(sheet=keep, steps=[dict(do="exclude", where=[dict(column="who", op="is", value="P0")], reason="ill")]))
    assert lab.call("replay", dict(digest=out["digest"]))["matches"]        # the brief stays what it was
    assert lab.call("write_brief", ask | dict(title="Later"))["changed"] == ["Jumps"]
    assert lab.call("export", dict(digest=out["digest"], path=str(tmp_path / "b.zip")))["objects"] >= 3
    with pytest.raises(Refusal, match="No result"):
        lab.call("write_brief", ask | dict(results=["0" * 64]))
    with pytest.raises(Refusal, match="holds results"):
        lab.call("write_brief", ask | dict(results=[keep]))


def test_values_from_two_protocols_are_not_put_together(lab):
    with pytest.raises(Refusal, match="2 protocols"):
        lab.look("analyse", dict(sheet=lab.sheet_, run=dict(method="compare", outcome="power", by="squad")))
    assert lab.look("analyse", dict(sheet=lab.sheet_, run=dict(method="compare", outcome="power", by="mat")))["reading"]
    with pytest.raises(Refusal, match="2 protocols"):
        lab.call("fit_model", dict(sheet=lab.sheet_, name="x", outcome="power", exposures=[]))


def test_saved_results_cannot_bypass_quarantine(lab):
    original = lab.store.get(lab.sheet_) | dict(origin="UNSTATED")
    sheet = lab.store.put("sheet", original, "sheet/earlier")
    old = lab.store.put("analyse", dict(origin="MIXED", sheet=sheet, reading="Historical result"), "analyse/old")
    with pytest.raises(Refusal, match="quarantined"):
        lab.call("write_brief", dict(title="Old", question="What happened?", results=[old], conclusion="An old result."))
    assert lab.store.get(sheet) == original
    assert not lab.store.history("brief/")


def test_mixed_brief_never_inherits_the_first_origin_or_a_causal_claim():
    from dynamis_science.lab.brief import WriteBrief, write

    request = WriteBrief(title="First", question="What happened?", results=["a", "b"], conclusion="Inconclusive.")
    inputs = [("a", "analyse", dict(origin="EMPIRICAL")), ("b", "analyse_experiment", dict(origin="MIXED", kept=False))]
    for order in (inputs, inputs[::-1]):
        answer = write(request, order)
        assert answer["origin"] == "MIXED"
        assert any("synthetic data" in c for c in answer["cautions"])
        assert any("verified conduct" in c for c in answer["cautions"])


def test_historical_twin_and_supplemental_tables_need_a_permitted_source(lab):
    dataset = lab.store.put("dataset", dict(origin="UNSTATED", tables={}), "dataset/unverified")
    twin = lab.store.put("twin", dict(dataset=dataset), "twin/unverified")
    for read, key in ((lab.model, twin), (lab.injuries, dataset), (lab.roster, dataset)):
        with pytest.raises(Refusal, match="quarantined"):
            read(key)
