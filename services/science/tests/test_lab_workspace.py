"""Import rules, governed capabilities, assistant and evidence store, end to end on synthetic athletes."""
import json
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import polars as pl
import pytest

from dynamis_science.lab import data, guide, simulate, synthetic
from dynamis_science.lab.lab import Cancelled, Lab, Scenario, tool_schemas
from dynamis_science.lab.response import Refusal
from dynamis_science.lab.store import IntegrityError, Workspace


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return synthetic.generate(tmp_path_factory.mktemp("source"))


@pytest.fixture(scope="module")
def ready(files, tmp_path_factory):
    lab = Lab(tmp_path_factory.mktemp("lab") / "workspace")
    dataset = lab.call("import_data", dict(name="Squad", exposures=str(files["exposures"]), tests=str(files["tests"]), origin="SYNTHETIC"))
    return lab, dataset, lab.call("calibrate", dict(dataset=dataset["digest"], athlete="A01", metric="CMJ_HEIGHT", draws=1000))


def plan(twin, name, share=1.0, **kwargs):
    start = date.fromisoformat(twin["now"]).weekday()
    return dict(name=name, dose=list(simulate.block(name, twin["usual_week"], 42, start, share, **kwargs).dose))


def compare(twin, *others, **kwargs):
    return dict(twin=twin["digest"], scenarios=[plan(twin, "Hold"), *others], reference="Hold", **kwargs)


# data ---------------------------------------------------------------------------------------------

def test_problem_rows_are_set_aside_with_reasons_and_units_converted():
    frame = pl.DataFrame(dict(Subject=["a"] * 7 + [""], Date=["2026-01-01", "01/02/2026", "2026-01-03", "2026-01-04", "2026-01-05", "2026-01-01", "2026-02-30", "2026-01-08"],
                              Test=["CMJ height"] * 8, Result=["0.40", "0.4", "NaN", "4.0", "0.3", "0.41", "0.4", "0.4"], Unit=["m", "m", "m", "m", "furlong", "m", "m", "m"],
                              Trial=["1"] * 8))
    table, aside = data.normalise(frame, "tests", data.propose_mapping(frame, "tests"))
    assert table["value"].to_list() == [pytest.approx(40)] and table["unit"][0] == "cm"
    assert [a["row"] for a in aside] == [3, 4, 5, 6, 7, 8, 9]
    for row, word in zip(aside, ("YYYY", "finite", "plausible", "unit", "duplicate", "YYYY", "athlete")):
        assert word in row["reason"]


def _exposures(days, status="performed", **changes):
    return pl.DataFrame([dict(athlete="a", date=d, status=status, sets=5.0, reps=5.0, load_kg=100.0, minutes=60.0, rpe=7.0, activity="gym", row=i, **changes)
                         for i, d in enumerate(days)])


def test_missed_is_zero_but_unknown_is_not():
    days = [date(2026, 1, d) for d in (1, 2, 3)]
    table = pl.concat([_exposures(days[:1]), _exposures(days[1:2], "missed"), _exposures(days[2:], "unknown")])
    daily = data.daily_dose(table, "volume_load")
    assert daily["dose"].to_list()[:2] == [2500, 0] and daily["unresolved"].to_list() == [False, False, True]
    blank = data.daily_dose(_exposures(days[:1]).with_columns(load_kg=pl.lit(None, pl.Float64)), "volume_load")
    assert blank["unresolved"].to_list() == [True]


def test_every_unsuitable_athlete_is_refused_with_its_own_reason(ready):
    lab, dataset, _ = ready
    rows = {(r["athlete"], r["metric"]): r for r in lab.call("check_data", dict(dataset=dataset["digest"]))["rows"]}
    assert rows["A01", "CMJ_HEIGHT"]["ready"] and rows["A07", "CMJ_HEIGHT"]["ready"]
    assert "at least 12" in rows["A05", "CMJ_HEIGHT"]["reason"]
    assert "unknown" in rows["A06", "CMJ_HEIGHT"]["reason"] and "unknown" in rows["A08", "CMJ_HEIGHT"]["reason"]
    filled = {r["athlete"]: r for r in lab.call("check_data", dict(dataset=dataset["digest"], unknown="session_mean"))["rows"] if r["metric"] == "CMJ_HEIGHT"}
    assert filled["A08"]["ready"] and "10% limit" in filled["A06"]["reason"]


