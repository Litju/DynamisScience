"""Boundary isolation and a dense joint-normal oracle at a non-grid endpoint."""
import numpy as np
import polars as pl
import pytest

from dynamis_science.lab.response import Refusal
from scripts.qualify_multimodal import ask

OPTIONS = dict(method="sensor_fusion", participant="P", value="y", channel="channel", known="known",
               noise_sd="sd", start_mean=50., start_sd=4., drift_sd=2., every=1., maximum_age=2.,
               channels_calibrated_to_one_scale=True, fusion_cutoff=3.25)


def data():
    return pl.DataFrame(dict(who=["P"]*4, t=[0., 1., 2., 3.], known=[.1, 1., 3.25, 3.],
                             channel=["a", "b", "a", "b"], y=[51., 49., 54., 55.], sd=[2., 3., 2., 3.]))


def future(frame):
    n = 16
    return frame.vstack(pl.DataFrame(dict(who=["P"]*n, t=[1.5]*n, known=[3.251]*n,
                        channel=[f"late{i}" for i in range(n)], y=[1e12]*n, sd=[-1.]*n)))


def test_cutoff_uses_no_late_value_channel_or_diagnostic():
    frame = data()
    out = ask(frame, **OPTIONS)
    assert out == ask(future(frame), **OPTIONS)
    grid = out["tables"][0]["rows"]
    assert [r[0] for r in grid] == [0, 1, 2, 3, 3.25]
    assert grid[-2][5:7] == [3,1] and grid[-1][5:7] == [4,0]
    t = frame["t"].to_numpy()
    sigma = 16+4*np.minimum.outer(t,t)+np.diag(frame["sd"].to_numpy()**2)
    weights = np.linalg.solve(sigma, 16+4*t)
    centre = 50+weights@(frame["y"].to_numpy()-50)
    radius = 1.959963984540054*np.sqrt(16+4*3.25-weights@(16+4*t))
    assert grid[-1][1:4] == pytest.approx([centre,centre-radius,centre+radius])
    with pytest.raises(Refusal, match="stale"):
        ask(frame, **(OPTIONS | dict(fusion_cutoff=5.1)))


def test_positive_cutoff_excludes_future_diagnostics():
    options = OPTIONS | dict(positive_filter_reviewed=True)
    frame = data()
    fit = ask(frame, **options)
    assert fit == ask(future(frame), **options)
    assert fit["tables"][0]["rows"][-1][0] == 3.25
    assert fit["model_version"] == "as-of-positive/2"
    with pytest.raises(Refusal, match="stale"):
        ask(frame, **(options | dict(fusion_cutoff=6.)))
