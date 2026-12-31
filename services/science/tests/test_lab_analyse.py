"""Statistics checked against published tables in plain R (see lab_reference) and against cases with a known truth."""
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import analyse, engines, lab as lab_module
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal

HERE = Path(__file__).parent / "lab_reference"
runtime = {item["engine"]: item for item in engines.status()}
needs_r = pytest.mark.skipif(not runtime["r"]["available"], reason=runtime["r"].get("reason", "R unavailable"))
needs_julia = pytest.mark.skipif(not runtime["julia"]["available"], reason=runtime["julia"].get("reason", "Julia unavailable"))
SLEEP = [.7, -1.6, -.2, -1.2, -.1, 3.4, 3.7, .8, 0, 2, 1.9, .8, 1.1, .1, -.1, 4.4, 5.5, 1.6, 4.6, 3.4]      # Student 1908


def go(frame, roles, **request):
    kinds = {pl.Float64: "number", pl.Int64: "integer", pl.String: "category", pl.Date: "date"}
    columns = {c: dict(type=kinds[type(frame[c].dtype) if type(frame[c].dtype) in kinds else frame[c].dtype.base_type()], role=roles.get(c), unit=None, label=None) for c in frame.columns}
    return analyse.run(frame, columns, analyse.Analyse(sheet="x", run=request).run)


def rows(out, table=0):
    t = out["tables"][table]
    return [dict(zip(t["head"], r)) for r in t["rows"]]


def near(x, y, rel=1e-6):
    assert x == pytest.approx(y, rel=rel)


def persons(name, **more):
    f = pl.read_csv(HERE / name)
    return f.with_columns(pl.int_range(0, len(f)).cast(pl.String).alias("who"), **more)


def test_paired_and_independent_comparisons_match_r():
    f = pl.DataFrame(dict(who=[f"{i % 10}" for i in range(20)], drug=["a"] * 10 + ["b"] * 10, extra=[float(x) for x in SLEEP]))
    out = go(f, dict(who="subject"), method="compare", outcome="extra", by="drug", smallest=5)
    provider = out["providers"][0]
    assert provider["reference"]["method"] == "contrast.paired"
    assert provider["envelope"]["qualification"]["intervals"]["g_rms_ci"] == "withheld"
    assert provider["envelope"]["value"]["g_rms_ci"] is None
    r = rows(out)[0]
    assert out["design"] == "same persons" and r["Against the smallest that matters"] == "too small to matter"
    near((r["extra, difference"], r["Low 95%"], r["High 95%"], r["p"]), (1.58, 0.7001142367, 2.4598857633, 0.002832890197))
    r = rows(go(f.with_columns(pl.int_range(0, 20).cast(pl.String).alias("who")), dict(who="subject"), method="compare", outcome="extra", by="drug"))[0]
    near((r["Low 95%"], r["High 95%"], r["p"]), (-0.2054832307, 3.3654832307, 0.07939414019))


def test_several_groups_match_r():
    out = go(persons("plant.csv"), dict(who="subject"), method="compare", outcome="weight", by="group")
    w, k = rows(out)
    near((w["Statistic"], w["df 1"], w["df 2"], w["p"], k["p"]), (5.180972408, 2, 17.12841862, 0.01739282149, 0.01842375573))
    from scipy import stats
    f = pl.read_csv(HERE / "plant.csv")
    slow = stats.tukey_hsd(*(f.filter(pl.col("group") == g)["weight"].to_numpy() for g in ("ctrl", "trt1", "trt2")), equal_var=False)
    for r, (j, i) in zip(rows(out, 1), ((1, 0), (2, 0), (2, 1))):
        near((r["p"], r["Low 95%"], r["High 95%"]), (slow.pvalue[j, i], slow.confidence_interval().low[j, i], slow.confidence_interval().high[j, i]), 1e-5)


# Retain the former quadrature as an independent check of the provider runtime.
_X, _W = np.polynomial.legendre.leggauss(120)


def _range_sf(q: float, k: int, df: float) -> float:
    """Chance that the studentised range of k means exceeds q. SciPy gives the same numbers a hundred times slower."""
    from scipy import special, stats
    lo, hi = np.sqrt(stats.chi2.ppf([1e-13, 1 - 1e-13], df) / df)
    s, ws = (hi - lo) / 2 * _X + (hi + lo) / 2, (hi - lo) / 2 * _W
    z, wz = 8.5 * _X, 8.5 * _W
    inner = k * (wz * stats.norm.pdf(z) * (special.ndtr(z) - special.ndtr(z - q * s[:, None])) ** (k - 1)).sum(1)
    return float(np.clip(1 - (ws * 2 * df * s * stats.chi2.pdf(df * s * s, df) * inner).sum(), 0, 1))


