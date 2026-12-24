"""Load, recovery, real change, programmes, availability and return plans, checked against known truth."""
from __future__ import annotations

import json
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import availability, comeback, data, monitor, synthetic
from dynamis_science.lab.lab import CAPABILITIES, Lab
from dynamis_science.lab.response import Refusal

START = date(2026, 1, 5)


def diary(load, training=None, match=None):
    load = np.asarray(load, float)
    zero = np.zeros_like(load)
    return monitor.Diary([f"P{i:02d}" for i in range(len(load))], START, load, zero if training is None else training, zero if match is None else match)


def records(values, every=7, first=0):
    return {f"P{i:02d}": ([START + timedelta(first + every * k) for k in range(len(v))], np.asarray(v, float), None) for i, v in enumerate(values)}


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    files = synthetic.generate_squad(tmp_path_factory.mktemp("source"), injured=True)
    made = Lab(tmp_path_factory.mktemp("workspace"))
    out = made.call("import_data", dict(name="Squad", origin="SYNTHETIC", **{k: str(files[k]) for k in ("exposures", "tests", "roster", "injuries")}))
    made.dataset = out["digest"]
    return made


# load ------------------------------------------------------------------------------------------------

def test_the_last_week_is_compared_with_the_athletes_own_earlier_weeks():
    weeks = np.array([100, 120, 0, 110, 130, 90])   # one week away is not a usual week
    load = np.zeros((3, 49))
    for row, last in enumerate((60, 115, 150)):
        load[row, 2::7] = [*weeks, last]
    load[2, 2] = np.nan   # an old unknown session costs that week only
    out = {r["athlete"]: r for r in monitor.loads(diary(load), ["P00", "P01", "P02"])["athletes"]}
    assert [out[a]["state"] for a in sorted(out)] == ["below", "within", "above"]
    assert (out["P00"]["usual"], out["P00"]["short"], out["P00"]["weeks"], out["P02"]["weeks"]) == (110, 50, 5, 4)


def test_an_unknown_session_this_week_leaves_the_athlete_out():
    load = np.full((2, 49), 10.0)
    load[0, -1] = np.nan
    out = monitor.loads(diary(load), ["P00", "P01"])
    assert [x["athlete"] for x in out["left_out"]] == ["P00"] and [x["athlete"] for x in out["athletes"]] == ["P01"]


# after a match ------------------------------------------------------------------------------------------

def _matches(rng, dip, players=16, weeks=20):
    match = np.zeros((players, weeks * 7))
    match[:, 5::7] = 90
    match[:, 0] = 1   # a cameo is not a match
    tests = {}
    for i in range(players):
        days = [d for d in range(7, weeks * 7) if (d - 5) % 7 in (0, 1, 2, 5)]
        level = rng.normal(40, 5)
        values = [level * (1 + dip.get((d - 5) % 7, 0) / 100 + rng.normal(0, 0.03)) for d in days]
        tests[f"P{i:02d}"] = [START + timedelta(d) for d in days], np.array(values), None
    return diary(np.ones_like(match), match=match), tests


def test_the_dip_after_a_match_is_recovered_with_honest_intervals():
    inside, truth = 0, {1: -6.0, 2: -3.0}
    for seed in range(60):
        d, tests = _matches(np.random.default_rng(seed), truth)
        out = monitor.after_match(d, tests, list(tests), 45, 7)
        rows = {r["days"]: r for r in out["rows"]}
        assert set(rows) == {1, 2, 5} and out["reference"] == 5   # tests on a match day are not used
        inside += sum(rows[k]["low95"] < v < rows[k]["high95"] for k, v in truth.items())
    assert 0.90 <= inside / 120 <= 0.99


def test_recovery_needs_tests_on_different_days():
    d, tests = _matches(np.random.default_rng(1), {}, players=2)
    with pytest.raises(Refusal, match="3 athletes"):
        monitor.after_match(d, tests, list(tests), 45, 7)


# real change ---------------------------------------------------------------------------------------------

def test_false_flags_stay_near_one_in_twenty_when_nothing_changed():
    rng, flags, count = np.random.default_rng(3), 0, 0
    for _ in range(150):
        noise = 40 * 0.04 * np.sqrt(1 / rng.gamma(10, 1 / 10, size=(20, 1)))   # athletes differ in noise
        out = monitor.real_change(records(rng.normal(40, noise, (20, 9))), [f"P{i:02d}" for i in range(20)], 1, 8, 5)
        flags += sum(r["low95"] > 0 or r["high95"] < 0 for r in out["athletes"])
        count += 20
    assert out["expected_false"] == 1.0
    assert 0.035 <= flags / count <= 0.065


