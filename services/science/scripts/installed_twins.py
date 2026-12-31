"""Seed a synthetic individual twin after the empty-workspace navigation checks."""
import json
from pathlib import Path
import subprocess
import sys
from urllib import parse, request


def twin_checks(folder, address):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from dynamis_science.lab import synthetic

    origin = "http://" + parse.urlsplit(address).netloc
    assert origin.startswith("http://127.0.0.1:")

    def installed(**body):
        req = request.Request(parse.urljoin(address, "research"), json.dumps(body).encode(),
                              {"Origin": origin, "Content-Type": "application/json"})
        with request.urlopen(req, timeout=180) as response:
            return json.load(response)

    def cli(command, arguments):
        path = folder / "synthetic-twin.json"
        path.write_text(json.dumps(arguments), encoding="utf8")
        return json.loads(subprocess.check_output([sys.executable, "-B", "-m", "dynamis_science.lab",
                          str(folder), command, "@"+str(path)], timeout=180))

    files = synthetic.generate(folder / "synthetic-inputs")
    dataset = cli("import_data", dict(name="Squad", exposures=str(files["exposures"]),
                  tests=str(files["tests"]), origin="SYNTHETIC"))
    twin = cli("calibrate", dict(dataset=dataset["digest"], athlete="A01", metric="CMJ_HEIGHT", draws=1000))
    assert twin["origin"] == "SYNTHETIC" and twin["gate"] and twin["parameters"]
    assert twin["digest"] in {item["digest"] for item in installed(do="start")["twins"]}
    results = {}
    for tool, options in [
        ("simulate", dict(taper_days=7, taper_cut=.4, adherence=.9, dose_cv=.05)),
        ("stress", dict(missed=2, deviation=.2)),
        ("sensitivity", dict(ranges={"volume": [.95, 1.05], "adherence": [.95, 1]})),
        ("sweep", dict(lengths=[0, 7], cuts=[.2, .9])),
    ]:
        print("Installed individual study", tool, flush=True)
        design = dict(tool=tool, twin=twin["digest"], weeks=4, accept_exploratory=True, **options)
        body = dict(do="twin_experiment", design=design)
        before = installed(do="records")["entries"]
        preview = installed(**body)
        assert preview["digest"] is None
        assert "changed" in installed(**body, keep=True, preview="wrong")["refused"]
        assert before == installed(do="records")["entries"]
        saved = installed(**body, keep=True, preview=preview["preview"])
        digest = saved["digest"]
        opened = installed(do="twin_experiment", open=digest, kind="simulation" if tool=="simulate" else tool)
        key = "summary" if tool == "simulate" else "result"
        assert opened[key] == saved[key] == preview[key]
        assert installed(do="records", action="replay", digest=digest)["matches"]
        results[tool] = digest
    second = cli("calibrate", dict(dataset=dataset["digest"], athlete="A02", metric="CMJ_HEIGHT", draws=1000))
    return dict(source=dataset["digest"], twin=twin["digest"], status=twin["status"], results=results,
                comparison_twin=second["digest"], comparison_status=second["status"])