def test_training_records_must_reach_the_last_test(files):
    tests, exposures = (data.normalise(f := data.read(files[r])[0], r, data.propose_mapping(f, r))[0] for r in ("tests", "exposures"))
    short = exposures.filter(pl.col("date") < date(2026, 7, 1))
    with pytest.raises(Refusal, match="Import the missing training"):
        data.athlete_series(tests, short, "A01", "CMJ_HEIGHT", "volume_load")


@pytest.mark.parametrize("name, content", [("a.csv", b""), ("a.parquet", b"not parquet"), ("a.exe", b"MZ"), ("a.csv", b"date,value\n2026-01-01,3\n")])
def test_unreadable_or_unmappable_files_are_refused(tmp_path, name, content):
    (tmp_path / name).write_bytes(content)
    with pytest.raises(Refusal):
        frame, _ = data.read(tmp_path / name)
        data.normalise(frame, "tests", data.propose_mapping(frame, "tests"))


# models and scenarios -----------------------------------------------------------------------------

def test_supported_model_simulates_and_replays_exactly(ready):
    lab, _, twin = ready
    assert twin["status"] == "SUPPORTED" and twin["origin"] == "SYNTHETIC" and twin["horizon"] >= 42
    run = lab.call("simulate", compare(twin, plan(twin, "Taper", taper_days=10, taper_cut=0.4)))
    assert run["status"] == "WITHIN VALIDATED LIMITS" and run["origin"] == "SYNTHETIC"
    before = len(lab.store.history())
    for digest in (twin["digest"], run["digest"]):
        replay = lab.call("replay", dict(digest=digest))
        assert replay["matches"] and replay["same_code"], replay
    assert len(lab.store.history()) == before




def test_simulation_requests_keep_their_exact_difference(ready):
    lab, _, twin = ready
    request = compare(twin, plan(twin, "Taper", taper_days=10, taper_cut=0.4))
    first, second = [lab.call("simulate", dict(request, difference=x))
                     for x in (1.00000000001, 1.00000000002)]
    assert first["digest"] != second["digest"]
    assert lab.store.get(first["digest"])["request"]["difference"] == 1.00000000001
    assert lab.call("replay", dict(digest=second["digest"]))["matches"]
    legacy = {k: v for k, v in lab.store.get(first["digest"]).items() if k != "precision"}
    old = lab.store.put("simulation", legacy, "simulation/legacy")
    assert lab.call("replay", dict(digest=old))["matches"]


def test_other_analyses_replay_too(ready):
    lab, _, twin = ready
    requests = dict(sensitivity=dict(weeks=4, ranges=dict(volume=(0.95, 1.05), adherence=(0.95, 1.0))),
                    sweep=dict(weeks=4, taper_days=[0, 7], taper_cuts=[0.2, 0.9]), stress=dict(scenario=plan(twin, "Hold")))
    for name, request in requests.items():
        result = lab.call(name, dict(twin=twin["digest"], **request, accept_exploratory=True))
        assert lab.call("replay", dict(digest=result["digest"]))["matches"], name


def test_leaving_the_observed_dose_range_needs_explicit_acceptance(ready):
    lab, _, twin = ready
    triple = compare(twin, plan(twin, "Triple", 3.0))
    with pytest.raises(Refusal, match="Triple: the 7-day dose|Triple: the 28-day dose"):
        lab.call("simulate", triple)
    run = lab.call("simulate", {**triple, "accept_exploratory": True})
    assert run["status"] == "EXPLORATORY" and {x["code"] for x in run["limits"]} == {"OUTSIDE_DOSE_RANGE"}
    assert lab.store.get(run["digest"])["status"] == "EXPLORATORY"


def test_athlete_without_a_training_signal_is_not_simulated(ready):
    lab, dataset, _ = ready
    twin = lab.call("calibrate", dict(dataset=dataset["digest"], athlete="A03", metric="CMJ_HEIGHT", draws=1000))
    assert twin["status"] == "NOT SUPPORTED"
    with pytest.raises(Refusal, match="do not show that dose predicts"):
        lab.call("simulate", compare(twin, plan(twin, "Taper", taper_days=10, taper_cut=0.4)))


def test_sweep_leaves_unsupported_cells_empty(ready):
    lab, _, twin = ready
    result = lab.call("sweep", dict(twin=twin["digest"], weeks=6, taper_days=[0, 28], taper_cuts=[0.2, 1.0]))["result"]
    assert result["outside"][1][1] and result["delta"][1][1] is None and result["delta"][0][0] is not None


