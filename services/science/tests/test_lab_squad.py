"""Squad scenarios and match-day comparisons against closed forms, single-athlete runs and known synthetic truth."""
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest
from scipy.stats import norm

from dynamis_science.lab import data, guide, simulate, squad, synthetic
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal
from dynamis_science.lab.squad import PlanSpec, Rule, SquadScenario, Who

ROSTER = pl.DataFrame(dict(athlete=["a", "b", "c", "d"], position=["GK", "CB", "CB", None], body_mass=[80.0, 90.0, 70.0, None], minutes=[0, 90, 45, None]))
ALL = ["a", "b", "c", "d"]


def member(name="b", mean=40.0, sd=1.0, a=0.0, count=4000, dose="session_rpe", now=date(2026, 8, 3), seed=0):
    z, flat = np.random.default_rng(seed), np.zeros(count)
    draws = simulate.Draws(100, flat + 38, flat + 8, flat, flat + 1e-9, z.normal(mean, sd, count), flat + a, flat, flat, flat, flat)
    return squad.Member(name, "CMJ_HEIGHT", name, draws, "own", 100.0, (200.0, 0.0, 200.0, 0.0, 300.0, 0.0, 0.0), now, dose, mean)


@pytest.fixture(scope="module")
def ready(tmp_path_factory):
    files = synthetic.generate_squad(tmp_path_factory.mktemp("source"), positions={"Centre back": (3, 85, 39.0), "Winger": (3, 72, 41.0)}, noise_scale=0.6)
    lab = Lab(tmp_path_factory.mktemp("lab") / "workspace")
    dataset = lab.call("import_data", dict(name="Squad", origin="SYNTHETIC", **{k: str(files[k]) for k in ("exposures", "tests", "roster")}))["digest"]
    jobs = [dict(dataset=dataset, athlete=f"P{i:02d}", metric=m, dose="session_rpe", draws=1000) for m in ("CMJ_HEIGHT", "IMTP_PEAK_FORCE") for i in range(1, 7)]
    with ThreadPoolExecutor(3) as pool:
        twins = list(pool.map(lambda job: Lab(lab.store.folder).call("calibrate", job), jobs))
    return lab, twins


def digests(twins, metric="CMJ_HEIGHT"):
    return [t["digest"] for t in twins if t["metric"] == metric]


def on(twins, days):
    return (date.fromisoformat(twins[0]["now"]) + timedelta(days)).isoformat()


# choosing and grouping -------------------------------------------------------------------------------

def test_choose_by_name_category_and_number():
    assert squad.select(ROSTER, ALL, Who()) == ALL
    assert squad.select(ROSTER, ALL, Who(where={"position": ["CB"]})) == ["b", "c"]
    assert squad.select(ROSTER, ALL, Who(where={"position": ["CB"], "body_mass": (60, 75)})) == ["c"]
    assert squad.select(ROSTER, ALL, Who(where={"minutes": ["90"]})) == ["b"]
    for who, words in ((Who(athletes=["z"]), "no calibrated model"), (Who(where={"club": ["x"]}), "no column"), (Who(where={"position": (1, 2)}), "not a number")):
        with pytest.raises(Refusal, match=words):
            squad.select(ROSTER, ALL, who)


def test_groups_keep_unrecorded_athletes_visible():
    assert squad.group(ROSTER, ALL, "position", None) == dict(a="GK", b="CB", c="CB", d="Not recorded")
    assert squad.group(ROSTER, ALL, "body_mass", [75, 85]) == dict(a="75 to under 85", b="85 and over", c="under 75", d="Not recorded")
    assert squad.group(ROSTER, ALL, "body_mass", None)["a"] == "80 and over"  # split at the median


# plans -----------------------------------------------------------------------------------------------

