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


def test_cancel_before_publication_and_untrusted_attribution(tmp_path):
    from dynamis_science.lab.lab import Cancelled
    studio = Studio(tmp_path / "study")
    def stop(share):
        if share >= .95:
            raise Cancelled
    with pytest.raises(Cancelled):
        studio.lab.call("research", {}, tick=stop)
    assert not studio.lab.store.history()
    def pulse(action, **fields):
        return studio.post("research", dict(do="pulse", action=action, **fields))
    preview = pulse("preview", request={})
    pulse("freeze", request={}, preview=preview["preview"], assisted=True)
    assert studio.lab.store.events(1)[0]["actor"] == "studio"


def test_study_review_identity_parity_and_rollback(tmp_path, monkeypatch):
    studio = Studio(tmp_path / "study")
    def pulse(action, **fields):
        return studio.post("research", dict(do="pulse", action=action, **fields))
    proposal = pulse("propose")
    fields = dict(request=proposal["request"], preview=proposal["preview"], review=proposal["review"])
    saved = pulse("freeze", **fields)
    event = studio.lab.store.events(1)[0]
    assert event["actor"] == "local-agent" and event["detail"]["approval"] == proposal["preview"]
    assert studio.lab.call("research", {}, actor="command line")["digest"] == saved["digest"]
    with pytest.raises(Refusal):
        pulse("freeze", **fields)
    request = dict(person="P07", sensitivity=True, seed=8041)
    preview = pulse("preview", request=request)
    assert preview["result"]["state"]["history"][0]["sample"]["person"] == "P07"
    assert preview["result"]["scenarios"]["fixed_design_sensitivity"]
    before = studio.lab.store.history()
    def fail(*args):
        raise OSError("log failed")
    monkeypatch.setattr(studio.lab.store, "log", fail)
    with pytest.raises(OSError):
        pulse("freeze", request=request, preview=preview["preview"])
    assert studio.lab.store.history() == before


def test_selection_and_busy_refusal(tmp_path):
    studio = Studio(tmp_path / "study")
    records = [studio.lab.store.put("dataset", dict(name="Squad", origin="SYNTHETIC", rights=str(i)),
                                    "dataset/Squad") for i in range(2)]
    assert studio.dataset is None
    studio.post("select", dict(digest=records[0]))
    assert studio.dataset == records[0]
    with pytest.raises(Refusal):
        studio.post("select", dict(digest="unknown"))
    studio.job["share"] = .25
    with pytest.raises(Refusal, match="running"):
        studio.post("research", dict(do="pulse", action="preview", request={}))
    studio.post("research", dict(do="cancel_review"))
    assert studio._build_stop.is_set()


@pytest.mark.parametrize("failed", [False, True])
def test_default_browser_lifetime(tmp_path, monkeypatch, failed):
    from dynamis_science.lab.studio import __main__ as launcher
    sockets = []
    serve = launcher.serve
    def capture(studio):
        server, address = serve(studio)
        sockets.append(server.socket)
        return server, address
    def fallback(*args):
        if failed:
            raise OSError("no browser")
    waits = []
    monkeypatch.setattr(launcher, "serve", capture)
    monkeypatch.setattr(launcher, "window", fallback)
    monkeypatch.setattr(launcher, "wait_for_browser", lambda: waits.append(True))
    assert launcher.main([str(tmp_path / "study")]) == int(failed)
    assert sockets[0].fileno() == -1
    assert bool(waits) is not failed


def test_historical_study_replays_without_new_options(tmp_path):
    lab = Studio(tmp_path / "study").lab
    saved = lab.call("research", {})
    body = lab.store.get(saved["digest"])
    del body["request"]["person"], body["request"]["sensitivity"]
    digest = lab.store.put("research", body, "Pulse study")
    assert lab.call("replay", dict(digest=digest))["matches"]
    assert "person" not in lab.store.get(digest)["request"]


def test_preview_binds_worker_code_and_numbers_independently_of_runtime():
    from dynamis_science.lab.lab import Lab
    result = dict(worker=dict(script="one", measured=dict(seconds=1)), tables=[[1.]])
    identity = Lab.preview_id("analyse", result)
    result["worker"]["measured"]["seconds"] = 2
    assert Lab.preview_id("analyse", result) == identity
    assert Lab.preview_id("analyse", result | dict(tables=[[2.]])) != identity
    result["worker"]["script"] = "two"
    assert Lab.preview_id("analyse", result) != identity
