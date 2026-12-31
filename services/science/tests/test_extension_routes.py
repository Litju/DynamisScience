"""Every added method gives the same numbers in the engine, the Studio, a reviewed workflow, the command line and a replay."""
import csv
import json
import subprocess
import sys

import numpy as np
import pytest

from dynamis_science.lab import extensions
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.studio import research
from scripts import qualify_gaps, qualify_learned, qualify_multimodal, qualify_planning
from test_panel_trace_routes import alike

rng = np.random.default_rng(11)
WHO, N, CAT = dict(type="category", role="subject"), dict(type="number", unit="N"), dict(type="category")


def generalized():
    x = rng.normal(size=60)
    return dict(who=WHO, y=dict(type="number"), x=N), [(f"P{i}", int(rng.poisson(np.exp(1 + .2 * v))), v) for i, v in enumerate(x)], dict(outcome="y", terms=["x"], family="count")


def repeated_conditions():
    return dict(who=WHO, g=CAT, y=N), [(f"P{i}", g, rng.normal()) for i in range(12) for g in "ABC"], dict(outcome="y", condition="g")


def resample():
    return dict(who=WHO, g=CAT, y=N), [(f"P{i}", "AB"[i % 2], rng.normal()) for i in range(30)], dict(outcome="y", by="g", draws=1999)


def random_effects():
    return dict(study=CAT, y=N, se=N), [(f"S{i}", rng.normal(1, .5), .2 + i / 50) for i in range(8)], dict(study="study", estimate="y", standard_error="se", independent_studies=True)


def interrupted():
    return dict(t=dict(type="number", role="time", unit="day"), y=N), [(i, rng.normal() + (i >= 12)) for i in range(24)], dict(outcome="y", time="t", change_at=12)


def bayesian_persons():
    return dict(who=WHO, y=N), [(f"P{i}", rng.normal(100 + i, 3)) for i in range(8) for _ in range(3)], dict(outcome="y", prior_mean=100, prior_mean_sd=20, prior_between_sd=10, prior_within_sd=5)


def missing_outcomes():
    first = rng.normal(50, 5, 40)
    return (dict(who=WHO, g=CAT, x=N, y=N), [(f"P{i}", "AB"[i % 2], v, None if i % 9 == 4 else v + rng.normal() + i % 2) for i, v in enumerate(first)],
            dict(outcome="y", by="g", known_before=["x"], shifted_group="B", largest_shift=-3))


def response_spread():
    return dict(who=WHO, g=CAT, y=N), [(f"P{i}", "AB"[i % 2], rng.normal(i % 2, 2 + i % 2)) for i in range(40)], dict(change="y", by="g", without="A", smallest=1)


def hidden_cause():
    return (dict(who=WHO, x=N, dose=N, y=N), [(f"P{i}", x, x + e, 2 * x + e + rng.normal()) for i, (x, e) in enumerate(rng.normal(size=(40, 2)))],
            dict(outcome="y", exposure="dose", equal=["x"], compare_with="x"))


def of(frame, fields):
    return {c: {k: v for k, v in fields[c].items() if v is not None} for c in frame.columns}, frame.rows()


def registered_curves():
    return *of(qualify_multimodal.traces(rng, [("A", 1.)] * 10).drop("g"), qualify_multimodal.COLUMNS), dict(outcome="y", landmarks=["p1", "p2"], maximum_gap=.02, draws=1000)


def sensor_fusion():
    rows = [("P", i / 2, i / 2 + .5, c, 50 + rng.normal(0, sd), sd) for i in range(30) for c, sd in (("a", .5), ("b", 1.))]
    return (dict(who=WHO, t=dict(type="number", role="time", unit="day"), known=dict(type="number", unit="day"), channel=CAT, y=N, sd=N), rows,
            dict(participant="P", value="y", channel="channel", known="known", noise_sd="sd", start_mean=50, start_sd=5, drift_sd=1, every=1, maximum_age=5, channels_calibrated_to_one_scale=True))