def test_match_plan_uses_own_minutes_rest_days_and_first_matching_rule():
    now = date(2026, 8, 3)  # a Monday
    match = [now + timedelta(2), now + timedelta(3)]
    scenario = SquadScenario(name="Cup", plan=PlanSpec(), rules=[Rule(who=Who(athletes=["b", "elsewhere"]), plan=PlanSpec(matches=match, minutes="minutes", match_rpe=8, rest_after=1)),
                                                                Rule(who=Who(where={"position": ["CB"]}), plan=PlanSpec(volume=0.5))])
    assert squad.build_plan(member("b"), scenario, ROSTER, now, now + timedelta(7)).dose == (200, 0, 720, 720, 0, 0, 0)  # back-to-back matches are both played
    assert squad.build_plan(member("c"), scenario, ROSTER, now, now + timedelta(7)).dose == (100, 0, 100, 0, 150, 0, 0)
    assert squad.build_plan(member("a"), scenario, ROSTER, now, now + timedelta(7)).dose == (200, 0, 200, 0, 300, 0, 0)
    with pytest.raises(Refusal, match="session RPE"):
        squad.build_plan(member("b", dose="volume_load"), scenario, ROSTER, now, now + timedelta(7))
    with pytest.raises(Refusal, match="has no 'minutes'"):
        squad.build_plan(member("d"), SquadScenario(name="x", plan=PlanSpec(matches=match, minutes="minutes")), ROSTER, now, now + timedelta(7))


def test_athlete_whose_records_end_early_keeps_the_usual_week_until_the_plan_starts():
    now = date(2026, 8, 3)
    off = SquadScenario(name="Off", plan=PlanSpec(volume=0, adherence=0.5))
    plan = squad.build_plan(member("b", now=now), off, ROSTER, now + timedelta(3), now + timedelta(7))
    assert plan.dose == (200, 0, 200, 0, 0, 0, 0) and plan.begins == 3
    twin = member("b", now=now, sd=0.0, a=1.0)
    usual, half = (squad.paths([twin], [s], ROSTER, now + timedelta(3), now + timedelta(4), 1)[0] for s in (SquadScenario(name="x"), off))
    assert np.allclose(usual, half) and np.ptp(half) < 1e-6   # what is already past is not thinned by the plan's adherence


def test_usual_week_starts_on_monday_and_keeps_the_mean():
    dose = np.zeros(70)
    dose[np.arange(70) % 7 == 1] = 70.0                       # day 0 is a Thursday, so doses fall on Fridays
    week = simulate.usual_week(dose, now_weekday=(3 + 70) % 7)
    assert week == (0, 0, 0, 0, 70, 0, 0)


# arithmetic ------------------------------------------------------------------------------------------

def test_chance_of_being_best_matches_the_normal_closed_form():
    rng = np.random.default_rng(1)
    score = np.array([rng.normal(1.0, 1.0, 200_000), rng.normal(0.0, 2.0, 200_000)])
    first, second = squad.ranking(score, 1)
    assert first["chance_top"] == pytest.approx(norm.cdf(1 / np.sqrt(5)), abs=0.005)
    assert first["chance_top"] + second["chance_top"] == pytest.approx(1)
    d, s = 1.0, np.sqrt(5)  # expected shortfall of the first: E[max(second - first, 0)]
    assert first["shortfall"] == pytest.approx(s * norm.pdf(d / s) - d * norm.cdf(-d / s), abs=0.01)


def test_counts_below_usual_and_weight_stability():
    value = np.array([[90.0, 96, 80, 100], [40, 40, 50, 30]])
    chance, count = squad.below_usual(value, np.array([100.0, 40.0]), 5)
    assert chance.tolist() == [0.5, 0.25] and count == [0.25, 0.75, 0.0]
    better_everywhere = np.array([[2.0, 0, 0], [2.0, 0, 1]])
    assert squad.weight_stability(better_everywhere, 1, 1).tolist() == [1, 0, 0]
    split = squad.weight_stability(np.array([[1.0, 0], [0, 1.0]]), 1, 1)   # each is best on one outcome
    assert split == pytest.approx([0.5, 0.5], abs=0.06)


def test_ranks_match_a_plain_loop():
    score = np.random.default_rng(2).normal(size=(7, 300))
    ranks = np.array([[1 + sum(other > score[i, k] for other in score[:, k]) for k in range(300)] for i in range(7)])
    for i, row in enumerate(squad.ranking(score, 3)):
        assert row["chance_top"] == pytest.approx((ranks[i] <= 3).mean()) and row["expected_rank"] == pytest.approx(ranks[i].mean())
    with pytest.raises(Refusal):
        squad.ranking(score, 7)