def test_bad_requests_are_refused_and_logged(ready):
    lab, dataset, twin = ready
    for name, request in (("simulate", {}), ("simulate", {**compare(twin), "surprise": 1}), ("simulate", {**compare(twin), "reference": "Nobody"}),
                          ("calibrate", dict(dataset="missing", athlete="A01", metric="CMJ_HEIGHT")), ("simulate", {**compare(twin), "twin": dataset["digest"]}),
                          ("delete_everything", {})):
        with pytest.raises(Refusal):
            lab.call(name, request)
    assert lab.store.events(1)[0]["status"] == "refused"


def test_cancelling_stores_nothing(ready):
    lab, dataset, _ = ready
    def stop(fraction):
        if fraction > 0.2:
            raise Cancelled
    before = len(lab.store.history())
    with pytest.raises(Cancelled):
        lab.call("calibrate", dict(dataset=dataset["digest"], athlete="A02", metric="CMJ_HEIGHT"), tick=stop)
    assert len(lab.store.history()) == before and lab.store.events(1)[0]["status"] == "cancelled"


def test_export_carries_lineage_and_limits(ready, tmp_path):
    lab, dataset, twin = ready
    run = lab.call("simulate", compare(twin, plan(twin, "Triple", 3.0), accept_exploratory=True))
    lab.call("export", dict(digest=run["digest"], path=str(tmp_path / "out.zip")))
    with zipfile.ZipFile(tmp_path / "out.zip") as bundle:
        names, summary = bundle.namelist(), bundle.read("summary.md").decode()
    assert {f"objects/dataset-{dataset['digest']}.json", f"objects/twin-{twin['digest']}.json"} <= set(names)
    assert "SYNTHETIC" in summary and "EXPLORATORY" in summary and "not causal" in summary
    with pytest.raises(Refusal, match="already exists"):
        lab.call("export", dict(digest=run["digest"], path=str(tmp_path / "out.zip")))


# assistant ----------------------------------------------------------------------------------------

def test_assistant_and_manual_route_give_the_same_result(ready):
    lab, dataset, twin = ready
    before = len(lab.store.history())
    proposal = guide.propose(lab, "Compare a 10 day taper of 40% with holding for 6 weeks", dataset["digest"], twin["digest"])
    assert len(lab.store.history()) == before  # proposing changes nothing
    result = guide.approve(lab, proposal)[0]
    assert lab.store.events(1)[0]["actor"] == guide.ACTOR
    manual = lab.call("simulate", compare(twin, {**plan(twin, "x", taper_days=10, taper_cut=0.4), "name": proposal.scenarios[1].name}))
    assert manual["digest"] == result["digest"]


@pytest.mark.parametrize("question, capability", [("what matters most?", "sensitivity"), ("find the best taper length", "sweep"), ("what if two sessions are missed", "stress"),
                                                  ("add 10% volume for 4 weeks", "simulate"), ("which athletes can be modelled?", "check_data"), ("calibrate A02 imtp", "calibrate")])
def test_assistant_understands_its_documented_requests(ready, question, capability):
    lab, dataset, twin = ready
    assert guide.propose(lab, question, dataset["digest"], twin["digest"]).steps[0].capability == capability


@pytest.mark.parametrize("question", ["will A01 get an injury", "write the optimal programme", "tell me a joke", "compare a 90 day taper for 2 weeks", "calibrate Zed"])
def test_assistant_declines_what_it_cannot_support(ready, question):
    lab, dataset, twin = ready
    with pytest.raises(Refusal):
        guide.propose(lab, question, dataset["digest"], twin["digest"])


def test_assistant_cannot_lift_a_limit_by_itself(ready):
    lab, dataset, twin = ready
    proposal = guide.propose(lab, "increase volume 150% for 6 weeks", dataset["digest"], twin["digest"])
    assert proposal.notes
    with pytest.raises(Refusal, match="exploratory"):
        guide.approve(lab, proposal)
    assert guide.approve(lab, proposal, accept_exploratory=True)[0]["status"] == "EXPLORATORY"


# store --------------------------------------------------------------------------------------------

