"""Limits must remain visible after a record is frozen."""
import zipfile

import pytest

from dynamis_science.lab import squad
from dynamis_science.lab.lab import Lab, restrictions
from dynamis_science.lab.studio.research import records, result


@pytest.mark.parametrize("legacy", [True, False])
def test_withdrawal_in_history_and_zip(tmp_path, legacy):
    lab = Lab(tmp_path / "ws")
    old = dict(origin="SYNTHETIC", environment={}, outcomes=[])
    if legacy:
        old["outcomes"] = [dict(below_count=[.25], athletes=[])]
    else:
        old["withheld"] = [dict(output="below_usual", reason=squad.BELOW_WITHDRAWN)]
    digest = lab.store.put("rank", old, "rank/fixture")
    details = records(lab, dict(digest=digest))["details"]
    assert squad.BELOW_WITHDRAWN in details["restrictions"]
    archive = tmp_path / "evidence.zip"
    lab.call("export", dict(digest=digest, path=str(archive)))
    with zipfile.ZipFile(archive) as bundle:
        assert squad.BELOW_WITHDRAWN in bundle.read("summary.md").decode()
    assert lab.store.get(digest) == old


def test_limits_are_deduplicated_without_changing_the_payload():
    record = dict(cautions=["Synthetic only"], limits=[dict(message="Synthetic only"),
                                                       dict(message="Coverage failed")])
    assert restrictions(record) == ["Synthetic only", "Coverage failed"]
    assert record["cautions"] == ["Synthetic only"]


def test_archived_brief_warns_about_old_forecast_on_reopening(tmp_path):
    lab = Lab(tmp_path / "ws")
    parent = lab.store.put("analyse", dict(method="learned_twin", model_version="learned-state-space/1"), "a")
    frozen = dict(parents=[parent], reading="Supported", tables=[], cautions=[])
    digest = lab.store.put("write_brief", frozen, "brief/frozen")
    for display in [records(lab, dict(digest=digest))["details"], result(lab, digest, "write_brief")]:
        assert "later exposure" in display["cautions"][0]
    assert lab.store.get(digest) == frozen


def test_sequential_screen_is_visible_without_changing_frozen_results():
    from dynamis_science.lab.lab import SEQUENTIAL_LIMIT, presentation
    original = dict(model_version="sequential-gformula/2", cautions=["Original"])
    for record in [original, dict(nodes=[original])]:
        view = presentation(record)
        assert presentation(view) == view
        assert restrictions(record).count(SEQUENTIAL_LIMIT) == 1
        assert SEQUENTIAL_LIMIT in view["cautions"]
    assert original["cautions"] == ["Original"]