def test_identical_athletes_are_equally_likely_and_not_locked_together():
    twins = [member(n) for n in "abcd"]                      # the same stored draws, as when every model uses seed 1
    value = squad.paths(twins, [SquadScenario(name="Hold")], ROSTER, date(2026, 8, 3), date(2026, 8, 10), 1)[0][0]
    assert np.abs(np.corrcoef(value) - np.eye(4)).max() < 0.06
    assert [r["chance_top"] for r in squad.ranking(value, 1)] == pytest.approx([0.25] * 4, abs=0.03)


def test_group_effect_weighs_athletes_equally_not_by_size():
    small, large = member("a", mean=20.0, a=2.0), member("b", mean=80.0, a=8.0)
    names = [SquadScenario(name="Hold"), SquadScenario(name="More", plan=PlanSpec(volume=1.5))]
    value = squad.paths([small, large], names, ROSTER, date(2026, 8, 3), date(2026, 8, 31), 1)[0]
    result = squad.contrasts(value, [small, large], ["Hold", "More"], "Hold", {"a": "g", "b": "g"})
    one, two = (row["scenarios"][1]["percent"]["mean"] for row in result["athletes"])
    assert one == pytest.approx(two) and one > 0
    assert result["groups"][1]["scenarios"][1]["percent"]["mean"] == pytest.approx((one + two) / 2)
    assert result["groups"][0]["scenarios"][1]["likely_higher"] == 2


# governed use ----------------------------------------------------------------------------------------

def test_timeline_ends_at_the_group_result_and_single_days_can_be_edited(ready):
    lab, twins = ready
    day = on(twins, 3)
    plans = [dict(name="Hold"), dict(name="Edited", plan=dict(days={day: 0.5}))]
    out = lab.call("squad", dict(twins=digests(twins), scenarios=plans, reference="Hold", on=on(twins, 7), accept_exploratory=True))["result"]
    everyone = next(g for g in out["groups"] if g["group"] == "Everyone")["scenarios"][1]["percent"]
    hold, edited = out["timeline"]
    assert edited["difference"]["mean"][-1] == pytest.approx(everyone["mean"], rel=1e-6) and edited["difference"]["high95"][-1] == pytest.approx(everyone["high95"], rel=1e-6)
    assert [round(e / h, 6) if h else None for h, e in zip(hold["load"], edited["load"])] == [0.5 if d == 3 else 1.0 if h else None for d, h in enumerate(hold["load"])]
    assert np.allclose(edited["difference"]["mean"][:4], 0)   # the edited session is on day 3, so it shows from day 4


def test_squad_contrast_agrees_with_the_single_athlete_run(ready):
    lab, twins = ready
    trained = [t for t in twins if t["status"] == "SUPPORTED" and t["metric"] == "CMJ_HEIGHT"]
    assert trained
    names = [dict(name="Hold"), dict(name="Taper", plan=dict(taper_days=7, taper_cut=0.4))]
    out = lab.call("squad", dict(twins=digests(twins), scenarios=names, reference="Hold", on=on(twins, 21), group_by="position", accept_exploratory=True))
    assert {r["athlete"] for r in out["result"]["athletes"]} | {r["athlete"] for r in out["left_out"]} == {f"P{i:02d}" for i in range(1, 7)}
    t = trained[0]
    start = date.fromisoformat(t["now"]).weekday()
    dose = [list(simulate.block("x", t["usual_week"], 21, start, **k).dose) for k in ({}, dict(taper_days=7, taper_cut=0.4))]
    alone = lab.call("simulate", dict(twin=t["digest"], reference="Hold", scenarios=[dict(name="Hold", dose=dose[0]), dict(name="Taper", dose=dose[1])], accept_exploratory=True))
    expected = next(s for s in alone["summary"]["rows"] if s["scenario"] == "Taper")
    found = next(r for r in out["result"]["athletes"] if r["athlete"] == t["athlete"])["scenarios"][1]["difference"]
    assert found["mean"] == pytest.approx(expected["delta_mean"], abs=1e-3)
    assert (found["low95"], found["high95"]) == pytest.approx((expected["delta_low95"], expected["delta_high95"]), abs=0.02)
    assert lab.call("replay", dict(digest=out["digest"]))["matches"]


