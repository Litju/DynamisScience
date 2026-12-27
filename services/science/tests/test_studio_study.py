"""End-to-end Studio actions with no external data or workers."""
import pytest

from dynamis_science.lab.response import Refusal
from dynamis_science.lab.studio.__main__ import Studio


def test_studio_study(tmp_path):
    studio = Studio(tmp_path / "study")

    def pulse(action, **fields):
        return studio.post("research", dict(do="pulse", action=action, **fields))

    request = {"velocity": False, "cutoff": 17}
    preview = pulse("preview", request=request)
    with pytest.raises(Refusal):
        pulse("freeze", request={"cutoff": 18}, preview=preview["preview"])
    assert not studio.lab.store.history()
    saved = pulse("freeze", request=request, preview=preview["preview"], assisted=True)
    digest = saved["digest"]
    assert pulse("history")["runs"][0]["digest"] == digest
    assert pulse("open", digest=digest)["result"] == preview["result"]
    assert studio.post("research", dict(do="records", digest=digest))["details"]["request"]["cutoff"] == 17
    assert pulse("replay", digest=digest)["matches"]
    assert studio.post("research", dict(do="export", digest=digest, kind=".zip"))["path"].endswith(".zip")
