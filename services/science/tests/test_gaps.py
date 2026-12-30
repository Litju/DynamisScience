"""Sport and estimation methods against closed forms, other providers and their own refusals."""
import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import estimation, sport
from dynamis_science.lab.response import Refusal
from scripts.qualify_gaps import LIFT, ask, lifts, recording, session, slow


def rng(seed=3):
    return np.random.Generator(np.random.PCG64(seed))


def test_load_velocity_equals_one_plain_line_and_refuses_far_extrapolation():
    frame, _ = lifts(rng(), 1)
    out = ask(frame, **LIFT)
    x, y = frame["load"].to_numpy(), frame["v"].to_numpy()
    slope, level = np.polyfit(x, y, 1)
    row = out["tables"][0]["rows"][0]
    assert row[2] == pytest.approx((.3 - level) / slope) and row[3] < row[2] < row[4]
    # Both ends of the range satisfy the Fieller equation.
    from scipy import stats
    var = ((y - level - slope * x) ** 2).sum() / 3
    for end in row[3:5]:
        se = np.sqrt(var * (1 / 5 + (end - x.mean()) ** 2 / ((x - x.mean()) ** 2).sum()) + .04 ** 2)
        assert abs(level + slope * end - .3) == pytest.approx(stats.t.ppf(.975, 3) * se, rel=1e-6)
    slower = pl.concat([frame, frame.with_columns(pl.col("v") - .2)])          # tired repetitions do not move the line
    assert ask(slower, **LIFT)["tables"][0] == out["tables"][0]
    with pytest.raises(Refusal, match="only"):
        ask(frame.with_columns(pl.col("load") * 1., v=1.4 - .003 * pl.col("load") + pl.Series([.01, -.01, 0, .01, -.01])), **LIFT)
    with pytest.raises(Refusal, match="does not fall"):
        ask(frame.with_columns(v=pl.Series([1., 1.1, .9, 1.1, 1.])), **LIFT)
    with pytest.raises(Refusal, match="4 are needed"):
        ask(frame.head(3), **LIFT)


def test_balance_is_exact_and_matches_the_equation_in_tiny_steps():
    dt, p = np.array([60., 100.]), np.array([360., 160.])
    left = sport.balance(dt, p, 260., 20000.)
    assert left[0] == pytest.approx(14000) and left[1] == pytest.approx(20000 - 6000 * np.exp(-100 * 100 / 20000))
    frame = session(rng(), 600)
    out = ask(frame, method="work_balance", intensity="p", time="s", critical=260, critical_se=5, capacity=20000, capacity_se=1000)
    low, end = slow(frame["p"].to_numpy(), 260., 20000., 200)
    assert [r[1] for r in out["tables"][0]["rows"]] == pytest.approx([low, end], rel=1e-3)
    lowest = [r[1] for r in out["tables"][1]["rows"]]
    assert lowest[0] <= lowest[1] <= lowest[2] and out["tables"][1]["rows"][1][1:] == [r[1] for r in out["tables"][0]["rows"]]


def test_balance_refuses_gaps_and_reports_an_impossible_balance():
    frame = session(rng(), 600)
    options = dict(method="work_balance", intensity="p", time="s", critical=260, critical_se=5, capacity_se=100)
    with pytest.raises(Refusal, match="gap"):
        ask(frame.filter((pl.col("s") < 100) | (pl.col("s") > 130)), capacity=20000, **options)
    with pytest.raises(Refusal, match="above the critical"):
        ask(frame.with_columns(p=pl.lit(100.)), capacity=20000, **options)
    assert "cannot happen" in ask(frame, capacity=2000, **options)["cautions"][0]


def test_heart_variability_never_joins_over_a_lost_beat():
    rr = recording(rng(), 300)
    frame = pl.DataFrame(dict(who=["P"] * 300, day=[1] * 300, beat=np.arange(300), rr=rr))
    options = dict(method="heart_variability", interval="rr", recording="day", beat="beat")
    row = ask(frame, **options)["tables"][0]["rows"][0]
    assert row[5] == pytest.approx(np.sqrt((np.diff(rr) ** 2).mean())) and row[4] == pytest.approx(60000 / rr.mean()) and row[8] == pytest.approx(rr.std(ddof=1))
    broken = rr.copy()
    broken[100] *= 1.8
    d = np.diff(rr)
    kept = np.r_[d[:99], d[101:]]
    for gone in (frame.with_columns(rr=pl.Series(broken)), frame.with_columns(rr=pl.Series([None if i == 100 else v for i, v in enumerate(rr)])), frame.filter(pl.col("beat") != 100)):
        assert ask(gone, **options)["tables"][0]["rows"][0][5] == pytest.approx(np.sqrt((kept ** 2).mean()))
    with pytest.raises(Refusal, match="limit is 5%"):
        ask(frame.with_columns(rr=pl.when(pl.col("beat") % 12 == 6).then(pl.col("rr") * 1.8).otherwise("rr")), **options)
    with pytest.raises(Refusal, match="120 are needed"):
        ask(frame.head(100), **options)


def test_weighted_equals_ordinary_regression_with_equal_errors_and_a_known_reference():
    import statsmodels.api as sm
    r = rng()
    x, n = r.normal(size=40), 40
    y = 1 + x + r.normal(size=n)
    frame = pl.DataFrame(dict(who=np.arange(n).astype(str), y=y, x=x, se=np.full(n, .1)))
    options = dict(method="weighted", outcome="y", standard_error="se", terms=["x"])
    row = ask(frame, **options)["tables"][0]["rows"][0]
    fit = sm.OLS(y, sm.add_constant(x)).fit()
    assert row[1:4] == pytest.approx([fit.params[1], *fit.conf_int()[1]])
    se = r.uniform(3, 6, n)                                       # errors explain all scatter: plain inverse-variance weights
    row = ask(frame.with_columns(se=pl.Series(se)), **options)["tables"][0]["rows"][0]
    assert row[1] == pytest.approx(sm.WLS(y, sm.add_constant(x), weights=1 / se ** 2).fit().params[1])
    with pytest.raises(Refusal, match="one row per person"):
        ask(pl.concat([frame, frame]), **options)