def test_athletes_without_a_training_signal_never_get_a_plan_effect_but_can_be_compared(ready):
    lab, twins = ready
    deaf = [t for t in twins if t["status"] != "SUPPORTED" and t["metric"] == "CMJ_HEIGHT"]
    assert deaf, "the synthetic squad should contain a non-responder"
    out = lab.call("squad", dict(twins=digests(twins), scenarios=[dict(name="Hold"), dict(name="Rest", plan=dict(volume=0.9))], reference="Hold", on=on(twins, 14), accept_exploratory=True))
    assert {t["athlete"] for t in deaf} <= {r["athlete"] for r in out["left_out"]}
    ranks = lab.call("rank", dict(twins=digests(twins), on=on(twins, 7), accept_exploratory=True))
    basis = {r["athlete"]: r["basis"] for r in ranks["outcomes"][0]["athletes"]}
    assert all(basis[t["athlete"]] == "tests" for t in deaf) and len(basis) == 6
    assert sum(r["chance_top"] for r in ranks["combined"]) == pytest.approx(1)
    assert ranks["meaning"].startswith("The expected level on that date: not one test result")
    assert lab.call("replay", dict(digest=ranks["digest"]))["matches"]


def test_the_chance_of_being_below_usual_is_withheld_and_older_records_say_so(ready, tmp_path):
    lab, twins = ready
    ranks = lab.call("rank", dict(twins=digests(twins), on=on(twins, 7), accept_exploratory=True, margin=2))
    assert ranks["withheld"][0]["output"] == "below_usual" and "chance_below" not in str(ranks) and "below_count" not in str(ranks)
    old = {k: v for k, v in lab.store.get(ranks["digest"]).items() if k != "withheld"}   # as saved before the withdrawal
    for outcome in old["outcomes"]:
        outcome["below_count"] = [1.0]
        for row in outcome["athletes"]:
            row["chance_below"] = 0.14
    saved = lab.store.put("rank", old, "rank/old")
    again = lab.call("replay", dict(digest=saved))
    assert again["matches"] and "withdrawn" in again["withdrawn"][0]
    assert squad.BELOW_WITHDRAWN in again["restrictions"]
    assert lab.store.get(saved)["outcomes"][0]["below_count"] == [1.0]   # history is flagged, never edited
    lab.call("export", dict(digest=saved, path=str(tmp_path / "old.zip")))
    with zipfile.ZipFile(tmp_path / "old.zip") as bundle:
        assert "Do not use" in bundle.read("summary.md").decode()


@pytest.mark.parametrize("field", ["below_count", "chance_below"])
def test_export_withdraws_legacy_probabilities_without_rewriting_history(tmp_path, field):
    lab = Lab(tmp_path / "workspace")
    outcome = {"athletes": [{"athlete": "P01", "chance_top": 1}]}
    if field == "below_count":
        outcome[field] = [0.2]
    else:
        outcome["athletes"][0][field] = 0.2
    original = {"origin": "SYNTHETIC", "environment": {}, "outcomes": [outcome]}
    digest = lab.store.put("rank", original, "rank/legacy")
    from dynamis_science.lab.session import Session
    view = Session(lab).body(digest)
    assert field not in str(view["outcomes"]) and view["withdrawn"] == [squad.BELOW_WITHDRAWN]
    archive = tmp_path / "legacy.zip"

    lab.call("export", {"digest": digest, "path": str(archive)})

    with zipfile.ZipFile(archive) as bundle:
        assert f"objects/rank-{digest}.json" not in bundle.namelist()
        view = json.loads(bundle.read(f"views/rank-{digest}.json"))
        assert view["source_digest"] == digest
        assert view["withdrawn"] == [squad.BELOW_WITHDRAWN]
        assert view["record"]["outcomes"] == [{"athletes": [{"athlete": "P01", "chance_top": 1}]}]
    assert lab.store.get(digest) == original


def test_several_outcomes_need_the_users_own_weights(ready):
    lab, twins = ready
    both = dict(twins=[t["digest"] for t in twins], on=on(twins, 7), accept_exploratory=True)
    with pytest.raises(Refusal, match="weight to every outcome"):
        lab.call("rank", both)
    out = lab.call("rank", dict(**both, weights=dict(CMJ_HEIGHT=1, IMTP_PEAK_FORCE=0), group_by="position"))
    alone = {r["athlete"]: r["chance_top"] for r in out["outcomes"][0]["athletes"]}
    assert {r["athlete"]: r["chance_top"] for r in out["combined"]} == alone  # a zero weight changes nothing
    scaled = lab.call("rank", dict(twins=digests(twins, "IMTP_PEAK_FORCE"), on=on(twins, 7), scale="mass", exponent=1.0, accept_exploratory=True))
    assert scaled["outcomes"][0]["athletes"][0]["mean"] < 80


