"""General inference against second implementations, and its reasons to refuse."""
import numpy as np
import pandas as pd
import polars as pl
import pytest
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.anova import AnovaRM
from statsmodels.stats.meta_analysis import combine_effects

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal
from scripts.qualify_general import COLUMNS, ask


def test_rates_and_odds_match_statsmodels_and_a_two_by_two_table():
    rng = np.random.default_rng(1)
    n = 90
    x, t = rng.normal(size=n), rng.uniform(1, 9, n)
    y = rng.poisson(t * np.exp(.2 * x)).astype(float)
    frame = pl.DataFrame(dict(who=np.arange(n).astype(str), y=y, x=x, t=t))
    row = ask(frame, method="generalized", outcome="y", terms=["x"], family="count", observed_for="t")[0]["rows"][0]
    X = sm.add_constant(x - x.mean())
    ref = sm.GLM(y, X, family=sm.families.Poisson(), offset=np.log(t)).fit()
    assert np.log(row[1]) == pytest.approx(ref.params[1], abs=1e-9)
    # one row per person: the correction divides each residual by one minus its leverage (HC3)
    h, B = ref.get_influence().hat_matrix_diag, np.linalg.inv(X.T @ (X * ref.mu[:, None]))
    se = np.sqrt((B @ (X.T @ (X * (((y - ref.mu) / (1 - h)) ** 2)[:, None])) @ B)[1, 1])
    assert np.log(row[3] / row[1]) == pytest.approx(stats.t.ppf(.975, n - 2) * se, rel=1e-9)

    g = np.repeat(["A", "B"], 40)
    z = np.r_[np.ones(12), np.zeros(28), np.ones(22), np.zeros(18)]
    row = ask(pl.DataFrame(dict(who=np.arange(80).astype(str), y=z, g=g)), method="generalized", outcome="y", terms=["g"], family="yes or no")[0]["rows"][0]
    assert row[1] == pytest.approx((22 / 18) / (12 / 28), rel=1e-9)


def test_separation_sparse_events_and_wrong_codes_are_refused():
    def run(y, **more):
        n = len(y)
        frame = pl.DataFrame(dict(who=np.arange(n).astype(str), y=np.asarray(y, float), x=np.linspace(0, 1, n), t=np.ones(n)))
        return ask(frame, **dict(method="generalized", outcome="y", terms=["x"], family="yes or no") | more)
    with pytest.raises(Refusal, match="separate"):
        run([0] * 30 + [1] * 30)
    with pytest.raises(Refusal, match="events"):
        run([1] * 3 + [0] * 57)
    with pytest.raises(Refusal, match="1 and 0"):
        run([0, 2] * 30)
    with pytest.raises(Refusal, match="belongs to counts"):
        run([0, 1] * 30, observed_for="t")


def test_several_rows_of_a_person_do_not_add_certainty():
    rng = np.random.default_rng(4)
    x, y = rng.normal(size=60), (rng.random(60) < .5).astype(float)
    one = pl.DataFrame(dict(who=np.arange(60).astype(str), y=y, x=x))
    run = dict(method="generalized", outcome="y", terms=["x"], family="yes or no")
    a, b = ask(one, **run)[0]["rows"][0], ask(pl.concat([one] * 5), **run)[0]["rows"][0]
    assert a[1:] == pytest.approx(b[1:], rel=1e-7)