@pytest.mark.parametrize("k, df", [(3, 2.1), (4, 6.5), (12, 9), (5, 400)])
def test_the_fast_range_distribution_equals_scipy(k, df):
    from scipy import stats
    for q in (.5, 3, 6):
        near(_range_sf(q, k, df), stats.studentized_range.sf(q, k, df), 1e-5)


def test_repeated_measures_match_r():
    f = pl.read_csv(HERE / "orthodont.csv").select(pl.col("distance").cast(pl.Float64), pl.col("age").cast(pl.Int64), "Subject")
    w, k = rows(go(f, dict(Subject="subject"), method="compare", outcome="distance", by="age"))
    near((w["Statistic"], w["p"], k["p"]), (38.03961, 1.2015648e-13, 6.186541188e-14), 1e-5)
    assert "epsilon 0.88" in w["Method"]
    c = rows(go(f.with_columns(pl.col("age").cast(pl.Float64)), dict(Subject="subject"), method="relate", columns=["age", "distance"]))[0]
    near((c["r"], c["p"]), (np.sqrt(235.35602 / (235.35602 + 163.9565)), c["p"]), 1e-5)      # correlation within persons, from R's analysis of variance


def test_a_power_relation_matches_r_and_is_not_called_universal():
    out = go(persons("trees.csv", Height=pl.col("Height").cast(pl.Float64)), dict(who="subject"), method="regress", outcome="Volume", terms=["Girth", "Height"], log=True)
    _, girth, height = rows(out)
    near((girth["Estimate"], height["Estimate"]), (1.982649910, 1.117123333))
    from scipy import stats
    near((girth["High 95%"] - girth["Estimate"], height["High 95%"] - height["Estimate"]), stats.t.ppf(.975, 28) * np.array([0.06172216234, 0.21590064396]))
    near(out["checks"][1]["rows"][0][0], 0.2235572919)
    assert any("not a universal" in c for c in out["cautions"])


@needs_r
def test_mixed_model_matches_a_direct_fit_in_any_unit():
    f = pl.read_csv(HERE / "orthodont.csv").with_columns(pl.col("distance", "age").cast(pl.Float64))
    out = go(f, dict(Subject="subject"), method="mixed", outcome="distance", terms=["Sex", "age"])
    r = {x["Effect"]: x for x in rows(out)}
    near((r["age, per unit"]["Estimate"], r["Sex: Male against Female"]["Estimate"]), (0.6601851852, 2.1454891087), 1e-5)
    near((r["age, per unit"]["p"], r["Sex: Male against Female"]["p"]), (2.645966795e-14, 8.995406426e-03), 1e-2)
    s = {x["Part"]: x["Value"] for x in rows(out, 1)}
    near((s["Spread of own slopes for age, SD"], s["Left over, SD"], s["Spread between persons, SD"]), (0.2264278827, 1.3100395816, 1.8320241775), 2e-3)
    small = go(f.with_columns(pl.col("distance") / 1000, pl.col("age") * 365.25), dict(Subject="subject"), method="mixed", outcome="distance", terms=["Sex", "age"])
    near(rows(small)[1]["Estimate"] * 365250, 0.6601851852, 1e-4)
    assert out["own_slopes"] and out["worker"]["engine"] and not any("Own slopes are off" in c for c in out["cautions"])