def test_history_cannot_be_edited_and_damage_is_found(tmp_path):
    store = Workspace(tmp_path / "w")
    first, blob = store.put("note", dict(a=1.0), "n"), store.put_blob(b"data")
    assert store.put("note", dict(a=1.0), "n") == first and [h["version"] for h in store.history()] == [1]
    second = store.put("note", dict(a=2.0), "n")
    assert store.latest("n") == second
    store.log("me", "x", "done", {})
    db = sqlite3.connect(tmp_path / "w" / "lab.sqlite3", isolation_level=None)
    for statement in ("DELETE FROM objects", "UPDATE versions SET version=9", "UPDATE events SET actor='x'", "DELETE FROM versions"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute(statement)
    db.execute("DROP TRIGGER objects_update")
    db.execute("UPDATE objects SET body='{\"a\":3}' WHERE digest=?", (first,))
    db.close()
    (tmp_path / "w" / "blobs" / blob).write_bytes(b"dato")
    with pytest.raises(IntegrityError):
        store.get(first)
    with pytest.raises(IntegrityError):
        store.get_blob(blob)
    assert len(store.verify()["damaged"]) == 2


def test_workspace_refuses_a_foreign_or_newer_folder(tmp_path):
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "thesis.docx").write_text("x")
    with pytest.raises(IntegrityError):
        Workspace(tmp_path / "other")
    Workspace(tmp_path / "w")
    db = sqlite3.connect(tmp_path / "w" / "lab.sqlite3")
    db.execute("PRAGMA user_version=99")
    db.close()
    with pytest.raises(IntegrityError, match="newer"):
        Workspace(tmp_path / "w")


def test_copied_workspace_reopens_with_identical_results(ready, tmp_path):
    import shutil
    lab, _, twin = ready
    shutil.copytree(lab.store.folder, tmp_path / "copy")
    copy = Lab(tmp_path / "copy")
    assert copy.store.verify()["damaged"] == [] and copy.call("replay", dict(digest=twin["digest"]))["matches"]


def test_tool_schemas_are_plain_json_with_descriptions():
    schemas = json.loads(json.dumps(tool_schemas()))
    assert {s["name"] for s in schemas} >= {"calibrate", "simulate", "replay"} and all(s["description"] and s["input_schema"]["type"] == "object" for s in schemas)


# repairs from the independent science review ------------------------------------------------------

def test_overlapping_exports_do_not_double_training_but_equal_sets_stay():
    sets = [dict(Athlete="a", Date=d, Status="performed", Sets="1", Reps="5", Load_kg="100", Minutes="", RPE="") for d in ("2026-01-01", "2026-01-01", "2026-01-03")]
    whole = [dict(Athlete="a", Date="2026-01-05", Status="performed", Sets="", Reps="", Load_kg="", Minutes="60", RPE="7")]
    frame = pl.DataFrame([*sets, *whole, *whole, *sets])
    table, aside = data.normalise(frame, "exposures", data.propose_mapping(frame, "exposures"))
    assert table["date"].to_list() == [date(2026, 1, 1)] * 2 + [date(2026, 1, 3), date(2026, 1, 5)]
    assert [x["row"] for x in aside] == [6, 7, 8, 9] and all("the same as row" in x["reason"] for x in aside)


def test_impossible_sessions_are_set_aside():
    frame = pl.DataFrame([dict(Athlete="a", Date=f"2026-01-0{i}", Status="performed", Minutes=m, RPE=r) for i, (m, r) in enumerate([(60, 7), (60, 70), (900, 5)], 1)])
    table, aside = data.normalise(frame, "exposures", data.propose_mapping(frame, "exposures"))
    assert len(table) == 1 and "above 10" in aside[0]["reason"] and "longer than 600" in aside[1]["reason"]


def test_unknown_sessions_use_only_the_first_weeks_and_add_to_the_day():
    days = [date(2026, 1, 1) + timedelta(d) for d in range(0, 98, 2)]
    exposures = pl.concat([_exposures(days[:14]), _exposures(days[14:]).with_columns(minutes=pl.lit(120.0)), _exposures([days[20]], "unknown")])
    tests = pl.DataFrame(dict(athlete=["a"] * 14, date=[days[0] + timedelta(7 * i) for i in range(14)], metric=["CMJ_HEIGHT"] * 14, value=[40.0 + i % 3 for i in range(14)], unit=["cm"] * 14, trial=[1] * 14))
    series = data.athlete_series(tests, exposures, "a", "CMJ_HEIGHT", "session_rpe", "session_mean")
    assert series.dose[40] == 120 * 7 + 60 * 7   # the known session of that day, and a usual day of the first weeks


