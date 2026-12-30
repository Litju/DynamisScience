"""Aggregation tests for corrected synthetic forecast origins."""
import pytest

from scripts.qualify_forecast_origins import summarize


def result(n=100, coverage=.95, crps=.8):
    metrics = dict(count=n, coverage=coverage, crps=crps, simple=1., gain=1-crps, no_load_gain=.1)
    return dict(status="computed", metrics=dict(force=metrics, speed=metrics), noise_inside=True, gain_over_one_sensor=.01)


def test_cluster_weighting_and_incomplete_runs():
    panel = summarize("nominal", [result(10, .8), result(90, 1.)])
    assert panel["force"]["pooled"] == pytest.approx(.98)
    assert panel["force"]["mcse"] == pytest.approx(.036)
    assert not panel["meets_screen"]
    assert not summarize("triple", [dict(status="refused")]*100)["meets_screen"]


def test_prior_screen_and_crashes_remain_distinct():
    passed = [result()]*99
    assert summarize("nominal", passed+[dict(status="refused")])["meets_screen"]
    assert not summarize("nominal", passed+[dict(status="error")])["meets_screen"]
    close = [result(crps=1.01)]*100
    assert summarize("no_effect", close)["meets_screen"]
    assert not summarize("nominal", close)["meets_screen"]
    assert not summarize("fatigue", [result(coverage=.91)]*100)["meets_screen"]
