"""The studio's server on a small synthetic squad: who may ask, what may be asked, and that the page's data matches the engine."""
import http.client
import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from dynamis_science.lab import synthetic
from dynamis_science.lab.studio.__main__ import FILES, Studio, serve


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    studio = Studio(tmp_path_factory.mktemp("lab") / "workspace")
    server, address = serve(studio)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, key = address.split("/")[2:4]

    def ask(method, path, body=None, key=key, host=host, **headers):
        link = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=300)
        sent = {"Host": host, "Origin": f"http://{host}", "Content-Type": "application/json"} | headers
        link.request(method, f"/{key}/{path}", json.dumps(body) if body is not None else None, {k: v for k, v in sent.items() if v})
        reply = link.getresponse()
        return reply.status, reply.read().decode("utf-8")
    yield studio, ask
    server.shutdown()


def page(ask) -> tuple[dict | None, dict]:
    return tuple(json.loads(line.partition("=")[2].rstrip(";")) for line in ask("GET", "data.js")[1].splitlines())


def finish(ask) -> dict:
    for _ in range(1200):
        job = json.loads(ask("POST", "job", {})[1])
        if job["share"] is None:
            return job
        time.sleep(0.25)
    raise AssertionError("the job never ended")


def test_an_empty_workspace_offers_a_start_and_only_the_page_is_served(served):
    _, ask = served
    data, start = page(ask)
    assert data is None and start == dict(name="", building=False)
    assert all(ask("GET", name)[0] == 200 for name in FILES) and 'data-live="1"' in ask("GET", "")[1]
    for path in ("__main__.py", "../lab.py", "..%2flab.py", "lab.sqlite3"):
        assert ask("GET", path)[0] == 404


def test_only_the_page_on_this_computer_is_answered(served):
    _, ask = served
    assert ask("GET", "data.js", key="guess")[0] == 404
    assert ask("GET", "data.js", host="evil.example")[0] == 404
    assert ask("POST", "job", {}, key="guess")[0] == 403
    assert ask("POST", "job", {}, Origin="http://evil.example")[0] == 403
    assert ask("POST", "job", {}, Origin=None)[0] == 403
    assert ask("POST", "job", {}, **{"Content-Type": "text/plain"})[0] == 403


def test_files_that_are_too_large_get_an_answer(served, monkeypatch):
    monkeypatch.setattr("dynamis_science.lab.studio.__main__.MOST", 100)
    status, text = served[1]("POST", "add", dict(name="x" * 200))
    assert status == 413 and "larger than" in json.loads(text)["refused"]


def test_a_squad_comes_in_is_modelled_and_a_plan_is_saved(served, tmp_path_factory):
    studio, ask = served
    files = synthetic.generate_squad(tmp_path_factory.mktemp("source"), positions={"Centre back": (3, 85, 39.0), "Winger": (3, 72, 41.0)}, noise_scale=0.6, injured=True)
    sent = {role: dict(name=f"{role}.csv", text=Path(files[role]).read_text("utf-8")) for role in ("exposures", "tests", "roster", "injuries")}

    ask("POST", "add", dict(name="Small squad", origin="SYNTHETIC", rights="Test", files=dict(tests=sent["tests"])))
    assert "training file" in finish(ask)["error"]
    assert studio.dataset is None

    assert "refused" in json.loads(ask("POST", "add", dict(name="Small squad", origin="SYNTHETIC", rights="Test", files=sent))[1])   # a list of what could not be built, still empty
    assert "still working" in json.loads(ask("POST", "sample", {})[1])["refused"]
    assert not finish(ask)["error"]
    data, _ = page(ask)
    assert data["counts"]["athletes"] == 6 and set(data["records"]) == {"load", "after", "change", "availability", "comeback"}

    events = len(studio.lab.store.events())
    studio._page = (None, None)
    page(ask)
    assert len(studio.lab.store.events()) == events   # looking records nothing

    metric = next(iter(data["models"]))
    twins, on = [r["digest"] for r in data["models"][metric]], "2026-07-25"
    request = dict(twins=twins, scenarios=[dict(name="Usual week"), dict(name="Lighter", plan=dict(volume=0.9))], reference="Usual week", on=on, accept_exploratory=True)
    out = json.loads(ask("POST", "save", dict(capability="squad", request=request))[1])
    assert studio.lab.store.get(out["digest"])["request"]["on"] == on
    assert studio.lab.store.events()[0]["actor"] == "studio" or studio.lab.store.events()[-1]["actor"] == "studio"
    for body in (dict(capability="export", request=dict(digest=out["digest"], path="x.zip")), dict(capability="import_data", request={}), {}):
        assert "no such action" in json.loads(ask("POST", "save", body)[1])["refused"]
    assert json.loads(ask("POST", "save", dict(capability="squad", request=request | dict(reference="Nothing")))[1])["refused"]


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js runs the page's arithmetic outside a browser")
def test_the_page_calculates_what_the_engine_calculated():
    page, studio = Path(__file__).parents[3] / "docs/lab/concept/data.js", Path(__file__).parents[1] / "dynamis_science/lab/studio/engine.js"
    script = page.read_text("utf-8") + studio.read_text("utf-8") + "\nconsole.log(Engine.parity(), DATA.squads[Engine.METRICS[0]].parity.length)"
    largest, players = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True, timeout=60).stdout.split()
    assert float(largest) < 1e-3 and int(players) == 6


def test_the_page_holds_no_copy_of_a_withdrawn_calculation():
    here = Path(__file__).parents[1] / "dynamis_science/lab/studio"
    assert "below(" not in (here / "engine.js").read_text("utf-8")
    page = (here / "studio.js").read_text("utf-8")
    assert "lens === 'below'" not in page and "E.below" not in page
