"""Registration, fusion and device drift against exact constructions and dense references."""
import numpy as np
import polars as pl
import pytest
from scipy import optimize, stats

from dynamis_science.lab import multimodal as mm
from dynamis_science.lab.response import Refusal
from scripts.qualify_multimodal import ask, traces


def test_lining_up_removes_pure_timing_differences():
    knots = np.array([[0, .2, .5, 1], [0, .35, .8, 1.2], [0, .3, .6, .9]])
    target = knots.mean(0)
    u = np.linspace(target[0], target[-1], 50)
    level = [3., 9., 2., 4.]
    for k in knots:
        t = np.unique(np.r_[np.linspace(0, k[-1], 400), k])
        assert mm.warp(t, np.interp(t, k, level), k, target, u) == pytest.approx(np.interp(u, target, level), abs=1e-9)


def test_band_limit_matches_the_known_cases():
    rng = np.random.default_rng(1)
    one = rng.normal(size=(12, 1))
    _, low, high, limit, df = mm.band([one], 20000, rng)
    assert df == pytest.approx(11) and limit == pytest.approx(stats.t.ppf(.975, 11), abs=.05)       # one point: the t interval
    many = rng.normal(size=(400, 20))
    limit = mm.band([many], 20000, rng)[3]
    assert limit == pytest.approx(stats.norm.ppf((1 + .95 ** (1 / 20)) / 2), abs=.08)                # independent points: Sidak


def test_curves_report_timing_and_refuse_disordered_events():
    frame = traces(np.random.default_rng(2), [("A", 1.)] * 12 + [("B", 1.)] * 12)
    out = ask(frame, method="registered_curves", outcome="y", landmarks=["p1", "p2"], by="g", maximum_gap=.02, draws=1000)
    spread = out["tables"][2]["rows"][0]
    assert spread[1] < spread[0] and spread[2] == pytest.approx(100 * (1 - spread[1] / spread[0]))
    first = frame.unique("who").sort("who")
    a, b = (first.filter(pl.col("g") == v)["p1"].to_numpy() for v in "AB")
    assert out["tables"][1]["rows"][0][6] == pytest.approx(stats.ttest_ind(b, a, equal_var=False).pvalue)
    run = dict(method="registered_curves", outcome="y", maximum_gap=.02, draws=1000)
    with pytest.raises(Refusal, match="not in order"):
        ask(frame, landmarks=["p2", "p1"], **run)
    with pytest.raises(Refusal, match="gap"):
        ask(frame, landmarks=["p1", "p2"], **run | dict(maximum_gap=.001))


def test_registration_refuses_stitched_sessions_even_with_increasing_clocks():
    from dynamis_science.lab import analyse
    from scripts.qualify_multimodal import COLUMNS, CAT
    frame = traces(np.random.default_rng(3), [("A", 1.)]*12).with_columns(
        trial_id=pl.lit("003"), session_id=pl.when(pl.col("t")<.4).then(pl.lit("01")).otherwise(pl.lit("02")))
    fields = COLUMNS | dict(trial_id=CAT | dict(role="trial"), session_id=CAT)
    run = dict(method="registered_curves", outcome="y", landmarks=["p1","p2"], maximum_gap=.02, draws=1000)
    with pytest.raises(Refusal, match="one acquisition"):
        analyse.run(frame, {key: fields[key] for key in frame.columns}, analyse.Analyse(sheet="s", run=run).run)


def sensors():
    rng = np.random.default_rng(3)
    rows = [("P", float(t), float(t) + (0 if c == "a" else 2.5), c, 50 + rng.normal(0, 1), 1. + (c == "b"), "ok") for t in range(8) for c in "ab"]
    rows[4] = (*rows[4][:4], 500., 1., "bad")
    return pl.DataFrame(rows, schema=["who", "t", "known", "channel", "y", "sd", "mark"], orient="row")