def test_refusals_name_the_reason(ready):
    lab, twins = ready
    base = dict(twins=digests(twins), scenarios=[dict(name="Hold"), dict(name="Double", plan=dict(volume=2.5))], reference="Hold", on=on(twins, 28))
    with pytest.raises(Refusal, match="No chosen athlete can be simulated.*(above|does not improve)"):
        lab.call("squad", base)
    with pytest.raises(Refusal, match="Choose a date"):
        lab.call("squad", {**base, "on": twins[0]["start"]})
    with pytest.raises(Refusal, match="No athlete matches"):
        lab.call("squad", {**base, "who": dict(where=dict(position=["Striker"]))})
    with pytest.raises(Refusal, match="one outcome"):
        lab.call("squad", {**base, "twins": [t["digest"] for t in twins]})


def test_a_match_is_zero_lifting_not_a_missing_lift():
    row = dict(athlete="a", date=date(2026, 1, 1), status="performed", sets=None, reps=None, load_kg=None, minutes=90.0, rpe=8.0, row=0)
    schema = dict(sets=pl.Float64, reps=pl.Float64, load_kg=pl.Float64)
    for activity, missing in (("match", False), ("gym", True)):
        daily = data.daily_dose(pl.DataFrame([dict(**row, activity=activity)], schema_overrides=schema), "volume_load")
        assert daily["unresolved"].to_list() == [missing]


def test_roster_needs_one_row_per_athlete():
    frame = pl.DataFrame({"Player": ["a", "a"], "Body mass": ["80", "81"]})
    with pytest.raises(Refusal, match="exactly one row"):
        data.normalise_roster(frame, {"athlete": "Player"})
    table = data.normalise_roster(frame.with_columns(Player=pl.Series(["a", "b"])), {"athlete": "Player"})
    assert table["body_mass"].to_list() == [80.0, 81.0]


# assistant -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("question, capability, who, check", [
    ("4 matches in 2 weeks for the rotation players, with lighter training", "squad", dict(role=["Rotation"]), lambda r: r["scenarios"][1]["plan"]["volume"] == 0.7 and len(r["scenarios"][0]["plan"]["matches"]) == 4),
    ("7 day taper of 40% for P02 and P05", "squad", ["P02", "P05"], lambda r: (r["scenarios"][1]["plan"]["taper_days"], r["scenarios"][1]["plan"]["taper_cut"]) == (7, 0.4)),
    ("10% more volume for the wingers", "squad", dict(position=["Winger"]), lambda r: r["scenarios"][1]["plan"]["volume"] == pytest.approx(1.1)),
    ("20% less for players over 60 kg", "squad", dict(body_mass=(60, 1000)), lambda r: r["scenarios"][1]["plan"]["volume"] == pytest.approx(0.8)),
    ("who is best placed for the match", "rank", {}, lambda r: r["top"] == 3 and r["plan"]["plan"]["matches"] == []),
    ("what matters most for P02", "sensitivity", None, lambda r: r["weeks"] == 2),
])
def test_assistant_understands_players_groups_and_matches(ready, question, capability, who, check):
    lab, twins = ready
    team = guide.Squad({t["athlete"]: t["digest"] for t in twins if t["metric"] == "CMJ_HEIGHT"})
    proposal = guide.propose(lab, question, None, team=team)
    step, before = proposal.steps[0], len(lab.store.history())
    assert step.capability == capability and check(step.request) and len(lab.store.history()) == before
    if who is not None:
        assert step.request["who"] == (dict(athletes=who, where={}) if isinstance(who, list) else dict(athletes=[], where=who))
    if capability != "sensitivity":
        assert guide.approve(lab, proposal, accept_exploratory=True)[0]["digest"] and lab.store.events(1)[0]["actor"] == guide.ACTOR