def device_drift():
    return (dict(t=dict(type="number", role="time", unit="day"), ref=N, y=N), [(d, v, 1 + 1.03 * v + .02 * d + rng.normal(0, .5)) for d in (0, 30, 60, 90) for v in (20, 40, 60, 80)],
            dict(device="y", reference="ref", correct_at=45, device_reading=50, allowed_error=2))


def learned_twin():
    return *of(qualify_learned.squad(rng, persons=6, days=36), qualify_learned.COLUMNS), dict(participant="P00", outcomes=["force"], daily_dose="dose", known_day="known", check_from_day=22, cutoff_day=32, forecast_day=34, planned_daily_dose=210)


def timetable():
    frame = qualify_planning.options(rng)
    return dict(who=WHO, day=dict(type="integer", role="time", unit="day"), session=CAT, world=CAT, gain=N, load=N), frame.rows(), {k: v for k, v in qualify_planning.PLAN.items() if k != "method"} | dict(hard_sessions=["hard"])


def multifidelity():
    z = rng.normal(size=80)
    return dict(z=N, cheap=N, accurate=N), [(v, v + .1 * v * v, 1 + v + rng.normal(0, .2) if i < 20 else None) for i, v in enumerate(z)], dict(cheap="cheap", accurate="accurate", inputs=["z"], independent_runs=True)


def input_shares():
    return dict(a=N, b=N, y=N), [(a, b + a / 2, a + b + rng.normal()) for a, b in rng.normal(size=(80, 2))], dict(outcome="y", inputs=["a", "b"])


def information_value():
    return dict(stay=N, go=N, q=N), [(0, .3 + q + rng.normal(), q) for q in rng.normal(size=600)], dict(options=["stay", "go"], quantities=["q"])


def load_velocity():
    return *of(qualify_gaps.lifts(rng)[0], qualify_gaps.COLUMNS), {k: v for k, v in qualify_gaps.LIFT.items() if k != "method"}


def work_balance():
    return *of(qualify_gaps.session(rng, 300), qualify_gaps.COLUMNS), dict(intensity="p", time="s", critical=260, critical_se=5, capacity=20000, capacity_se=1000, draws=1000)


def heart_variability():
    return dict(who=WHO, day=dict(type="integer"), beat=dict(type="integer"), rr=dict(type="number", unit="ms")), [("P", 1, i, v) for i, v in enumerate(qualify_gaps.recording(rng, 200))], dict(interval="rr", recording="day", beat="beat")


def weighted():
    return dict(who=WHO, x=N, y=N, se=N), [(f"P{i}", x, x + rng.normal(), rng.uniform(.2, 2)) for i, x in enumerate(rng.normal(size=40))], dict(outcome="y", standard_error="se", terms=["x"])


def imputed():
    return dict(who=WHO, x=N, y=N), [(f"P{i}", None if i % 7 == 3 else x, x + rng.normal()) for i, x in enumerate(rng.normal(size=60))], dict(outcome="y", terms=["x"], copies=20)


def change_point():
    return dict(t=dict(type="number", role="time", unit="day"), y=N), [(i, rng.normal() + 3 * (i >= 20)) for i in range(40)], dict(outcome="y", time="t", draws=999)


def negative_control():
    return dict(who=WHO, x=N, y=N, c=N), [(f"P{i}", x, x + rng.normal(), rng.normal()) for i, x in enumerate(rng.normal(size=40))], dict(outcome="y", control_outcome="c", exposure="x", control_cannot_be_affected=True)


@pytest.mark.parametrize("method", list(extensions.METHODS))
def test_every_interface_gives_the_same_numbers(tmp_path, method):
    check_interfaces(tmp_path, method, *globals()[method]())