def test_forecast_distance_counts_from_the_last_test(ready):
    lab, _, twin = ready
    late = {**twin, "series": {**twin["series"], "dose": [*twin["series"]["dose"], *[0.0] * 21]}}
    hold = [Scenario(**plan(twin, "Hold"))]
    codes = lambda t: [x["code"] for x in lab.limits(t, hold)]  # noqa: E731
    assert "BEYOND_VALIDATED_HORIZON" in codes({**late, "horizon": 60}) and "BEYOND_VALIDATED_HORIZON" not in codes({**twin, "horizon": 60})


def test_impossible_ranges_and_days_are_refused(ready):
    lab, _, twin = ready
    for ranges in (dict(volume=(-1, 1)), dict(adherence=(0.9, 1.4)), dict(taper_cut=(0.3, 0.1))):
        with pytest.raises(Refusal, match="must rise"):
            lab.call("sensitivity", dict(twin=twin["digest"], weeks=4, ranges=ranges))
    with pytest.raises(Refusal, match="42 days long"):
        lab.call("stress", dict(twin=twin["digest"], scenario=plan(twin, "Hold"), day=60))


def test_a_map_with_every_plan_beyond_the_record_is_refused(ready):
    lab, _, twin = ready
    request = dict(twin=twin["digest"], weeks=4, taper_days=[21], taper_cuts=[1.0])
    with pytest.raises(Refusal, match="1 of these 1 plans"):
        lab.call("sweep", request)
    assert lab.call("sweep", {**request, "accept_exploratory": True})["status"] == "EXPLORATORY"


def test_lost_files_are_reported_and_repaired_by_storing_again(tmp_path):
    store = Workspace(tmp_path / "w")
    digest = store.put_blob(b"draws")
    store.put("thing", dict(draws_file=digest), "thing/x")
    (tmp_path / "w" / "blobs" / digest).unlink()
    assert store.verify()["missing"] == [digest]
    with pytest.raises(IntegrityError, match="missing"):
        store.get_blob(digest)
    with ThreadPoolExecutor(4) as pool:
        assert set(pool.map(lambda _: store.put_blob(b"draws"), range(20))) == {digest}
    assert store.get_blob(digest) == b"draws" and store.verify()["missing"] == []


def test_roster_columns_matched_by_hand_are_used(tmp_path):
    files = synthetic.generate_squad(tmp_path, positions={"Winger": (2, 72, 41.0)})
    text = files["roster"].read_text("utf-8")
    files["roster"].write_text(text.replace("athlete", "who is it", 1), "utf-8")
    lab = Lab(tmp_path / "w")
    base = dict(name="x", origin="SYNTHETIC", **{k: str(files[k]) for k in ("exposures", "tests", "roster")})
    with pytest.raises(Refusal):
        lab.call("import_data", base)
    out = lab.call("import_data", dict(**base, roster_columns={"athlete": "who is it"}))
    assert lab.roster(out["digest"])["athlete"].to_list() == ["P01", "P02"]


def test_studio_twin_design_preview_binding_replay(ready):
    from dynamis_science.lab.studio.twin_lab import TOOLS, run

    lab, _, twin = ready
    tick = lambda _: None
    for tool, options in [
        ("simulate", dict(taper_days=7, taper_cut=.4, adherence=.9, dose_cv=.05)),
        ("stress", dict(missed=2, deviation=.2)),
        ("sensitivity", dict(ranges={"volume": [.95, 1.05], "adherence": [.95, 1]})),
        ("sweep", dict(lengths=[0, 7], cuts=[.2, .9])),
    ]:
        request = dict(design=dict(tool=tool, twin=twin["digest"], weeks=4, accept_exploratory=True, **options))
        before = lab.store.history()
        preview = run(lab, request, tick)
        assert preview["digest"] is None
        with pytest.raises(Refusal, match="changed"):
            run(lab, dict(request, keep=True, preview="wrong"), tick)
        assert before == lab.store.history()
        saved = run(lab, dict(request, keep=True, preview=preview["preview"]), tick)
        opened = run(lab, dict(open=saved["digest"], kind=TOOLS[tool]), tick)
        key = "summary" if tool == "simulate" else "result"
        assert opened[key] == saved[key] == preview[key]
        assert lab.call("replay", dict(digest=saved["digest"]))["matches"]