@pytest.mark.parametrize("question, words", [
    ("will the wingers get injured", "outside"), ("which player is cleared to play", "outside"), ("7 day taper for goalkeepers", "nobody listed"), ("7 day taper for P99", "P99"), ("10% more volume for everyone except P02", "except"),
    ("10% more volume for the wingers but not P05", "but"), ("7 day taper with 4 matches", "one at a time"), ("10% more volume for P02 at 80 kg", "kilograms"),
    ("who is likely to get injured next month", "outside"), ("which players will be available after injury", "outside"), ("is P02 ready to return to play", "outside"), ("return plan for the wingers", "one athlete"), ("return plan except P02", "except"),
    ("availability over 60 weeks", "40 weeks"), ("who is fit to play", "outside"), ("is anyone overtraining", "outside"), ("10% more volume, effect on sprint", "sprint"), ("500% more volume for the wingers", "volume"),
    ("9 matches in 1 week for the wingers", "Only"), ("tell me a story", "did not understand"), ("200% less for the wingers", "more than 100%")])
def test_assistant_declines_what_it_cannot_support(ready, question, words):
    lab, twins = ready
    team = guide.Squad({t["athlete"]: t["digest"] for t in twins if t["metric"] == "CMJ_HEIGHT"})
    with pytest.raises(Refusal, match=words):
        guide.propose(lab, question, None, team=team)


@pytest.mark.parametrize("question, capability, check", [
    ("how many will be available over 6 weeks", "availability", lambda r: len(r["seasons"]) == 2 and r["seasons"][1]["programme"]),
    ("what would a prevention programme be worth with one match a week", "availability", lambda r: len(r["seasons"][0]["matches"]) == 8),
    ("how often are we injured", "availability", lambda r: r["who"] == dict(athletes=[], where={})), ("who did too much this week", "load_check", lambda r: r["weeks"] == 8),
    ("which wingers have really changed", "real_change", lambda r: r["who"]["where"] == dict(position=["Winger"])), ("recovery after a match in peak pull force", "after_match", lambda r: r["metric"] == "IMTP_PEAK_FORCE"),
    ("rebuild the load of P05 in 3 weeks", "return_plan", lambda r: r["athlete"] == "P05" and r["ramps"][0]["weeks"] == 3)])
def test_assistant_finds_answers_in_the_records(ready, question, capability, check):
    from dynamis_science.lab.lab import CAPABILITIES
    lab, twins = ready
    step = guide.propose(lab, question, None, team=guide.Squad({t["athlete"]: t["digest"] for t in twins if t["metric"] == "CMJ_HEIGHT"})).steps[0]
    assert step.capability == capability and check(CAPABILITIES[capability][0].model_validate(step.request).model_dump(mode="json")), step.request


def test_assistant_reads_dates_outcomes_and_counts(ready):
    lab, twins = ready
    models = {m: {t["athlete"]: t["digest"] for t in twins if t["metric"] == m} for m in ("CMJ_HEIGHT", "IMTP_PEAK_FORCE")}
    team = guide.Squad(models["CMJ_HEIGHT"], models=models, now=date.fromisoformat(twins[0]["now"]))
    soon = guide.propose(lab, "10% more volume in 7 days", None, team=team)
    assert soon.steps[0].request["on"] == on(twins, 7)
    pull = guide.propose(lab, "4 day taper in 10 days for peak pull force", None, team=team)
    assert pull.steps[0].request["twins"] == list(models["IMTP_PEAK_FORCE"].values()) and "peak pull force" in pull.understood
    assert pull.scenarios[1].plan.taper_days == 4 and pull.steps[0].request["on"] == on(twins, 10)
    for asked in ("how many players will be below usual after 4 matches", "who will be under their usual"):
        with pytest.raises(Refusal, match="withdrawn"):
            guide.propose(lab, asked, None, team=team)
    assert guide.propose(lab, "7 day taper for players under 75 kg", None, team=team).steps
    named = guide.propose(lab, "7 day taper for P02 and P05", None, team=team).understood
    assert "P02 and P05" in named and "jump height" in named and f"{date.fromisoformat(on(twins, 14)):%d %B}" in named


def test_who_is_best_needs_a_measure_with_a_known_direction():
    from dynamis_science.lab.lab import _more_is_better
    _more_is_better("CMJ_HEIGHT")
    with pytest.raises(Refusal, match="higher SPRINT_10M is better"):
        _more_is_better("SPRINT_10M")