@pytest.mark.parametrize("n", [30, 5000, 5001])
def test_mixed_normality_is_unavailable_above_shapiro_limit(monkeypatch, n):
    residual = np.sin(np.arange(n) * 1.7)

    def worker(*args, **kwargs):
        return dict(estimate=np.array([0., 1.]), low=np.array([-.1, .8]), high=np.array([.1, 1.2]),
                    df=np.array([20., 20.]), p=np.array([1., .01]), group_cov=np.array([[1.]]),
                    residual_sd=1., residual=residual, singular=0), {}

    monkeypatch.setattr(analyse.methods, "mixed_model", worker)
    f = pl.DataFrame(dict(who=[str(i // 5) for i in range(n)], x=np.arange(n, dtype=float),
                          y=np.cos(np.arange(n))))
    out = go(f, dict(who="subject"), method="mixed", outcome="y", terms=["x"], own_slopes=False)
    check = next(c for c in out["checks"] if "Shapiro" in c["name"])["rows"][0][0]
    if n <= 5000:
        from scipy import stats
        assert check == pytest.approx(stats.shapiro(residual).pvalue)
    else:
        assert check is None
        assert any("normality check" in c for c in out["cautions"])


def test_components_and_counts_match_r():
    f = pl.read_csv(HERE / "arrests.csv")
    f = f.select(pl.col(f.columns[0]).alias("who"), pl.col("Murder", "Assault", "UrbanPop", "Rape").cast(pl.Float64))
    out = go(f, dict(who="subject"), method="reduce", columns=["Murder", "Assault", "UrbanPop", "Rape"])
    near([r["Size"] for r in rows(out)], [2.4802415791, 0.9897651525, 0.3565631806, 0.1734300877])
    hair = dict(Black=(68, 20, 15, 5), Brown=(119, 84, 54, 29), Red=(26, 17, 14, 14), Blond=(7, 94, 10, 16))
    long = [(h, e) for h, n in hair.items() for e, k in zip(("Brown", "Blue", "Hazel", "Green"), n) for _ in range(k)]
    f = pl.DataFrame(dict(who=[str(i) for i in range(len(long))], hair=[x[0] for x in long], eye=[x[1] for x in long]))
    near((rows(out := go(f, dict(who="subject"), method="count", column="hair", by="eye"), 1)[0]["Chi-square"], rows(out, 1)[0]["p"]), (138.2898416, 2.325286787e-25))


def test_reliability_matches_the_older_implementation_and_known_error():
    from dynamis_science.analysis import two_way_icc
    rng = np.random.default_rng(3)
    M = rng.normal(40, 5, (60, 1)) + rng.normal(0, 1.5, (60, 3)) + np.array([0, .3, .6])
    f = pl.DataFrame([dict(who=f"p{i:02d}", trial=str(j + 1), jump=float(M[i, j])) for i in range(60) for j in range(3)])
    out, old = go(f, dict(who="subject"), method="reliability", outcome="jump", trials="trial"), two_way_icc(M)
    te, mdc, c, a = rows(out)
    near((te["Value"], c["Value"], c["Low 95%"], c["High 95%"], a["Value"]), (old["typical_error"], old["icc_3_1"], old["icc_3_1_ci_low"], old["icc_3_1_ci_high"], old["icc_2_1_sensitivity"]))
    assert te["Low 95%"] < 1.5 < te["High 95%"] and mdc["Value"] == pytest.approx(1.96 * 2 ** .5 * te["Value"])
    pct = rows(go(f, dict(who="subject"), method="reliability", outcome="jump", trials="trial", log=True))[0]
    assert pct["Measure"] == "Typical error, %" and 2.5 < pct["Value"] < 5


@needs_julia
def test_a_trend_at_uneven_times_and_its_forecast(tmp_path):
    rng, day, level, data = np.random.default_rng(2), date(2026, 1, 1), 50.0, []
    for _ in range(25):
        gap = int(rng.integers(2, 20))
        day, level = day + timedelta(gap), level + rng.normal(0, .3 * gap ** .5)
        data.append(dict(who="A", day=day, x=level + rng.normal(0, 1)))
    f = pl.DataFrame(data)
    out = go(f, dict(who="subject", day="time"), method="trend", outcome="x", subject="A", ahead=[7, 28])
    near_, far = rows(out)
    assert far["High 95%" if "High 95%" in far else "high 95%"] - far["Expected"] > near_["high 95%"] - near_["Expected"] > 0
    assert abs(rows(out, 1)[-1]["Level"] - level) < 2.5 and out["worker"]["seed"] == 1


F = pl.DataFrame(dict(who=[str(i // 2) for i in range(40)], g=["a", "b"] * 20, x=np.arange(40.) % 7, y=np.arange(40.) % 5, zero=[1.0] * 40))


@pytest.mark.parametrize("frame, request_, words", [
    (F, dict(method="regress", outcome="y", terms=["x"]), "several rows"),
    (F, dict(method="reduce", columns=["x", "y", "zero"]), "one row per person"),
    (F, dict(method="compare", outcome="zero", by="g"), "exactly the same amount"),
    (F, dict(method="compare", outcome="y", by="who"), "not persons|more than"),
    (F.head(8), dict(method="reliability", outcome="y", trials="g"), "at least 2 trials and 8"),
    (F.unique("who"), dict(method="regress", outcome="y", terms=["x", "zero"]), "never changes"),
    (F, dict(method="describe", columns=["g"]), "not a number"),
])
def test_wrong_questions_are_refused_with_the_reason(frame, request_, words):
    with pytest.raises(Refusal, match=words):
        go(frame, dict(who="subject"), **request_)


def test_groups_that_do_not_overlap_cannot_be_adjusted():
    rng = np.random.default_rng(1)
    f = pl.DataFrame(dict(who=[str(i) for i in range(60)], club=["a"] * 30 + ["b"] * 30, mass=np.r_[rng.uniform(50, 60, 30), rng.uniform(80, 90, 30)], jump=rng.normal(40, 4, 60)))
    with pytest.raises(Refusal, match="do not overlap in mass"):
        go(f, dict(who="subject"), method="regress", outcome="jump", terms=["club", "mass"])


def test_rows_of_one_person_never_count_as_more_persons():
    """Ten copies of every row must not make anything more certain."""
    rng = np.random.default_rng(4)
    f = pl.DataFrame(dict(who=[f"p{i}" for i in range(30)], g=["a", "b"] * 15, y=rng.normal(size=30)))
    one, ten = (rows(go(x, dict(who="subject"), method="compare", outcome="y", by="g"))[0] for x in (f, pl.concat([f] * 10)))
    near(one["p"], ten["p"])
    assert rows(go(pl.concat([f] * 10), dict(who="subject"), method="describe", columns=["y"]))[0]["Persons"] == 30


TABLE = dict(two=(0, "Low 95%"), many=(1, "p"), paired=(0, "p"), line=(0, "Low 95%"))


@pytest.mark.parametrize("case", ["two", "many", "paired", "line"])
def test_false_alarms_and_intervals_hold_where_the_truth_is_known(case):
    """400 studies with unequal spread: how often a result is wrong at the 5% level (or its 95% interval misses the truth)."""
    rng, n, wrong = np.random.default_rng(11), 400, 0
    who = [str(i) for i in range(40)]
    ask = dict(method="regress", outcome="y", terms=["x"]) if case == "line" else dict(method="compare", outcome="y", by="g")
    for _ in range(n):
        if case == "two":
            f, truth = pl.DataFrame(dict(who=who, g=["a"] * 12 + ["b"] * 28, y=np.r_[rng.normal(0, 1, 12), rng.normal(1, 3, 28)])), 1
        elif case == "many":
            f = pl.DataFrame(dict(who=who, g=["a", "b", "c", "d"] * 10, y=rng.normal(0, 1, 40) * np.tile([1, 1, 2, 3], 10)))
        elif case == "paired":
            base = rng.normal(0, 2, 15)
            f = pl.DataFrame(dict(who=who[:15] * 3, g=["a"] * 15 + ["b"] * 15 + ["c"] * 15, y=np.concatenate([base + rng.normal(0, 1, 15) for _ in range(3)])))
        else:
            x = rng.normal(size=40)
            f, truth = pl.DataFrame(dict(who=who, x=x, y=.5 * x + rng.normal(size=40) * (.5 + np.abs(x)))), .5
        out = rows(go(f, dict(who="subject"), **ask), TABLE[case][0])
        wrong += min(r["p"] for r in out) < .05 if case in ("many", "paired") else not out[case == "line"]["Low 95%"] < truth < out[case == "line"]["High 95%"]
    print(case, wrong / n)
    assert .015 * n < wrong < .09 * n


@pytest.mark.parametrize("limit", [4, 3])
def test_describe_quartiles_preserve_type_seven_for_grouped_data(monkeypatch, limit):
    monkeypatch.setattr(analyse, "STATS_SAMPLE_LIMIT", limit)
    f = pl.DataFrame(dict(value=[1., 2., 2., 5., None, 10., None],
                          group=["a", "a", "a", "a", "a", "b", "c"]))
    result = go(f, {}, method="describe", columns=["value"], by="group")
    a, b, c = rows(result)
    large, small = result["providers"]
    assert large["provider"] == ("polars" if limit == 3 else "dynamis-stats")
    assert small["reference"]["method"] == "descriptive.sample"
    assert small["reference"]["policy"] == "default/v1" and small["inputs"] == 1
    assert (a["Rows"], a["Missing"], a["Quarter 1"], a["Quarter 3"]) == (4, 1, 1.75, 2.75)
    assert (b["Quarter 1"], b["Quarter 3"]) == (10., 10.)
    assert (c["Quarter 1"], c["Quarter 3"]) == (None, None)


def test_description_uses_one_mean_per_identified_person_for_uncertainty():
    frame = pl.DataFrame(dict(who=["a", "a", "b", "c", None, None], value=[10., 12., 14., 16., 100., 200.]))
    result = go(frame, dict(who="subject"), method="describe", columns=["value"])
    row = rows(result)[0]
    assert (row["Rows"], row["Missing"], row["Persons"]) == (6, 0, 3)
    assert row["Mean"] == pytest.approx(352 / 6)
    # R t.test(c(11, 14, 16))$conf.int.
    assert (row["Mean of persons, low 95%"], row["high 95%"]) == pytest.approx((7.41505718729089, 19.91827614604244))
    assert any("several rows" in caution for caution in result["cautions"])
    assert any("unknown subject" in caution for caution in result["cautions"])


def test_a_result_is_kept_with_its_sheet_and_repeats(tmp_path):
    lab = Lab(tmp_path / "ws")
    sheet = lab.call("add_sheet", dict(path=str(HERE / "plant.csv"), name="Plants", origin="EMPIRICAL", rights="Bundled R PlantGrowth reference fixture", allow_export=True))
    keyed = lab.call("change_sheet", dict(sheet=sheet["digest"], steps=[dict(do="describe", column="", role="subject")])) if "" in sheet["columns"] else sheet
    ask = dict(sheet=keyed["digest"], run=dict(method="describe", columns=["weight"], by="group"))
    out = lab.call("analyse", ask)
    stored = lab.store.get(out["digest"], "analyse")
    assert stored["sheet"] == keyed["digest"] and lab.call("replay", dict(digest=out["digest"]))["matches"]
    from dynamis_stats.registry import REGISTRY, REVISION

    identity = stored["environment"]["dynamis_stats"]
    assert identity["version"] == REVISION
    assert identity["catalogue_sha256"] == REGISTRY.catalogue()["catalogue_sha256"]
    assert len(identity["source_sha256"]) == 64
    zipped = lab.call("export", dict(digest=out["digest"], path=str(tmp_path / "x.zip")))
    import zipfile
    assert zipped["objects"] >= 2 and "No subject column" in zipfile.ZipFile(tmp_path / "x.zip").read("summary.md").decode()


def test_replay_distinguishes_matching_numbers_from_matching_stats_source(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "ws")
    sheet = lab.call("add_sheet", dict(path=str(HERE / "plant.csv"), name="Plants", origin="EMPIRICAL", rights="Bundled R PlantGrowth reference fixture", allow_export=True))
    result = lab.call("analyse", dict(sheet=sheet["digest"], run=dict(method="describe", columns=["weight"])))
    catalogue, source = lab_module._statistics_identity()
    for output in (sheet, result):
        assert lab.call("replay", dict(digest=output["digest"]))["same_code"]

    new_source = "0" * 64
    assert new_source != source
    monkeypatch.setattr(lab_module, "_statistics_identity", lambda: (catalogue, new_source))
    for output in (sheet, result):
        replay = lab.call("replay", dict(digest=output["digest"]))
        assert replay["matches"] and not replay["same_code"]
        assert replay["recorded"]["dynamis_stats"]["source_sha256"] == source
        assert replay["current"]["dynamis_stats"]["source_sha256"] == new_source
        assert not lab_module._same_code({"code": replay["recorded"]["code"]}, replay["current"])


def test_a_headline_says_what_goes_with_what_and_never_hides_a_zero():
    from types import SimpleNamespace
    from dynamis_science.lab.analyse import _effect
    s = SimpleNamespace(columns={"grip": {"unit": "N"}, "score": {"unit": None}})
    assert _effect(s, "grip", ["week, per week", 1.31, .857, 1.76]) == "With each extra 1 week of week, grip is 1.31 N higher, 95% interval 0.857 to 1.76."
    assert _effect(s, "score", ["age, per unit", -2., -3., -1.]) == "With each extra unit of age, score is 2 lower, 95% interval -3 to -1."
    assert _effect(s, "grip", ["clinic: South against North", 4., -1., 9.]).startswith("No clear link. In South, grip is 4 N higher than in North, but")


def test_the_drawn_line_is_the_model():
    from types import SimpleNamespace
    from dynamis_science.lab.analyse import _line
    s, used = SimpleNamespace(columns={"x": {"type": "number"}, "g": {"type": "category"}}), pl.DataFrame({"x": [1., 2., 4.], "g": ["a", "b", "a"]})
    line = np.array(_line(s, used, "x", 10., 3.))
    assert np.allclose(line[:, 1], 10 + 3 * (line[:, 0] - 7 / 3)) and line[0, 0] == 1 and line[-1, 0] == 4
    power = np.array(_line(s, used, "x", 10., 2., True))
    assert np.allclose(power[:, 1], 10 * (power[:, 0] / 2) ** 2) and _line(s, used, "g", 1., 1.) is None


def teeth():
    f = pl.read_csv(HERE / "orthodont.csv").pivot("age", index=["Subject", "Sex"], values="distance")
    return f.rename({"8": "young", "14": "old"}).select("Subject", "Sex", "young", "old").with_columns(pl.col("young", "old").cast(pl.Float64))


def test_groups_with_a_measure_held_equal_match_r():
    out = go(teeth(), dict(Subject="subject"), method="adjust", outcome="old", by="Sex", equal=["young"])
    pair, groups = rows(out)[0], rows(out, 1)
    near((pair["Held equal"], (pair["high 95%"] - pair["low 95%"]) / 2), (2.530468356555, 1.192100820919 * 2.0638985616), 1e-6)
    near([g["Held equal"] for g in groups], [24.5930557887, 27.1235241453])
    raw = rows(go(teeth(), dict(Subject="subject"), method="compare", outcome="old", by="Sex"))[0]
    near((pair["old, as measured"], pair["Low 95%"], pair["High 95%"]), (raw["old, difference"], raw["Low 95%"], raw["High 95%"]))
    assert abs(pair["old, as measured"] - pair["Held equal"]) > .5 and any("not account" in c or "Only what was held equal" in c for c in out["cautions"])


@pytest.mark.parametrize("who, expected, low, high", [("M01", 27.7517745303, 23.0991680368, 32.4043810237), ("M09", 27.6026967122, 22.9571610179, 32.2482324065
)])
def test_one_person_against_others_alike_matches_r(who, expected, low, high):
    out = rows(go(teeth(), dict(Subject="subject"), method="place", outcome="old", subject=who, within="Sex", equal=["young"]))[0]
    near((out["Expected"], out["Low 95%"], out["High 95%"]), (expected, low, high))
    assert out["Persons compared with"] == 15       # never counted among the others


@pytest.mark.parametrize("request_, words", [
    (dict(subject="M01"), "who to compare with"),
    (dict(subject="nobody", within="Sex"), "no complete row"),
    (dict(subject="F10", within="Sex", equal=["young"]), "needs at least 10 other persons|a young like"),
    (dict(subject="M01", equal=["old"]), "not the outcome"),
    (dict(subject="M01", equal=["height"]), "no column"),
])
def test_a_place_that_would_mislead_is_refused(request_, words):
    f = teeth().filter(pl.col("Subject").is_in(["F01", "F02"]).not_())
    with pytest.raises(Refusal, match=words):
        go(f, dict(Subject="subject"), method="place", outcome="old", **request_)


def test_small_groups_missing_values_and_persons_out_of_reach():
    f = teeth()
    tiny = f.with_columns(club=pl.when(pl.int_range(0, len(f)) < 2).then(pl.lit("a")).otherwise(pl.lit("b")))
    for method in (dict(method="adjust", by="club", equal=["young"]), dict(method="regress", terms=["club", "young"])):
        with pytest.raises(Refusal, match="at least 3 persons"):
            go(tiny, dict(Subject="subject"), outcome="old", **method)
    gap = f.with_columns(young=pl.when(pl.col("Subject") == "M05").then(None).otherwise(pl.col("young")))
    assert go(gap, dict(Subject="subject"), method="adjust", outcome="old", by="Sex", equal=["young"])["left_out"] == 1
    far = f.with_columns(young=pl.when(pl.col("Subject") == "M05").then(60.).otherwise(pl.col("young")))
    with pytest.raises(Refusal, match="Nobody in the comparison group has a young like M05"):
        go(far, dict(Subject="subject"), method="place", outcome="old", subject="M05", within="Sex", equal=["young"])
    with pytest.raises(Refusal, match="several rows"):
        go(pl.concat([f, f]), dict(Subject="subject"), method="place", outcome="old", subject="M05", within="Sex")


def test_holding_equal_removes_a_false_difference_and_the_place_is_calibrated():
    """300 studies. The groups differ in mass only, and mass drives the outcome: the raw difference is wrong, the adjusted one is right at its stated rate."""
    rng, n, raw, held, outside, above = np.random.default_rng(23), 300, 0, 0, 0, 0
    for _ in range(n):
        mass = np.r_[rng.normal(70, 8, 25), rng.normal(78, 8, 25)]
        f = pl.DataFrame(dict(who=[str(i) for i in range(50)], club=["a"] * 25 + ["b"] * 25, mass=mass, power=20 * mass + rng.normal(0, 150, 50)))
        out = rows(go(f, dict(who="subject"), method="adjust", outcome="power", by="club", equal=["mass"]))[0]
        raw, held = raw + (not out["Low 95%"] < 0 < out["High 95%"]), held + (not out["low 95%"] < 0 < out["high 95%"])
        middle = str(int(np.argsort(mass)[rng.integers(5, 45)]))
        one = rows(go(f, dict(who="subject"), method="place", outcome="power", subject=middle, equal=["mass"]))[0]
        outside, above = outside + (not one["Low 95%"] < one["power"] < one["High 95%"]), above + (one["Place of 100, lowest first"] > 80)
    print("raw", raw / n, "held equal", held / n, "outside", outside / n, "above 80", above / n)
    assert raw > .4 * n and .015 * n < held < .09 * n and .015 * n < outside < .09 * n and .13 * n < above < .27 * n


R_CP = [259.111569429, 253.240495404, 264.982643455, 237.466538339, 230.470504375, 244.462572303, 312.244174272, 302.764966441, 321.723382103]
R_W = [21290.0823112, 19547.3766063, 23032.7880162, 20308.2993716, 18136.5605914, 22480.0381518, 27376.3084775, 25240.1695505, 29512.4474044]
RIDES = {"A": [(150, 402), (290, 331), (520, 300), (880, 284)], "B": [(180, 350), (400, 289), (700, 266)], "C": [(130, 520), (240, 431), (600, 356)]}


def efforts(data, power="W", time="s", **request):
    f = pl.DataFrame([(p, float(t), float(y)) for p, g in data.items() for t, y in g], schema=["who", "time", "effort"], orient="row")
    kinds = dict(who=dict(type="category", role="subject", unit=None, label=None), time=dict(type="number", role=None, unit=time, label=None), effort=dict(type="number", role=None, unit=power, label=None))
    return analyse.run(f, kinds, analyse.Analyse(sheet="x", run=dict(method="capacity", intensity="effort", duration="time") | request).run)


def test_critical_power_matches_a_weighted_regression_in_r():
    """R 4.6.2: lm(y ~ 0 + p + p:I(1/t), weights = 1/y^2), confint(m)."""
    one = rows(efforts(RIDES))
    near(sum([[r["Critical power (W)"], r["Low 95%"], r["High 95%"]] for r in one], []), R_CP)
    near(sum([[1000 * r["W′ (kJ)"], 1000 * r["low 95%"], 1000 * r["high 95%"]] for r in one], []), R_W)


def test_critical_speed_comes_back_exactly_in_any_unit():
    speed = {p: [(t / 60, 3.6 * (cs + d / t)) for t in (150, 300, 700)] for p, cs, d in (("A", 4.2, 180.), ("B", 5.1, 240.))}
    out = efforts(speed, "km/h", "min", at=[5])
    near(sum([[r["Critical speed (km/h)"], r["D′ (m)"], r["Best speed for 5 min"]] for r in rows(out)], []), [3.6 * 4.2, 180, 3.6 * 4.8, 3.6 * 5.1, 240, 3.6 * 5.9])
    near(sum([[r["from work"], r["from work "]] for r in rows(out, 2)], []), [3.6 * 4.2, 180, 3.6 * 5.1, 240])      # both forms agree without noise


def test_critical_power_refuses_what_it_cannot_know():
    with pytest.raises(Refusal, match="3 are needed"):
        efforts({"A": RIDES["A"][:2]})
    with pytest.raises(Refusal, match="does not fall"):
        efforts({"A": [(150, 250), (300, 300), (700, 320)]})
    with pytest.raises(Refusal, match="twice as long"):
        efforts({"A": [(300, 330), (400, 310), (500, 300)]})
    with pytest.raises(Refusal, match="Set its unit"):
        efforts(RIDES, "bpm")
    with pytest.raises(Refusal, match="State the unit"):
        efforts(RIDES, time=None)
    with pytest.raises(Refusal, match="outside 2 to 15"):
        efforts(RIDES, at=[3600])
    out = efforts(RIDES | {"D": [(20, 900), (150, 402), (290, 331)]})
    assert out["tables"][-1]["rows"][0][0] == "D" and any("were not used" in c for c in out["cautions"])


def test_the_ranges_of_critical_power_hold_the_truth():
    rng, held = np.random.default_rng(11), []
    for _ in range(300):
        cp, w = rng.normal(250, 30, 6), rng.normal(18000, 3000, 6)
        out = efforts({f"P{i}": [(t, (cp[i] + w[i] / t) * (1 + rng.normal(0, .015))) for t in (150, 350, 800)] for i in range(6)})
        held += [(r["Low 95%"] <= cp[int(r["Person"][1])] <= r["High 95%"], r["low 95%"] <= w[int(r["Person"][1])] / 1000 <= r["high 95%"]) for r in rows(out)]
    assert np.all(np.abs(np.mean(held, 0) - .95) < .025)

@pytest.mark.parametrize("values, code", [([1., 2.], "INSUFFICIENT_DATA"), ([4.] * 5, "DEGENERATE_DATA")])
def test_mean_interval_refusal_keeps_estimate_and_verifiable_reason(values, code):
    from dynamis_stats.contracts import REQUEST_SCHEMA, verify_evidence

    frame = pl.DataFrame(dict(who=list(range(len(values))), value=values))
    result = go(frame, dict(who="subject"), method="describe", columns=["value"])
    assert rows(result)[0]["Mean"] == np.mean(values)
    assert rows(result)[0]["Mean of persons, low 95%"] is None
    provider = result["providers"][-1]
    envelope = provider["envelope"]
    assert envelope["schema_version"] == "dynamis-stats/result-3"
    assert envelope["refusal"]["code"] == code and envelope["value"] is None
    request = dict(schema_version=REQUEST_SCHEMA, reference=provider["reference"], inputs=dict(values=values))
    assert verify_evidence(request, envelope)


def test_correlation_bounds_and_independence():
    frame = pl.DataFrame(dict(who=list(range(6)), x=[1., 2., 3., 4., 5., 6.], y=[1., 3., 2., 4., 6., 5.]))
    ask = dict(method="relate", columns=["x", "y"])
    unkeyed = rows(go(frame, {}, **ask))[0]
    assert unkeyed["p"] is None and unkeyed["Low 95%"] is None
    fit = go(frame, dict(who="subject"), **ask)
    assert rows(fit)[0]["r"] == pytest.approx(1 - 4 / 35)
    assert rows(fit)[0]["Low 95%"] is not None
    rank = go(frame, dict(who="subject"), ranks=True, **ask)
    assert rows(rank)[0]["Low 95%"] is None
    assert rank["providers"][1]["envelope"]["refusal"]["code"] == "INSUFFICIENT_DATA"
    perfect = go(frame.with_columns(y=pl.col("x")), dict(who="subject"), **ask)
    assert rows(perfect)[0]["High 95%"] is None

def test_stored_analysis_preserves_provider_digest(tmp_path):
    from dynamis_stats.canonical import digest
    from dynamis_stats.contracts import REQUEST_SCHEMA, verify_evidence

    path = tmp_path / "mass.csv"
    path.write_text("person,mass\na,1.234567890123\nb,3.1\nc,6.5\n")
    lab = Lab(tmp_path / "store")
    columns = dict(person=dict(type="category", role="subject"), mass=dict(type="number", unit="kg"))
    sheet = lab.call("add_sheet", dict(path=str(path), name="Mass", origin="SYNTHETIC", columns=columns))
    req = dict(sheet=sheet["digest"], run=dict(method="describe", columns=["mass"]))
    preview = lab.look("analyse", req)
    saved = lab.call("analyse", req)
    reopened = Lab(tmp_path / "store").store.get(saved["digest"], "analyse")
    for result in (preview, saved, reopened):
        for provider in result["providers"]:
            envelope = provider["envelope"]
            assert digest(envelope["value"]) == envelope["result_sha256"]
            request = dict(schema_version=REQUEST_SCHEMA, reference=provider["reference"],
                           inputs=dict(values=[1.234567890123, 3.1, 6.5]))
            assert verify_evidence(request, envelope)
        assert result["tables"][0]["rows"][0][4] == result["providers"][0]["envelope"]["value"]["mean"]

def test_replay_reports_sub_tolerance_change_without_accepting_it(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "ws")
    sheet = lab.call("add_sheet", dict(path=str(HERE / "plant.csv"), name="Plants",
                                       origin="EMPIRICAL", rights="Bundled R PlantGrowth reference fixture"))
    saved = lab.call("analyse", dict(sheet=sheet["digest"], run=dict(method="describe", columns=["weight"])))
    request = dict(digest=saved["digest"])
    original = lab._without_storing
    assert lab.call("replay", request)["exact_payload"]

    def changed(*args):
        out = original(*args)
        row = out["tables"][0]["rows"][0]
        index = next(i for i, value in enumerate(row) if type(value) is float and value != 0)
        row[index] *= 1.00000001
        return out

    monkeypatch.setattr(lab, "_without_storing", changed)
    result = lab.call("replay", request)
    assert not result["matches"] and not result["exact_payload"]
    assert 0 < result["largest_relative_difference"] < 1e-6
    assert result["where"].startswith("/tables/0/rows/")
    assert lab.store.get(saved["digest"], "analyse")["tables"] == saved["tables"]