def test_repeated_conditions_match_anova_and_a_direct_epsilon():
    rng = np.random.default_rng(2)
    Y = rng.normal(0, 2, (12, 1)) + rng.normal(size=(12, 4)) * [1, 2, 3, 4] + [0, 1, 2, 3]
    frame = pl.DataFrame(dict(who=np.repeat(np.arange(12), 4).astype(str), g=np.tile(list("ABCD"), 12), y=Y.ravel()))
    total, pairs, _ = ask(frame, method="repeated_conditions", outcome="y", condition="g")
    F, d1, d2, eps, p = total["rows"][0]
    ref = AnovaRM(pd.DataFrame(frame.to_dict(as_series=False)), "y", "who", within=["g"]).fit().anova_table
    assert F == pytest.approx(ref["F Value"].iloc[0], rel=1e-10)
    S = np.cov(Y.T)
    direct = 16 * (np.trace(S) / 4 - S.mean()) ** 2 / (3 * ((S ** 2).sum() - 8 * (S.mean(1) ** 2).sum() + 16 * S.mean() ** 2))
    assert eps == pytest.approx(direct, rel=1e-10)
    assert p == pytest.approx(stats.f.sf(F, 3 * direct, 33 * direct), rel=1e-9)
    assert pairs["rows"][0][4] == pytest.approx(stats.ttest_rel(Y[:, 1], Y[:, 0]).pvalue, rel=1e-9)
    with pytest.raises(Refusal, match="paired comparison"):
        ask(frame.filter(pl.col("g").is_in(["A", "B"])), method="repeated_conditions", outcome="y", condition="g")


def test_resampling_reproduces_and_agrees_with_scipy():
    rng = np.random.default_rng(3)
    a, b = rng.normal(0, 1, 20), rng.normal(.7, 2, 25)
    frame = pl.DataFrame(dict(who=np.arange(45).astype(str), g=["A"] * 20 + ["B"] * 25, y=np.r_[a, b]))
    run = dict(method="resample", outcome="y", by="g", draws=19999, seed=9)
    row = ask(frame, **run)[0]["rows"][0]
    out = analyse.run(frame, {c: COLUMNS[c] for c in frame.columns}, analyse.Analyse(sheet="s", run=run).run)
    assert any("8% false alarms" in c for c in out["cautions"])
    assert row == ask(frame.sample(fraction=1, shuffle=True, seed=1), **run)[0]["rows"][0]
    ref = stats.permutation_test((a, b), lambda u, v, axis: stats.ttest_ind(v, u, equal_var=False, axis=axis).statistic, vectorized=True, n_resamples=19999, rng=5).pvalue
    assert row[4] == pytest.approx(ref, abs=5 * np.sqrt(2) * row[5])
    welch = stats.ttest_ind(b, a, equal_var=False).confidence_interval()
    assert row[2:4] == pytest.approx([welch.low, welch.high], abs=.15)
    with pytest.raises(Refusal, match="both groups"):
        ask(frame.with_columns(who=pl.Series(["P"] * 45)), **run)


def test_random_effects_match_statsmodels_and_satisfy_their_own_equations():
    rng = np.random.default_rng(6)
    se = rng.uniform(.1, .5, 14)
    y = rng.normal(1, .6, 14) + rng.normal(size=14) * se
    frame = pl.DataFrame(dict(who=np.arange(14).astype(str), y=y, se=se))
    run = dict(method="random_effects", study="who", estimate="y", standard_error="se", independent_studies=True)
    mean, new, spread, _ = (t["rows"] for t in ask(frame, **run))
    ref = combine_effects(y, se ** 2, method_re="iterated", use_t=True)
    assert spread[0][0] ** 2 == pytest.approx(ref.tau2, rel=1e-5)
    assert mean[0][0] == pytest.approx(ref.mean_effect_re, rel=1e-6)
    w = 1 / (se ** 2 + spread[0][0] ** 2)
    assert mean[0][1] >= np.sqrt(1 / w.sum()) - 1e-12
    for tau, p in ((spread[0][1], .975), (spread[0][2], .025)):
        w = 1 / (se ** 2 + tau ** 2)
        assert (w * (y - w @ y / w.sum()) ** 2).sum() == pytest.approx(stats.chi2.ppf(p, 13), rel=1e-8)
    assert new[0][0] < mean[0][2] and new[0][1] > mean[0][3]
    same = frame.with_columns(y=pl.col("se") * 0 + 1 + pl.Series(np.tile([1e-6, -1e-6], 7)))
    assert ask(same, **run)[2]["rows"][0][0] == 0
    with pytest.raises(Refusal, match="At least 5"):
        ask(frame.head(4), **run)
    with pytest.raises(Refusal, match="overlap"):
        ask(frame, **run | dict(independent_studies=False))
