"""Historical forecasts stay readable without circulating obsolete support claims."""
import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


@pytest.mark.parametrize("kind", ["analyse", "workflow", "write_brief"])
def test_historical_forecast_cannot_be_republished(tmp_path, kind):
    lab = Lab(tmp_path / "workspace")
    sheet = lab.store.put("sheet", dict(origin="SYNTHETIC"), "sheet/Synthetic")
    old = dict(sheet=sheet, origin="SYNTHETIC", method="learned_twin", model_version="learned-state-space/1",
               reading="Beat simple rules", supported=True)
    source = lab.store.put("analyse", old, "analyse/legacy")
    if kind == "workflow":
        body = dict(origin="SYNTHETIC", nodes=[old], parents=[sheet], request=dict(steps=[dict(sheet=sheet)]))
    elif kind == "write_brief":
        body = dict(origin="SYNTHETIC", parents=[source], request=dict(results=[source]))
    else:
        body = old
    digest = lab.store.put(kind, body, "history/legacy")
    archive = tmp_path / "legacy.zip"
    with pytest.raises(Refusal, match="later exposure"):
        lab.call("export", dict(digest=digest, path=str(archive)))
    with pytest.raises(Refusal, match="later exposure"):
        lab.call("write_brief", dict(title="Legacy", question="Is there support?",
                                     conclusion="Reported support.", results=[source]))
    assert not archive.exists()
    assert lab.store.get(digest) == body
    assert lab.store.get(source) == old