def test_a_change_is_seen_as_often_as_promised():
    rng, seen = np.random.default_rng(4), 0
    for _ in range(60):
        values = rng.normal(40, 1.2, (20, 12))
        values[:, -4:] *= 1.05
        out = monitor.real_change(records(values), [f"P{i:02d}" for i in range(20)], 4, 8, 5)
        seen += sum(r["low95"] > 0 for r in out["athletes"])
    promised = next(t["chance_seen"] for t in out["testing"] if t["tests"] == 4)
    assert abs(seen / 1200 - promised) < 0.06


def test_a_verdict_says_no_more_than_its_interval():
    assert [monitor.verdict(*x, 5) for x in ((1, 9), (6, 9), (-9, -1), (-9, -6), (-2, 3), (-8, 2))] == [
        "higher", "higher, enough to matter", "lower", "lower, enough to matter", "no change that matters", "cannot tell"]


def test_few_tests_borrow_the_squads_noise():
    variance, df = np.array([3.0, 9.0, 8.0, 10.0, 11.0, 9.5]), np.array([3.0, 40, 40, 40, 40, 40])
    new, more, squad = monitor.shrink(variance, df)
    assert new[0] > 5 and abs(new[1] - 9) < 1.5 and (more > df).all() and 7 < squad < 11


# programmes ----------------------------------------------------------------------------------------------

def _programme(rng, effect, spread=0.0, groups=(12, 12)):
    n = sum(groups)
    level, followed = rng.normal(40, 4, n), np.arange(n) < groups[0]
    change = 2 + followed * (effect + rng.normal(0, spread, n) if spread else effect)   # everyone gains 2 %
    out = {}
    for i in range(n):
        out[f"P{i:02d}"] = [START + timedelta(d) for d in (0, 3, 60, 63)], np.r_[level[i] * (1 + rng.normal(0, .02, 2)), level[i] * (1 + change[i] / 100 + rng.normal(0, .02, 2))], None
    return out, [f"P{i:02d}" for i in range(groups[0])], [f"P{i:02d}" for i in range(groups[0], n)]


ASK = dict(dataset="x", metric="CMJ_HEIGHT", who={}, start=START + timedelta(7), end=START + timedelta(64))


def test_a_programme_effect_excludes_what_the_others_gained_too():
    inside, mean = 0, []
    for seed in range(200):
        out = monitor.programme(*_programme(np.random.default_rng(seed), 4.0), monitor.Programme(**ASK))
        inside, mean = inside + (out["effect"]["low95"] < 4 < out["effect"]["high95"]), [*mean, out["effect"]["mean"]]
    assert abs(np.mean(mean) - 4) < 0.25 and 0.92 <= inside / 200 <= 0.98


def test_individual_response_is_the_spread_beyond_the_other_group():
    sd = lambda spread: np.median([monitor.programme(*_programme(np.random.default_rng(s), 4.0, spread, (60, 60)), monitor.Programme(**ASK))["response"]["sd"] for s in range(40)])  # noqa: E731
    assert abs(sd(4.0) - 4) < 0.6 and abs(sd(0.0)) < 1.2


def test_without_others_there_is_a_change_but_no_effect():
    tests, treated, _ = _programme(np.random.default_rng(1), 4.0)
    out = monitor.programme(tests, treated, [], monitor.Programme(**ASK))
    assert not out["compared"] and out["response"] is None
    with pytest.raises(Refusal, match="At least 4 athletes"):
        monitor.programme(tests, treated[:3], [], monitor.Programme(**ASK))


# availability ----------------------------------------------------------------------------------------------

def elite(days=300, players=25):
    """The published season: about 215 training sessions and 60 matches a player squad of 25."""
    training, match = np.zeros((players, days)), np.zeros((players, days))
    for d in range(days):
        if d % 5 == 4:
            match[:11, d] = 90
        elif d % 10 != 0:
            training[:, d] = 75
    return diary(training * 6 + match * 8, training, match)


def seasons(d, ahead, **k):
    return [dict(dict(name="As usual", matches=[d.now + timedelta(x) for x in range(ahead) if x % 5 == 4]), **k)]


def simulate(d, ahead, found=data.NO_INJURIES, groups=None, **k):
    k = dict(seasons=seasons(d, ahead)) | k
    return availability.simulate(d, found, d.athletes, groups or {}, availability.Availability(dataset="x", on=d.now + timedelta(ahead), **k))


