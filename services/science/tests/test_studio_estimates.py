from types import SimpleNamespace

import polars as pl

from dynamis_science.lab.studio.estimates import estimates
from scripts.qualify_general import ask


def test_pooling_uses_hartung_knapp_bounds_and_never_the_adjacent_se():
    run = dict(method="random_effects", study="who", estimate="y", standard_error="se", independent_studies=True)
    frame = pl.DataFrame(dict(who=list("abcdefgh"), y=[1., 2., 4., 2., 3., 4., 1., 2.], se=[.2] * 8))
    tables = ask(frame, **run)
    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *_: {"columns": {"y": {"unit": "cm"}}}))
    result = dict(sheet="s", method="random_effects", request=dict(run=run), tables=tables)
    figure = estimates(lab, result)
    mean, se, low, high, _ = tables[0]["rows"][0]
    assert figure["unit"] == "cm" and figure["interval"] == "Hartung-Knapp"
    assert figure["items"] == [dict(v=mean, low=low, high=high, name="Average effect", day=None)]
    assert estimates(lab, result | dict(withdrawn=["old"])) is None
    tables[0]["rows"][0] = [mean, se, None, None, None]
    withheld = estimates(lab, result)
    assert withheld["level"] is None and withheld["items"][0]["low"] is None
    tables[0]["head"][2] = "Unrelated"
    assert estimates(lab, result) is None


def test_agreement_bias_is_not_a_prediction_interval():
    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *_: {"columns": {"x": {"unit": "N"}}}))
    run = dict(method="paired_agreement", first_reading="x")
    table = dict(head=["Bias", "Low 95% CI", "High 95% CI", "Lower limit", "Upper limit"],
                 rows=[[1, .3, 1.7, -7, 9]])
    figure = estimates(lab, dict(sheet="s", method=run["method"], request=dict(run=run), tables=[table]))
    assert figure["items"] == [dict(name="Mean paired bias", v=1, low=.3, high=1.7, day=None)]


def test_growth_does_not_join_across_a_withheld_band():
    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *_: {"columns": {"x": {"unit": "N"}}}))
    run = dict(method="growth", outcome="x")
    table = dict(head=["Day", "Mean (k=6)", "Low", "High", "Mean (k=10)"],
                 rows=[[0, 10, 9, 11, 10], [1, 13, None, None, 12]])
    figure = estimates(lab, dict(sheet="s", method=run["method"], request=dict(run=run), tables=[table]))
    assert figure["level"] is None and all(mark["low"] is None for mark in figure["items"])


def test_agreement_point_does_not_inherit_consistency_or_change_limits():
    from dynamis_science.lab.studio.panels import panels
    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *_: {"columns": {"force": {"unit": "N"}}}))
    run = dict(method="reliability", outcome="force")
    result = dict(sheet="s", method="reliability", request=dict(run=run), tables=[
        dict(head=["Measure", "Value", "Low 95%", "High 95%"],
             rows=[["TE", 1, .9, 1.2], ["MDC", 3, 2, 4], ["Consistency", .8, .5, .9],
                   ["Agreement", .7, None, None]]),
        dict(rows=[["B minus A", 1, -.1, 2, -9, 11]])])
    error, consistency, agreement, change = panels(lab, result)
    assert error["unit"] == change["unit"] == "N" and not consistency["unit"]
    assert agreement["level"] is None and agreement["points"][0]["lower"] is None
    assert consistency["points"][0]["lower"] == .5
    assert change["points"][0]["lower"] == -.1 and change["points"][0]["upper"] == 2


def test_change_point_without_provider_fit_has_no_selected_level_or_interval():
    from dynamis_science.lab.studio.panels import panels
    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *_: {"columns": {}}))
    run = dict(method="change_point", outcome="power", time="day")
    result = dict(sheet="s", method="change_point", model_version="sup-ar1-one-change/1",
                  request=dict(run=run), tables=[dict(rows=[[.4, 12]]), dict(rows=[[1, 250], [2, 260]])])
    assert not panels(lab, result)
