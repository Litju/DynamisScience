"""Registered experiments: the draw, the power, the exact test, and what happens when the registration was not followed."""
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest
from scipy import stats

from dynamis_science.lab import experiment as ex
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal

ONE = dict(name="Heat", question="Does heat training raise power?", design="one person", conditions=["Cool", "Heat"], persons=["R1"], pairs=8, outcome="power", unit="W", smallest=5, noise=4)
CROSS = ONE | dict(name="Cross", masking="assessor", washout_days=1, rest="Allow overnight recovery", design="crossover", persons=[f"P{i}" for i in range(12)], pairs=1, between=2.)
GROUPS = ONE | dict(name="Groups", design="groups", persons=[f"P{i}" for i in range(21)], pairs=1, between=10.)


def fill(plan, effect, rng, noise=4., between=0.):
    level = {}
    rows = [(p, n, c, level.setdefault(p, 300 + rng.normal(0, between)) + effect * (c == "Heat") + rng.normal(0, noise)) for p, n, c in plan["tables"][0]["rows"]]
    return pl.DataFrame(rows, schema=["who", "session", "given", "power"], orient="row")


COLUMNS = dict(who=dict(type="category", role="subject", unit=None), session=dict(type="integer", role="trial", unit=None), given=dict(type="category", role="condition", unit=None), power=dict(type="number", role="outcome", unit="W"))
ASK = ex.AnalyseExperiment(experiment="x", sheet="y", outcome="power", session="session", received="given", masking_confirmed=True)
FUTURE = "2020-01-01T00:00:00+00:00"


def judged(request, effect, rng, **more):
    plan = dict(request=request) | ex.register(ex.RegisterExperiment(**request))
    return ex.analyse(plan, fill(plan, effect, rng, **more), COLUMNS, ASK, FUTURE)


def test_chance_decides_and_the_draw_is_fair():
    cross = ex.register(ex.RegisterExperiment(**CROSS))["tables"][0]["rows"]
    assert sum(c == "Heat" for _, n, c in cross if n == 1) == 6 and all({c for q, _, c in cross if q == p} == {"Cool", "Heat"} for p in CROSS["persons"])
    groups = [ex.register(ex.RegisterExperiment(**GROUPS, ) .model_copy(update=dict(seed=s)))["tables"][0]["rows"] for s in range(400)]
    assert all(sum(c == "Heat" for *_, c in g) == 10 for g in groups)
    share = np.mean([[c == "Heat" for *_, c in g] for g in groups], 0)
    assert np.all(np.abs(share - 10 / 21) < .1)
    assert ex.register(ex.RegisterExperiment(**CROSS)) == ex.register(ex.RegisterExperiment(**CROSS))


def test_power_is_what_simulation_finds():
    rng = np.random.default_rng(1)
    for request, more in ((ONE, {}), (CROSS, {}), (GROUPS | dict(smallest=12), dict(between=10.))):
        r = ex.RegisterExperiment(**request)
        plan = dict(request=request) | ex.register(r)
        sd, factor, df = ex.spread(r)
        t = (r.smallest + rng.normal(0, 1, 40000) * sd * factor) / (sd * factor * np.sqrt(rng.chisquare(df, 40000) / df))
        assert plan["power"] / 100 == pytest.approx(np.mean(np.abs(t) > stats.t.ppf(.975, df)), abs=.01)
    assert "too few" in ex.register(ex.RegisterExperiment(**ONE | dict(noise=9)))["reading"]


def test_sign_flip_tail_matches_rational_oracle_even_at_tiny_scales():
    from fractions import Fraction

    # One small, strictly positive difference must not be counted as zero.
    for d in (np.arange(1., 7.) * 2**-50, np.array([1., 2., 3., 4., 5., 2**-49]),
              np.array([.125, -.5, 1., .625, -.75, 0.])):
        exact = [Fraction(float(x)) for x in d]
        # A subset between zero and the positive total reduces the absolute sum.
        total = sum(exact)
        extreme = sum(not 0 < sum(x for j, x in enumerate(exact) if bits >> j & 1) < total
                      for bits in range(1 << len(d)))
        for scale in (1., -1., 2**45):
            assert ex.flip_p(d * scale, None) == extreme / 64


def test_sign_flip_sampled_tail_invariant_to_binary_units():
    d = np.arange(1., 21)
    tails = [ex.flip_p(d * scale, np.random.default_rng(42)) for scale in (1., 2**-60)]
    assert tails[0] == tails[1] and 0 < tails[0] < .001


def test_the_exact_test_counts_every_order():
    d = np.array([3., 1., 2., 5., 4., 2.5])
    assert ex.flip_p(d, None) == 2 / 64 and ex.flip_p(d * [1, 1, 1, 1, 1, -1], None) > .05
    assert ex.flip_p(np.arange(1., 21), np.random.default_rng(0)) < .001


