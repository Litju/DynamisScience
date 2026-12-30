"""Conditional registered-grid intervals against scalar calculations."""
from math import gamma, pi, sqrt
from statistics import mean, stdev

import numpy as np
import pytest
from scipy.integrate import quad

from dynamis_science.lab.multimodal import gaussian_band
from dynamis_science.lab.response import Refusal
from scripts.qualify_multimodal import ask, traces


@pytest.mark.parametrize("count", [1, 2])
def test_separate_group_limits(count):
    rng = np.random.default_rng(491)
    groups = [rng.normal(size=(10, 101)), rng.normal(2, 4, size=(16, 101))][:count]
    centre, low, high, diagnostics = gaussian_band(groups)
    for group, (n, df, alpha, critical) in zip(groups, diagnostics, strict=True):
        assert n == len(group) and df == n-1
        norm = gamma(n/2) / (sqrt(df*pi)*gamma(df/2))
        area, _ = quad(lambda x: norm*(1+x*x/df)**(-n/2), critical, np.inf, epsabs=1e-13)
        assert abs(2*area - .05/(101*count)) < 1e-11
    for i, cols in enumerate(zip(*(g.T for g in groups), strict=True)):
        expected = mean(cols[-1]) - (mean(cols[0]) if count == 2 else 0)
        radius = sum(stdev(x)*d[-1]/sqrt(len(x)) for x, d in zip(cols, diagnostics, strict=True))
        assert (centre[i], low[i], high[i]) == pytest.approx((expected, expected-radius, expected+radius))
    groups[0][:, 0] = 0
    with pytest.raises(Refusal, match="variation"):
        gaussian_band(groups)


def test_registered_grid_and_timing_keep_distinct_limitations():
    frame = traces(np.random.default_rng(42), [("A", 1.)]*12)
    run = dict(method="registered_curves", outcome="y", landmarks=["p1","p2"],
               maximum_gap=.02, landmark_error_bound=.01)
    fit = ask(frame, **run, gaussian_grid=True)
    assert fit["model_version"] == "landmark-grid/2"
    assert "Bonferroni" in fit["reading"] and "timing" in fit["tables"][-1]["title"].lower()
    assert "Strong skew" in " ".join(fit["cautions"])
    assert fit == ask(frame, **run, gaussian_grid=True, seed=313)
    exploratory = ask(frame, **run)
    assert "Exploratory" in exploratory["reading"]
    assert "213 of 256" in " ".join(exploratory["cautions"])