def test_published_rates_reproduce_the_published_absence():
    d = elite()
    # a short record, so that the published rate speaks
    short = monitor.Diary(d.athletes, d.start, d.load[:, :14], d.training[:, :14], d.match[:, :14])
    out = simulate(short, 300)
    away = 1 - out["seasons"][0]["available"]["mean"] / 25
    assert 0.07 < away < 0.15   # reported: 11.2 % of training and 11.3 % of matches missed, SD 4.3 between teams
    hours = {"training": out["hours"]["training_week"] * 240 / 7, "match": out["hours"]["match"] * 60}
    expected = sum(out["rates"][s]["mean"] / 1000 * hours[s] for s in hours)
    assert 0.82 < out["seasons"][0]["injuries"]["mean"] / expected < 0.98   # those who are out are not exposed


def test_a_long_record_outweighs_the_published_rate():
    d = elite(900)
    rows = [dict(athlete=f"P{k % 25:02d}", date=START + timedelta(4 + 9 * k), returned=START + timedelta(14 + 9 * k), setting="training", kind="Calf", row=k) for k in range(90)]
    found = pl.DataFrame(rows, schema=data.NO_INJURIES.schema)
    record = availability.record(d, found, d.athletes)["settings"][0]
    assert record["injuries"] == 90 and record["days_lost"] == 900 and record["low95"] < record["rate"] < record["high95"]
    out = simulate(d, 30, found)
    assert abs(out["rates"]["training"]["mean"] / record["rate"] - 1) < 0.1
    assert out["rates"]["match"]["mean"] < 10   # no match injury in many hours


def test_open_injuries_start_out_and_a_recorded_return_is_kept():
    d = elite(60)
    rows = [dict(athlete="P00", date=d.now - timedelta(3), returned=d.now + timedelta(10), setting="match", kind="Ankle", row=2),
            dict(athlete="P01", date=d.now - timedelta(20), returned=None, setting="training", kind="Calf", row=3)]
    out = simulate(d, 20, pl.DataFrame(rows, schema=data.NO_INJURIES.schema), seasons=[dict(name="Rest", training=0)])
    mean = out["seasons"][0]["timeline"]["mean"]
    assert mean[0] < 23.5 and 23 < mean[9] < 24 and mean[10] > mean[9] + 0.99
    assert out["seasons"][0]["injuries"]["mean"] == 0   # nobody trains or plays


def test_seasons_share_their_luck_and_a_programme_may_do_nothing():
    d = elite(200)
    usual = seasons(d, 60)[0]
    out = simulate(d, 60, seasons=[usual, dict(usual, name="Same again"), dict(usual, name="With a programme", programme=True)])
    same, programme = (s["against_first"] for s in out["seasons"][1:])
    assert same["mean"] == 0 and same["fewer"] == 0.5
    assert programme["mean"] < 0 and 0.6 < programme["fewer"] < 0.9


def test_fewer_matches_cost_fewer_days_and_small_groups_run_short_sooner():
    d = elite(200)
    busy = seasons(d, 60)[0]
    out = simulate(d, 60, seasons=[busy, dict(name="Half", matches=busy["matches"][::2])], groups={a: "Few" if i < 3 else "Many" for i, a in enumerate(d.athletes)})
    assert out["seasons"][1]["against_first"]["mean"] < 0
    groups = {g["group"]: g for g in out["seasons"][0]["groups"]}
    assert groups["Few"]["need"] == 2 and groups["Few"]["short"] > groups["Everyone"]["short"]


def test_availability_is_never_about_one_person(lab):
    assert set(lab.call("availability", dict(dataset=lab.dataset, on="2026-08-15", seasons=[dict(name="Usual")]))["result"]["seasons"][0]) == {
        "name", "matches", "injuries", "days_lost", "available", "timeline", "groups", "against_first"}
    with pytest.raises(Refusal, match="not a person"):
        lab.call("availability", dict(dataset=lab.dataset, on="2026-08-15", who=dict(athletes=["P01"]), seasons=[dict(name="Usual")]))
    with pytest.raises(Refusal, match="own record"):
        lab.call("availability", dict(dataset=lab.dataset, on="2026-08-15", rates="own", who=dict(where=dict(role=["Starter"])), seasons=[dict(name="Usual")]))


# return -----------------------------------------------------------------------------------------------------

def back_from_injury():
    load = np.zeros((1, 140))
    load[0, [d for d in range(140) if d % 7 in (0, 2, 4)]] = 100
    load[0, 90:120] = 0
    found = pl.DataFrame([dict(athlete="P00", date=START + timedelta(90), returned=START + timedelta(120), setting="match", kind="Calf", row=2)], schema=data.NO_INJURIES.schema)
    return diary(load), found