def test_false_alarms_and_coverage_hold():
    rng, wrong, held = np.random.default_rng(3), {}, {}
    for name, request, more in (("one", ONE, {}), ("cross", CROSS, {}), ("groups", GROUPS, dict(between=10.))):
        out = [judged(request, 0, rng, **more)["tables"][0]["rows"][0] for _ in range(300)]
        wrong[name] = np.mean([q[4] < .05 for q in out])
        out = [judged(request, 6, rng, **more)["tables"][0]["rows"][0] for _ in range(300)]
        held[name] = np.mean([q[2] <= 6 <= q[3] for q in out])
    assert max(wrong.values()) < .085 and all(abs(v - .95) < .035 for v in held.values())


def test_a_clear_effect_may_be_called_one_only_if_the_draw_was_followed():
    rng, plan = np.random.default_rng(5), dict(request=CROSS) | ex.register(ex.RegisterExperiment(**CROSS))
    data = fill(plan, 12, rng)
    unverified = ex.analyse(plan, data, COLUMNS, ASK, FUTURE)
    assert not unverified["kept"] and "may not be read as an effect" in unverified["reading"]
    dated = data.with_columns(day=pl.lit(date(2020, 1, 1)) + pl.duration(days="session")), COLUMNS | dict(day=dict(type="date", role="time", unit=None))
    good = ex.analyse(plan, *dated, ASK, FUTURE)
    assert not ex.analyse(plan, *dated, ASK.model_copy(update=dict(masking_confirmed=False)), FUTURE)["kept"]
    reverse = dated[0].with_columns(day=pl.lit(date(2020, 2, 1)) - pl.duration(days="session"))
    assert not ex.analyse(plan, reverse, dated[1], ASK, FUTURE)["kept"]
    assert good["reading"].startswith("Heat gives") and good["kept"] and "All of that range is larger" in good["reading"]
    other = data.with_columns(given=pl.when(pl.int_range(0, len(data)) < 4).then(pl.lit("Heat")).otherwise("given"), power=pl.when(pl.int_range(0, len(data)) == 23).then(None).otherwise("power"))
    bad = ex.analyse(plan, other, COLUMNS, ASK, FUTURE)
    assert not bad["kept"] and "may not be read as an effect" in bad["reading"] and bad["tables"][2]["rows"][0][:3] == [24, 1, 2]
    dated = data.with_columns(day=pl.lit(date(2020, 1, 1)) + pl.duration(days="session")), COLUMNS | dict(day=dict(type="date", role="time", unit=None))
    assert not ex.analyse(plan, *dated, ASK, "2020-01-02T12:00:00+00:00")["kept"]
    assert "exploration" in ex.analyse(plan, *dated, ASK, "2020-02-02T00:00:00+00:00")["cautions"][0]


@pytest.mark.parametrize("change, words", [(dict(pairs=4), "at least 6 pairs"), (dict(design="groups", between=None), "8 persons"), (dict(design="crossover"), "6 persons"), (dict(conditions=["A", "A"]), "once")])
def test_a_design_that_cannot_answer_is_not_registered(change, words):
    with pytest.raises(ValueError, match=words):
        ex.RegisterExperiment(**ONE | change)


def test_a_registration_cannot_be_changed_and_everything_replays(tmp_path):
    lab = Lab(tmp_path / "ws")
    plan = lab.call("register_experiment", CROSS)
    assert lab.call("register_experiment", CROSS)["digest"] == plan["digest"]
    with pytest.raises(Refusal, match="not changed"):
        lab.call("register_experiment", CROSS | dict(smallest=1))
    data = fill(plan, 12, np.random.default_rng(6)).with_columns(day=pl.lit(date.today() + timedelta(2)) + pl.duration(days="session"))
    data.write_csv(tmp_path / "a.csv")
    sheet = lab.call("add_sheet", dict(path=str(tmp_path / "a.csv"), name="Rides", origin="SYNTHETIC", columns={k: {x: y for x, y in v.items() if y} for k, v in COLUMNS.items()} | dict(day=dict(type="date", role="time"))))["digest"]
    ask = dict(experiment=plan["digest"], sheet=sheet, outcome="power", session="session", received="given", masking_confirmed=True)
    out = lab.call("analyse_experiment", ask)
    assert out["kept"] and out["earlier_looks"] == 0 and lab.call("replay", dict(digest=out["digest"]))["matches"] and lab.call("replay", dict(digest=plan["digest"]))["matches"]
    again = lab.call("change_sheet", dict(sheet=sheet, steps=[dict(do="exclude", where=[dict(column="who", op="is", value="P0")], reason="ill")]))["digest"]
    assert lab.call("analyse_experiment", ask | dict(sheet=again))["earlier_looks"] == 1
    assert lab.call("export", dict(digest=out["digest"], path=str(tmp_path / "e.zip")))["objects"] == 3
    with pytest.raises(Refusal, match="registration is in W"):
        lab.call("analyse_experiment", ask | dict(sheet=lab.call("change_sheet", dict(sheet=sheet, steps=[dict(do="convert", column="power", to="kW")]))["digest"]))


