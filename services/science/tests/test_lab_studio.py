"""The studio's server on a small synthetic squad: who may ask, what may be asked, and that the page's data matches the engine."""
import base64
import http.client
import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from dynamis_science.lab import engines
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
        return reply.status, reply.read().decode("utf-8", "replace")   # the typeface is not text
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

    assert set(data["daily"]) == {r["athlete"] for r in data["roster"]} and {len(v) for v in data["daily"].values()} == {28}
    for row in data["records"]["load"]["athletes"]:     # the small bars and the week's number are the same training
        assert abs(sum(data["daily"][row["athlete"]][-7:]) - row["week"]) <= 4      # each day is rounded to 1

    events = len(studio.lab.store.events())
    studio._page = (None, None)
    page(ask)
    assert len(studio.lab.store.events()) == events   # looking records nothing

    metric = next(iter(data["models"]))
    twins, on = [r["digest"] for r in data["models"][metric]], "2026-07-25"
    request = dict(twins=twins, scenarios=[dict(name="Usual week"), dict(name="Lighter", plan=dict(volume=0.9))], reference="Usual week", on=on, accept_exploratory=True)
    seen = json.loads(ask("POST", "look", dict(kind="squad", request=request))[1])
    before = studio.lab.store.history(), studio.lab.store.events()
    for invalid in (None, "stale"):
        assert json.loads(ask("POST", "save", dict(capability="squad", request=request, preview=invalid))[1])["refused"]
        assert (studio.lab.store.history(), studio.lab.store.events()) == before
    out = json.loads(ask("POST", "save", dict(capability="squad", request=request, preview=seen["preview"]))[1])
    assert studio.lab.store.get(out["digest"])["request"]["on"] == on
    assert studio.lab.store.events()[0]["actor"] == "studio" or studio.lab.store.events()[-1]["actor"] == "studio"
    for body in (dict(capability="export", request=dict(digest=out["digest"], path="x.zip")), dict(capability="import_data", request={}), {}):
        assert "no such action" in json.loads(ask("POST", "save", body)[1])["refused"]
    assert json.loads(ask("POST", "save", dict(capability="squad", request=request | dict(reference="Nothing")))[1])["refused"]


def numbers(value):
    return {k: v for k, v in value.items() if k in ("result", "outcomes", "left_out", "limits", "status")}


def test_what_the_page_shows_is_exactly_what_saving_stores(served):
    studio, ask = served
    data, _ = page(ask)
    metric = next(iter(data["models"]))
    pools = [data["squads"][metric]["digest"]] if data["squads"][metric]["status"] == "SUPPORTED" else []
    shared = dict(twins=[r["digest"] for r in data["models"][metric]], pools=pools, on="2026-07-25", accept_exploratory=True)
    light = dict(name="Lighter", plan=dict(volume=0.9))
    for kind, request in (("squad", dict(scenarios=[dict(name="Usual"), light], reference="Usual")), ("rank", dict(plan=light, top=2)), ("forecast", dict(plan=light)),
                          ("session_value", dict(plan=light)), ("squad_sweep", dict(x=dict(name="taper_days", values=[0, 3]), y=dict(name="taper_cut", values=[0.2, 0.5])))):
        before = len(studio.lab.store.events())
        seen = json.loads(ask("POST", "look", dict(kind=kind, request=shared | request))[1])
        assert len(studio.lab.store.events()) == before     # looking records nothing
        saved = json.loads(ask("POST", "save", dict(capability=kind, request=shared | request, preview=seen["preview"]))[1])
        assert numbers(seen) == numbers(studio.lab.store.get(saved["digest"])) == numbers(saved), kind
        if kind == "rank":
            assert seen["display_unit"] == saved["outcomes"][0]["unit"]
            for scale in ("mass", "units"):
                parameters = shared | request | dict(scale=scale, exponent=0.75)
                preview = json.loads(ask("POST", "look", dict(kind="rank", request=parameters))[1])
                unit = preview["outcomes"][0]["unit"]
                assert preview["display_unit"] == unit + (" / kg^0.75" if scale == "mass" else "")

        assert studio.lab.call("replay", dict(digest=saved["digest"]))["matches"]
        if "draws" in seen and kind == "squad":     # the drawn sample belongs to the stated numbers
            drawn = np.array(seen["draws"]["each"][1]).mean(axis=1)
            stated = np.array([a["scenarios"][1]["difference"]["mean"] for a in seen["result"]["athletes"]])
            assert np.abs(drawn - stated).max() < 0.25
    assert json.loads(ask("POST", "look", dict(kind="export", request={}))[1])["refused"]
    far = json.loads(ask("POST", "look", dict(kind="forecast", request=shared | dict(accept_exploratory=False, plan=dict(name="Far", plan=dict(volume=4)))))[1])
    assert far["acceptable"] and "refused" in far


def test_the_page_calculates_no_science_of_its_own():
    here = Path(__file__).parents[1] / "dynamis_science/lab/studio"
    engine, page = ((here / n).read_text("utf-8") for n in ("engine.js", "studio.js"))
    for word in ("Math.exp", "Math.random", "sigma", "tau1", "below("):
        assert word not in engine
    assert "under −5%" not in page and "more than 5% under" not in page and "E.path" not in page


def research(ask, **body):
    code, text = ask("POST", "research", body)
    return json.loads(text)