def ask(d, ramps, days=28, **k):
    return comeback.Comeback(**dict(dict(dataset="x", athlete="P00", match=d.now + timedelta(days), ramps=ramps), **k))


def test_a_ramp_climbs_to_the_athletes_usual_week():
    d, found = back_from_injury()
    out = comeback.plan(d, found, {}, ask(d, [dict(name="Slow", first=0.4, weeks=4), dict(name="At once", first=1, weeks=0)], 42))
    assert (out["usual_week"], out["sessions_a_week"], out["days_away"], out["basis"]) == (300, 3, 30, "injury file")
    slow, once = out["options"]
    assert np.allclose(slow["weeks"], [0.4, 0.55, 0.7, 0.85, 1, 1]) and np.isclose(sum(slow["dose"][:7]), 120) and np.isclose(sum(slow["dose"][-7:]), 300)
    assert np.isclose(slow["four_weeks"], (0.7 + 0.85 + 1 + 1) / 4) and once["four_weeks"] == 1 and once["rebuilt"] < slow["rebuilt"]
    assert slow["sessions"] == 18 + int((d.load[0, 120:] > 0).sum())


def test_time_away_is_found_without_an_injury_file():
    d, found = back_from_injury()
    out = comeback.plan(d, data.NO_INJURIES, {}, ask(d, [dict(name="Slow")]))
    assert out["days_away"] in (30, 31, 32, 33) and "without training" in out["basis"]
    steady = diary(np.tile([100, 0], (1, 70)))
    with pytest.raises(Refusal, match="No time away"):
        comeback.plan(steady, data.NO_INJURIES, {}, ask(steady, [dict(name="Slow")]))


def test_tests_are_set_against_the_athletes_own_level_before():
    d, found = back_from_injury()
    dates = [START + timedelta(x) for x in (*range(40, 90, 7), 125, 132)]
    values = np.r_[np.random.default_rng(2).normal(40, 0.6, 8), 34.0, 34.4]
    row = comeback.plan(d, found, {"CMJ_HEIGHT": {"P00": (dates, values, None)}}, ask(d, [dict(name="Slow")]))["levels"][0]
    assert 83 < row["percent"] < 88 and row["high95"] < 95 and row["chance_near"] < 0.05 and row["tests_before"] == 8


# governed interface --------------------------------------------------------------------------------------------

def test_injury_rows_that_cannot_be_used_are_listed():
    rows = [("P01", "2026-01-05", "2026-01-15", "Match"), ("P01", "2026-01-05", "", "match"), ("P02", "2026-02-01", "2026-01-01", "training"), ("P02", "2026-02-01", None, "gym"),
            ("P03", "yesterday", "", ""), ("P99", "2026-02-01", "", ""), ("P03", "2026-02-01", "soon", "")]
    frame = pl.DataFrame(rows, schema=["player", "injury_date", "return_date", "setting"], orient="row")
    table, aside = data.normalise_injuries(frame, data.propose_mapping(frame, "injuries"), {"P01", "P02", "P03"})
    assert table["setting"].to_list() == ["match", "other"] and table["returned"].to_list() == [date(2026, 1, 15), None]
    assert [x["row"] for x in aside] == [3, 4, 6, 7, 8]


REQUESTS = dict(load_check={}, after_match=dict(metric="CMJ_HEIGHT"), real_change=dict(metric="CMJ_HEIGHT"),
                programme=dict(metric="CMJ_HEIGHT", who=dict(where=dict(position=["Midfielder"])), against=dict(where=dict(position=["Winger", "Striker"])), start="2026-04-01", end="2026-06-01"),
                availability=dict(on="2026-08-15", group_by="position", seasons=[dict(name="Usual", matches=["2026-07-25"])]),
                return_plan=dict(athlete="P12", match="2026-08-15", ramps=[dict(name="Four weeks")]))


@pytest.mark.parametrize("name", REQUESTS)
def test_every_result_replays_and_exports(lab, tmp_path, name):
    out = lab.call(name, dict(dataset=lab.dataset, **REQUESTS[name]))
    assert out["origin"] == "SYNTHETIC" and out["limits"]
    assert lab.call("replay", dict(digest=out["digest"]))["matches"]
    assert lab.call("export", dict(digest=out["digest"], path=str(tmp_path / "x.zip")))["objects"] == 2
    json.dumps(CAPABILITIES[name][0].model_json_schema())


def test_groups_in_a_programme_may_not_overlap(lab):
    with pytest.raises(Refusal, match="both groups"):
        lab.call("programme", dict(dataset=lab.dataset, metric="CMJ_HEIGHT", who={}, against={}, start="2026-04-01", end="2026-06-01"))
