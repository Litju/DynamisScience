"""Exercise persistence and replay with fixed numerical kernels, independently of Julia."""
import pytest

from dynamis_science.lab import models, search
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.store import rounded


@pytest.mark.parametrize("kind", ["fit_model", "project_model", "search_plans"])
def test_new_model_identity_and_legacy_replay(tmp_path, monkeypatch, kind):
    lab = Lab(tmp_path / "ws")
    source = dict(name="Trial", origin="SYNTHETIC")
    sheet = lab.store.put("sheet", source, "sheet/Trial")
    monkeypatch.setattr(lab, "sheet", lambda _: (None, {}))
    monkeypatch.setattr(lab, "fitted", lambda _: (None, None, source))
    estimates = dict(value=1.00000000001)
    arrays = dict(x=[1.0])
    monkeypatch.setattr(models, "run", lambda *args: (estimates, arrays))
    monkeypatch.setattr(models, "project", lambda *args: estimates)
    monkeypatch.setattr(search, "search", lambda *args: estimates)

    def save(x):
        requests = dict(
            fit_model=dict(sheet=sheet, name="Fit", outcome="y", exposures=[dict(column="dose")], hold_out=x),
            project_model=dict(model=sheet, plans=[dict(name="Plan", phases=[dict(days=1)])], smallest=x),
            search_plans=dict(model=sheet, worlds=x),
        )
        return lab.call(kind, requests[kind])

    a, b = save(.200000000001), save(.200000000002)
    assert rounded(a["request"]) == rounded(b["request"])
    assert a["request"] != b["request"] and a["digest"] != b["digest"]
    stored = lab.store.get(a["digest"])
    assert stored["precision"] == "canonical-json/1"
    assert stored["request"] == a["request"] and stored["value"] == estimates["value"]
    assert lab.call("replay", dict(digest=a["digest"]))["matches"]

    legacy_body = {k: v for k, v in stored.items() if k != "precision"}
    legacy = lab.store.put(kind, legacy_body, "legacy")
    assert lab.call("replay", dict(digest=legacy))["matches"]
    assert lab.store.get(legacy) == rounded(legacy_body)

    estimates["value"] += 1e-12
    assert not lab.call("replay", dict(digest=a["digest"]))["matches"]
    if kind == "fit_model":
        estimates["value"] = stored["value"]
        arrays["x"] = [1.00000000001]
        assert not lab.call("replay", dict(digest=a["digest"]))["matches"]
