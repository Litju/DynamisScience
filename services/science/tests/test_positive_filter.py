"""Independent quadrature, chronological isolation and prespecified latent forecasts."""
import numpy as np
import polars as pl
import pytest
from scipy.integrate import quad

from dynamis_science.lab.multimodal import positive_filter
from dynamis_science.lab.response import Refusal
from scripts.qualify_multimodal import ask

OPTIONS = dict(participant="P", value="y", channel="channel", known="known", noise_sd="sd",
               start_mean=50., start_sd=4., drift_sd=2., every=1., maximum_age=2.,
               channels_calibrated_to_one_scale=True, positive_filter_reviewed=True)


def sample(seed=490100):
    rng = np.random.default_rng(seed)
    start = np.log1p((4/50)**2)
    step = np.log1p((2/50)**2)
    x = rng.lognormal(np.log(50)-start/2, np.sqrt(start))
    rows = []
    for t in range(10):
        rows.append(("P", float(t), float(t), "ab"[t%2], x+rng.normal(0, 2), 2.))
        x *= rng.lognormal(-step/2, np.sqrt(step))
    return pl.DataFrame(rows, schema=["who", "t", "known", "channel", "y", "sd"], orient="row"), x


def test_positive_moment_against_adaptive_integral():
    variance = np.log1p((4/50)**2)

    def moment(order):
        def term(z):
            x = 50*np.exp(np.sqrt(variance)*z-variance/2)
            return x**order*np.exp(-.5*(z*z+((53-x)/2)**2))
        return quad(term, -12, 12, epsabs=1e-11)[0]

    for end in (0., 1.):
        state, _ = positive_filter([(0., 0., "a", 53., 2.)], 0., end, 50., 4., 2., 2049)
        assert state[0] == pytest.approx(moment(1)/moment(0), rel=1e-6)
        assert 0 < state[1] < state[0] < state[2]


def test_positive_arrival_and_support():
    frame, _ = sample()
    frame = frame.with_columns(known=pl.when(pl.col("t") == 2).then(5.).otherwise(pl.col("known")))
    other = frame.with_columns(y=pl.when(pl.col("t") == 2).then(pl.col("y")+2.).otherwise(pl.col("y")))
    a, b = [ask(f, method="sensor_fusion", **OPTIONS)["tables"][0]["rows"] for f in (frame, other)]
    assert [v[:7] for v in a[:5]] == [v[:7] for v in b[:5]]
    assert a[2][-1] != b[2][-1] and a[5][1] != b[5][1]
    with pytest.raises(Refusal, match="starting mean"):
        ask(frame, method="sensor_fusion", **(OPTIONS | dict(start_mean=0.)))
    with pytest.raises(Refusal, match="predictive support"):
        ask(frame.with_columns(y=pl.lit(300.)), method="sensor_fusion", **OPTIONS)


def test_positive_held_out(record_testsuite_property):
    errors = []
    for seed in range(490100, 490140):
        frame, truth = sample(seed)
        estimate, _ = positive_filter([row[1:] for row in frame.rows()], 0., 10., 50., 4., 2., 2049)
        errors.append([estimate[1] <= truth <= estimate[2], (estimate[0]-truth)**2, (frame["y"][-1]-truth)**2])
    for key, value in zip(("coverage", "mse", "persistence_mse"), np.mean(errors, axis=0)):
        record_testsuite_property("positive_"+key, float(value))
    assert len(errors) == 40 and np.isfinite(errors).all()