def test_imputation_groups_patterns_exactly_and_corrects_what_complete_rows_get_wrong():
    # statsmodels codes a pattern by a sum in which columns {0, 5} and {1, 2} collide.
    z = 1 + np.log(1 + np.arange(6))
    assert z[0] + z[5] == pytest.approx(z[1] + z[2])
    r = rng()
    n = 3000
    x, w = r.multivariate_normal([0, 0], [[1, .5], [.5, 1]], n).T
    y = x + w + r.normal(size=n)
    gone = r.random(n) < 1 / (1 + np.exp(1.5 - 1.5 * y))
    frame = pl.DataFrame(dict(who=np.arange(n).astype(str), y=y, x=[None if m else v for m, v in zip(gone, x)], z=w))
    out = ask(frame, method="imputed", outcome="y", terms=["x", "z"], copies=20)
    filled, complete = out["tables"][1]["rows"][0][1:]
    assert abs(filled - 1) < .08 and abs(complete - 1) > .1
    assert ask(frame, method="imputed", outcome="y", terms=["x", "z"], copies=20) == out
    with pytest.raises(Refusal, match="nothing to fill"):
        ask(frame.with_columns(x=pl.col("z") * 2 + 1), method="imputed", outcome="y", terms=["x", "z"])


def test_change_point_finds_the_moment_and_its_gain_is_the_likelihood_ratio():
    r = rng()
    y = r.normal(size=60) + 3 * (np.arange(60) >= 33)
    frame = pl.DataFrame(dict(t=np.arange(60.), y=y))
    out = ask(frame, method="change_point", outcome="y", time="t", draws=999)
    first, low, high, _ = out["tables"][1]["rows"][0]
    assert low <= 33 <= high and abs(first - 33) <= 2 and out["tables"][0]["rows"][0][0] < .01
    still = ask(frame.with_columns(y=pl.Series(r.normal(size=60))), method="change_point", outcome="y", time="t", draws=999)
    assert len(still["tables"]) == 2 and "does not prove" in still["reading"]
    # One moment, one series: the same maximum over the grid of links, from dense matrices.
    base, step = np.ones((60, 1)), (np.arange(60)[:, None] >= np.array([33])).astype(float)
    def best(X):
        out = []
        for rho in estimation.RHO[15:-5:5]:
            V = rho ** np.abs(np.subtract.outer(np.arange(60), np.arange(60)))
            inv = np.linalg.inv(V)
            e = y - X @ np.linalg.solve(X.T @ inv @ X, X.T @ inv @ y)
            out.append(-.5 * np.linalg.slogdet(V)[1] - 30 * np.log(e @ inv @ e))
        return max(out)
    gain, _ = estimation._gain(y[:, None], base, step, np.arange(60.))
    assert gain[0] == pytest.approx(best(np.c_[base, step]) - best(base))


def test_negative_control_flags_a_hidden_cause_and_needs_the_statement():
    r = rng()
    u, n = r.normal(size=200), 200
    x = u + r.normal(size=n)
    frame = pl.DataFrame(dict(who=np.arange(n).astype(str), x=x, y=.5 * x + u + r.normal(size=n), c=u + r.normal(size=n)))
    options = dict(method="negative_control", outcome="y", control_outcome="c", exposure="x")
    out = ask(frame, **options, control_cannot_be_affected=True, same_hidden_bias=True)
    (main, control), fixed = out["tables"][0]["rows"], out["tables"][1]["rows"][0]
    assert "hidden differs" in out["reading"] and main[1] - control[1] == pytest.approx(fixed[0]) and fixed[1] < .5 < fixed[2]
    with pytest.raises(Refusal, match="Confirm"):
        ask(frame, **options)


def test_sport_panels_preserve_provider_values_and_reject_unknown_revisions():
    from types import SimpleNamespace

    from dynamis_science.lab.studio.panels import panels
    from scripts.qualify_gaps import COLUMNS

    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *_: {"columns": COLUMNS}))
    beats = pl.DataFrame(dict(who=["P"] * 300, day=[1] * 300, beat=np.arange(300), rr=recording(rng(), 300)))
    for frame, run, table, offset, unit in [
        (lifts(rng(), 1)[0], LIFT, 0, 2, "kg"),
        (session(rng(), 600), dict(method="work_balance", intensity="p", time="s", critical=260,
                                   critical_se=5, capacity=20000, capacity_se=100), 2, 1, "J"),
        (beats, dict(method="heart_variability", interval="rr", recording="day", beat="beat"), 0, 5, "ms"),
    ]:
        body = dict(ask(frame, **run), sheet="s", request=dict(run=run), method=run["method"])
        plot = panels(lab, body)[0]
        assert plot["unit"] == unit and plot["level"] == .95
        rows = body["tables"][table]["rows"]
        assert len(rows) == len(plot["points"])
        for row, point in zip(rows, plot["points"], strict=True):
            assert [point[k] for k in ("estimate", "lower", "upper")] == row[offset:offset+3]
        assert not panels(lab, dict(body, model_version="unknown"))
        assert not panels(lab, dict(body, estimates_withheld=True))