def test_a_table_comes_in_is_changed_analysed_kept_and_taken_out(served):
    studio, ask = served
    table = "person,week,grip\n" + "\n".join(f"R{p},{w},{200 + 10 * p + 3 * w + (p * w) % 4}" for p in range(8) for w in range(5))
    file = dict(file="../../grip.csv", data=base64.b64encode(table.encode()).decode())     # a name cannot choose the folder
    seen = research(ask, do="file", capability="read_file", request={}, **file)
    assert seen["rows"] == 40 and list(seen["columns"]) == ["person", "week", "grip"]
    columns = dict(person=dict(type="category", role="subject"), week=dict(type="integer", role="time"), grip=dict(type="number", role="outcome", unit="N"))
    sheet = research(ask, do="file", capability="add_sheet", request=dict(name="Grip", origin="SYNTHETIC", rights="Test", columns=columns), **file)["digest"]
    assert not list(studio.lab.store.folder.rglob("grip.csv"))

    kept = research(ask, do="ask", keep=True, capability="change_sheet", request=dict(sheet=sheet, steps=[dict(do="filter", keep=[dict(column="week", op="less", value=4)])]))
    view = research(ask, do="ask", capability="view_sheet", request=dict(sheet=kept["digest"], limit=5))
    assert view["found"] == 32 and sum(view["quality"]["columns"][2]["bins"]) == 32

    events = len(studio.lab.store.events())
    request = dict(sheet=kept["digest"], run=dict(method="describe", columns=["grip"]))
    looked = research(ask, do="ask", capability="analyse", request=request)
    assert len(studio.lab.store.events()) == events and not looked["digest"]      # looking records nothing
    saved = research(ask, do="ask", keep=True, capability="analyse", request=request, preview=looked["preview"])
    assert saved["tables"] == looked["tables"] == research(ask, do="result", digest=saved["digest"])["tables"]
    assert saved["digest"] in [r["digest"] for r in research(ask, do="start")["results"]]

    out = research(ask, do="export", digest=kept["digest"], kind=".csv")
    assert Path(out["path"]).parent == studio.lab.store.folder / "exports" and Path(out["path"]).is_file()
    assert research(ask, do="export", digest=kept["digest"], kind=".csv")["already"]


def test_the_data_page_can_do_only_what_it_is_for(served):
    _, ask = served
    for body in (dict(do="ask", capability="export", request={}), dict(do="ask", keep=True, capability="import_data", request={}), dict(do="file", capability="import_data", file="x.csv", data=""),
                 dict(do="ask", capability="change_sheet", request={}), dict(do="export", digest="0" * 64, kind=".exe"), dict(do="result", digest="0" * 64, kind="twin"), dict(do="ask", capability="fit_model", request={})):
        assert "refused" in research(ask, **body), body


@pytest.mark.skipif(not next(e for e in engines.status() if e["engine"] == "julia")["available"], reason="Julia is not on this computer")
def test_a_model_is_fitted_kept_asked_and_checked_from_the_page(served):
    _, ask = served
    rng, lines = np.random.default_rng(2), ["person,week,load,jump"]
    for p in range(6):
        fatigue = 0.
        for w in range(12):
            load = float(rng.gamma(4, 25))
            lines.append(f"J{p},{7 * w},{load:.1f},{40 + 2 * p + .02 * fatigue + rng.normal(0, .4):.2f}")
            fatigue = fatigue * np.exp(-7 / 10) + load
    file = dict(file="jump.csv", data=base64.b64encode("\n".join(lines).encode()).decode())
    columns = dict(person=dict(type="category", role="subject"), week=dict(type="integer", role="time"), load=dict(type="number"), jump=dict(type="number", unit="cm"))
    sheet = research(ask, do="file", capability="add_sheet", request=dict(name="Jumps", origin="SYNTHETIC", columns=columns), **file)["digest"]
    model = research(ask, do="ask", keep=True, capability="fit_model", request=dict(sheet=sheet, name="Jumps and load", outcome="jump", exposures=[dict(column="load")]))
    start = research(ask, do="start")
    assert start["models"]["Jumps and load"][0]["digest"] == model["digest"] and research(ask, do="ask", capability="check_model", request=dict(model=model["digest"]))["current"]
    assert research(ask, do="result", kind="fit_model", digest=model["digest"])["tables"] == model["tables"]
    plans = [dict(name="As usual", phases=[dict(days=14)]), dict(name="Less", phases=[dict(days=14, percent=80)])]
    request = dict(model=model["digest"], days=14, plans=plans, accept_exploratory=True)
    preview = research(ask, do="ask", capability="project_model", request=request)
    out = research(ask, do="ask", keep=True, capability="project_model", request=request, preview=preview["preview"])
    assert out["tables"][2]["title"].startswith("What the uncertainty") and [c["plan"] for c in out["curves"]] == ["As usual", "Less"] and research(ask, do="start")["plans"][0]["digest"] == out["digest"]


@pytest.mark.skipif(not shutil.which("node"), reason="Node is not on this computer")
@pytest.mark.parametrize("name", ["studio_analysis", "studio_fallback", "studio_pages", "studio_frozen"])
def test_the_pages_pass_their_own_checks(name):
    done = subprocess.run(["node", "--test", "--test-reporter=tap", str(Path(__file__).with_name(f"{name}.cjs"))], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stdout[-3000:]
    summary = done.stdout.splitlines()
    assert "# skipped 0" in summary and "# todo 0" in summary and "# pass 0" not in summary, summary[-12:]