# plan maps, session values and forecasts ----------------------------------------------------------------

def test_a_plan_map_agrees_with_full_simulation_and_with_the_limits_of_each_athlete(ready):
    lab, twins = ready
    ask = dict(twins=digests(twins), on=on(twins, 14), accept_exploratory=True)
    out = lab.call("squad_sweep", ask | dict(x=dict(name="taper_days", values=[0, 5, 10]), y=dict(name="taper_cut", values=[0.3, 0.8])))
    plans = [dict(name="Base")] + [dict(name=f"{d} {c}", plan=dict(taper_days=d, taper_cut=c)) for c in (0.3, 0.8) for d in (0, 5, 10)]
    for part in (plans[:4], [plans[0], *plans[4:]]):
        full = lab.call("squad", ask | dict(scenarios=part, reference="Base"))["result"]["groups"][0]["scenarios"][1:]
        row = out["result"]["cells"][0 if part is not None and part[1]["name"].endswith("0.3") else 1]
        for cell, s in zip(row, full):
            for key in ("mean", "low95", "high95"):
                assert cell[key] == pytest.approx(s["percent"][key], abs=1e-8)
            assert cell["chance_higher"] == pytest.approx(s["chance_higher"], abs=0.01)
    members, stored, roster = lab.members(digests(twins))
    start = squad.first_day(members)
    kept = [m for m in members if m.athlete not in {x["athlete"] for x in out["left_out"]}]
    for j, c in enumerate((0.3, 0.8)):
        for i, d in enumerate((0, 5, 10)):
            plan = SquadScenario(name="v", plan=PlanSpec(taper_days=d, taper_cut=c))
            beyond = [any(f["code"] == "OUTSIDE_DOSE_RANGE" for f in lab.limits(stored[m.digest], [squad.build_plan(m, plan, roster, start, date.fromisoformat(ask["on"]))])) for m in kept]
            assert out["result"]["cells"][j][i]["beyond"] == sum(beyond)
    assert lab.call("replay", dict(digest=out["digest"]))["matches"]


def test_a_session_is_worth_the_difference_between_doing_and_missing_it(ready):
    lab, twins = ready
    ask = dict(twins=digests(twins), on=on(twins, 7), accept_exploratory=True)
    out = lab.call("session_value", ask)["result"]["days"]
    assert out and all(d["load"] > 0 for d in out)
    first = out[0]
    without = dict(name="Without", plan=dict(days={first["date"]: 0}))
    full = lab.call("squad", ask | dict(scenarios=[without, dict(name="With")], reference="Without"))["result"]["groups"][0]["scenarios"][1]
    assert first["mean"] == pytest.approx(full["percent"]["mean"], abs=1e-8) and first["low95"] == pytest.approx(full["percent"]["low95"], abs=1e-8)


def test_a_forecast_ends_where_the_athletes_end(ready):
    lab, twins = ready
    out = lab.call("forecast", dict(twins=digests(twins), on=on(twins, 7)))
    ranks = {a["athlete"]: a["mean"] for a in lab.call("rank", dict(twins=digests(twins), on=on(twins, 7)))["outcomes"][0]["athletes"]}
    assert len(out["result"]["days"]) == 7
    for a in out["result"]["athletes"]:
        assert a["mean"] == pytest.approx(ranks[a["athlete"]], abs=0.35)      # other random numbers, same expectation
    assert out["result"]["days"][-1]["mean"] == pytest.approx(np.mean([a["mean"] for a in out["result"]["athletes"]]), abs=1e-3)


def test_plan_maps_refuse_what_they_cannot_answer(ready):
    lab, twins = ready
    ask = dict(twins=digests(twins), on=on(twins, 7), x=dict(name="taper_days", values=[1, 2]))
    for more, words in ((dict(x=dict(name="taper_days", values=[1.5])), "whole"), (dict(y=dict(name="taper_days", values=[1])), "two different"),
                        (dict(x=dict(name="taper_cut", values=[2])), "outside what a plan allows"), (dict(plan=dict(name="a", plan=dict(adherence=0.8))), "carried out in full")):
        with pytest.raises(Refusal, match=words):
            lab.call("squad_sweep", ask | more)