FUSE = dict(method="sensor_fusion", participant="P", value="y", channel="channel", known="known", noise_sd="sd", quality="mark", accept=["ok"], start_mean=50, start_sd=4, drift_sd=.7, every=1, maximum_age=3, channels_calibrated_to_one_scale=True)


def test_fusion_matches_a_dense_gaussian_condition_at_every_time():
    frame = sensors()
    out = ask(frame, **FUSE)
    good = frame.filter(pl.col("mark") == "ok")
    for at, m, low, high, _, n, waiting, _ in out["tables"][0]["rows"]:
        use = good.filter((pl.col("t") <= at) & (pl.col("known") <= at))
        assert len(use) == n and waiting == len(good.filter(pl.col("t") <= at)) - n
        if m is None:
            continue
        t, y, sd = (use[c].to_numpy() for c in ("t", "y", "sd"))
        start = t.min()                                     # the walk starts at the first reading that is used
        K = 16 + .49 * (np.minimum(t[:, None], t) - start) + np.diag(sd ** 2)
        k = 16 + .49 * (t - start)
        assert m == pytest.approx(50 + k @ np.linalg.solve(K, y - 50), rel=1e-9)
        assert ((high - low) / 2 / 1.959963984540054) ** 2 == pytest.approx(16 + .49 * (at - start) - k @ np.linalg.solve(K, k), rel=1e-9)


def test_fusion_never_uses_the_future_or_a_rejected_reading():
    frame = sensors()
    rows = ask(frame, **FUSE)["tables"][0]["rows"]
    changed = frame.with_columns(y=pl.when((pl.col("known") > 4) | (pl.col("mark") == "bad")).then(pl.col("y") + 1000).otherwise(pl.col("y")))
    after = ask(changed, **FUSE)["tables"][0]["rows"]
    assert [row[:7] for row in rows if row[0] <= 4] == [row[:7] for row in after if row[0] <= 4]
    assert ask(frame.with_columns(y=pl.col("y") + pl.when(pl.col("channel") == "b").then(9).otherwise(0)), **FUSE)["compatible"] is False
    with pytest.raises(Refusal, match="one scale"):
        ask(frame, **FUSE | dict(channels_calibrated_to_one_scale=False))
    with pytest.raises(Refusal, match="not earlier"):
        ask(frame.with_columns(known=pl.col("t") - 1), **FUSE)


def test_device_correction_solves_the_prediction_equation():
    rng = np.random.default_rng(5)
    t, x = np.repeat([0., 10, 20, 30], 3), np.tile([10., 20, 30], 4)
    y = 2 + .9 * x + .05 * t + rng.normal(0, .3, 12)
    frame = pl.DataFrame(dict(t=t, ref=x, y=y))
    run = dict(method="device_drift", device="y", reference="ref", correct_at=25, device_reading=21., allowed_error=2)
    _, true, low, high, *_ = ask(frame, **run)["tables"][1]["rows"][0]
    X = np.column_stack([np.ones(12), x, t])
    b, inv = np.linalg.lstsq(X, y, rcond=None)[0], np.linalg.inv(X.T @ X)
    s2 = ((y - X @ b) ** 2).sum() / 9

    def score(z):
        v = np.array([1, z, 25.])
        return (21 - v @ b) / np.sqrt(s2 * (1 + v @ inv @ v))
    q = stats.t.ppf(.975, 9)
    assert score(true) == pytest.approx(0, abs=1e-9)
    assert low == pytest.approx(optimize.brentq(lambda z: score(z) - q, 0, true), rel=1e-7)
    assert high == pytest.approx(optimize.brentq(lambda z: score(z) + q, true, 50), rel=1e-7)
    with pytest.raises(Refusal, match="outside the levels"):
        ask(frame, **run | dict(device_reading=80.))
    with pytest.raises(Refusal, match="do not cover"):
        ask(frame, **run | dict(correct_at=200))