def test_calendar_adherence_and_unidentified_rows():
    dates = ["2020-01-02", "2020-01-04"]
    request = CROSS | dict(measurement_dates=dates, washout_days=2)
    plan = dict(request=request) | ex.register(ex.RegisterExperiment(**request))
    frame = fill(plan, 12, np.random.default_rng(59)).with_columns(
        day=pl.lit(date(2019, 12, 31)) + pl.duration(days=2 * pl.col("session")))
    columns = COLUMNS | dict(day=dict(type="date", role="time", unit=None))
    def check(data):
        return ex.analyse(plan, data, columns, ASK, FUTURE)

    assert check(frame)["kept"]
    late = check(frame.with_columns(day=pl.col("day") + pl.duration(days=1)))
    assert not late["kept"] and "24 sessions" in late["cautions"][0]
    unidentified = check(pl.concat([frame, frame.head(1).with_columns(who=pl.lit(None, pl.String))]))
    assert not unidentified["kept"] and unidentified["tables"][2]["rows"][0][-1] == 1
    with pytest.raises(Refusal, match="finite"):
        check(frame.with_columns(power=pl.lit(float("inf"))))
    for wrong in (dates[:1], dates[::-1], ["2020-01-02", "2020-01-03"]):
        with pytest.raises(ValueError, match="measurement date"):
            ex.RegisterExperiment(**request | dict(measurement_dates=wrong))


def test_sampling_is_identified_in_the_registered_analysis():
    assert "Monte Carlo" in ex.register(ex.RegisterExperiment(**ONE | dict(pairs=15)))["analysis"]
    assert "exact test" in ex.register(ex.RegisterExperiment(**ONE))["analysis"]


def test_registered_parallel_contrast_uses_frozen_order_and_provider():
    request = GROUPS | dict(conditions=["Heat", "Cool"])
    plan = dict(request=request) | ex.register(ex.RegisterExperiment(**request))
    frame = fill(plan, 7., np.random.default_rng(994), between=2.)
    output = ex.analyse(plan, frame, COLUMNS, ASK, FUTURE)
    samples = [frame.filter(pl.col("given") == group)["power"].to_numpy() for group in request["conditions"]]
    ref = stats.ttest_ind(samples[1], samples[0], equal_var=False)
    ci = ref.confidence_interval()
    assert output["tables"][0]["rows"][0][1:5] == pytest.approx(
        [samples[1].mean()-samples[0].mean(), ci.low, ci.high, ref.pvalue], abs=1e-10)
    assert [p["reference"]["method"] for p in output["providers"]] == [
        "contrast.independent", "descriptive.mean_interval", "descriptive.mean_interval"]
    assert output["providers"][0]["levels"] == request["conditions"]
    reverse = ex.analyse(plan, frame.reverse(), COLUMNS, ASK, FUTURE)
    assert reverse["providers"] == output["providers"]


@pytest.mark.parametrize("spec", [ONE, CROSS, GROUPS])
def test_studio_planning_conceals_allocations_and_leaves_no_history(tmp_path, spec):
    from dynamis_science.lab.studio import research
    lab = Lab(tmp_path / "ws")
    before = lab.store.history()
    design = research.design(lab, dict(request=spec))
    assert set(design) == {"request", "reading", "analysis", "cautions", "power", "half_width", "curve"}
    assert lab.store.history() == before
    frozen = research.ask(lab, dict(capability="register_experiment", keep=True, request=design["request"]))
    assert frozen["power"] == design["power"] and frozen["half_width"] == design["half_width"]
    assert frozen["tables"][1] == design["curve"]
    assert frozen["tables"][0]["rows"] and lab.call("replay", dict(digest=frozen["digest"]))["matches"]


def test_studio_cohort_uses_all_rows_in_acquisition_order(tmp_path):
    from dynamis_science.lab.studio import research
    lab = Lab(tmp_path / "ws")
    path = tmp_path / "athletes.csv"
    path.write_text("athlete,power\n" + "B,250\n" * 205 + "A,210\n")
    req = dict(path=str(path), name="Rides", origin="SYNTHETIC",
               columns=dict(athlete=dict(type="category", role="subject"), power=dict(type="number", unit="W")))
    sheet = lab.call("add_sheet", req)["digest"]
    assert research.cohort(lab, dict(sheet=sheet)) == dict(sheet=sheet, persons=["B", "A"])