def check_interfaces(tmp_path, method, fields, rows, options):
    path = tmp_path / "source.csv"
    with path.open("w", encoding="utf8", newline="") as stream:
        csv.writer(stream).writerows([list(fields), *rows])
    folder = tmp_path / "workspace"
    lab = Lab(folder)
    sheet = lab.call("add_sheet", dict(path=str(path), name="Samples", origin="SYNTHETIC", columns=fields))
    request = dict(sheet=sheet["digest"], run=dict(method=method, **options))
    manual = lab.call("analyse", request)
    body = dict(capability="analyse", request=request)
    preview = research.ask(lab, body)
    saved = research.ask(lab, dict(body, keep=True, preview=preview["preview"]))
    reopened = research.result(lab, saved["digest"])
    ledger = research.records(lab, dict(digest=saved["digest"]))["details"]
    assert ledger["tables"] == reopened["tables"] == manual["tables"]
    assert reopened.get("estimates") == saved.get("estimates") == preview.get("estimates")
    if method in {"generalized", "repeated_conditions", "resample", "random_effects"}:
        assert reopened["estimates"]["method"] == method
    else:
        assert all("estimates" not in view for view in (saved, preview, reopened))
    assert "estimates" not in lab.store.get(saved["digest"], "analyse")
    if method in {"resample", "random_effects"}:
        assert reopened["estimates"]["unit"] == "N"
        assert reopened["estimates"]["items"][0]["low"] == manual["tables"][0]["rows"][0][2]
    if method in {"interrupted", "bayesian_persons", "missing_outcomes", "registered_curves", "sensor_fusion",
                  "device_drift", "learned_twin", "multifidelity", "input_shares", "information_value",
                  "timetable", "response_spread", "negative_control", "weighted", "imputed", "hidden_cause",
                  "work_balance", "heart_variability", "load_velocity"} or (
            method == "change_point" and (len(manual["tables"]) == 4 or options.get("bayesian_partitions"))):
        charts = preview["panels"]
        assert charts["plots"] and charts["method"] == method
        assert charts == saved["panels"] == research.result(lab, saved["digest"])["panels"]
        assert "panels" not in lab.store.get(saved["digest"], "analyse")
        if options.get("welch_spectrum"):
            spectrum = charts["plots"][-1]
            assert spectrum["unit"] == "ms²/Hz" and spectrum["level"] is None
            assert [[p["x"], p["estimate"]] for p in spectrum["points"]] == manual["tables"][-2]["rows"]
        if method == "multifidelity":
            assert charts["plots"][0]["points"][-1]["lower"] is None
        if method == "sensor_fusion" and options.get("positive_filter_reviewed"):
            series = charts["plots"][0]
            assert series["title"].startswith("Exploratory positive")
            assert [[p["x"], p["estimate"], p["lower"], p["upper"]] for p in series["points"]] == [
                row[:4] for row in manual["tables"][0]["rows"]]
        if method == "imputed" and options.get("outcome_shift"):
            points = charts["plots"][-1]["points"]
            assert [[p["x"], p["estimate"], p["lower"], p["upper"]] for p in points] == [
                [row[0], *row[2:]] for row in manual["tables"][3]["rows"]]
        if method == "learned_twin":
            assert any("held-out forecasts" in panel["title"] for panel in charts["plots"])
    reviewed = lab.execute_workflow_review(lab.review_workflow(dict(question="Check one method", steps=[request])))
    cli = subprocess.check_output([sys.executable, "-B", "-X", "utf8", "-m", "dynamis_science.lab", str(folder), "analyse", json.dumps(request)], timeout=60)
    assert manual["tables"] == saved["tables"] == preview["tables"]
    alike(json.loads(cli)["tables"], manual["tables"])
    assert reviewed["tables"] == [dict(t, title="1. " + t["title"]) for t in manual["tables"]]
    assert Lab(folder).call("replay", dict(digest=saved["digest"]))["matches"]


def test_every_method_is_named_in_the_studio():
    assert set(extensions.TITLES) == set(extensions.METHODS)


def test_positive_filter_interfaces(tmp_path):
    from scripts.qualify_multimodal import COLUMNS
    from test_positive_filter import OPTIONS, sample
    frame, _ = sample()
    check_interfaces(tmp_path, "sensor_fusion", {key: COLUMNS[key] for key in frame.columns}, frame.rows(), OPTIONS)
