"""RES-1003 known truth and independent later trials. See recovery-speed-protocol.md."""
from math import exp

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal

FIELDS = dict(who=dict(type="category", role="subject"), protocol=dict(type="category", role="protocol"),
              day=dict(type="number", role="time", unit="day"), power=dict(type="number", unit="W"),
              duration=dict(type="number", unit="s"), recovered=dict(type="number", unit="J"))
FIELDS = {name: {"role": None, "unit": None} | spec for name, spec in FIELDS.items()}
OPTIONS = dict(time="day", intensity="power", recovery_duration="duration", recovered_work="recovered",
               independent_depletion_trials_reviewed=True, critical=300, critical_se=0, capacity=20000, capacity_se=0)


def trials(speed, noise=(.02, -.01, 0, 0, 0, 0)):
    duration = [30, 60, 90, 120, 60, 90, 45, 105]
    recovered = [20000*(1-exp(-speed*t/100-e)) for t, e in zip(duration, [*noise, 0, 0], strict=True)]
    return pl.DataFrame(dict(who=["A"]*8, protocol=["one"]*8, day=range(8), power=[100]*8,
                             duration=duration, recovered=recovered))


def fit(frame, **options):
    request = analyse.Analyse(sheet="s", run=dict(method="work_balance", **(OPTIONS | options)))
    return analyse.run(frame, FIELDS, request.run)["tables"]


@pytest.mark.parametrize("rate", [1., 1.35])
def test_recovery_reference_and_later_trials(rate):
    frame = trials(rate)
    params, later, error = fit(frame)
    assert abs(params["rows"][0][0]-rate) < 1e-10
    assert all(abs(row[1]-row[4]) < 1e-8 and row[2] < row[4] < row[3] for row in later["rows"])
    personal, baseline, count = error["rows"][0]
    assert personal < 1e-8 and count == 2
    assert baseline < 1e-8 if rate == 1 else baseline > personal
    changed = frame.with_columns(recovered=pl.when(pl.col("day")>=6).then(1000).otherwise(pl.col("recovered")))
    assert fit(changed)[0] == params


def test_slowing_warning_follows_results_and_history():
    from dynamis_science.lab.lab import presentation

    request = analyse.Analyse(sheet="s", run=dict(method="work_balance", **OPTIONS))
    result = analyse.run(trials(1.35), FIELDS, request.run)
    assert any("1 of 800" in message for message in result["cautions"])
    frozen = dict(nodes=[dict(model_version="conditional-recovery/1"), dict(model_version="rr-welch/1")], cautions=[])
    view = presentation(frozen)
    assert "1 of 800" in view["cautions"][0] and "leakage" in view["cautions"][1]
    assert presentation(view) == view and frozen["cautions"] == []


def test_conditional_interval_coverage():
    rng = np.random.Generator(np.random.PCG64(1003009))
    covered = 0
    for _ in range(200):
        params = fit(trials(1.35, rng.normal(0, .025, 6)))[0]["rows"][0]
        covered += params[1] <= 1.35 <= params[2]
    assert 180 <= covered <= 198, covered


def test_recovery_refuses_unsupported_trials():
    f = trials(1.35)
    for bad in (f.reverse(), f.head(7), f.with_columns(power=pl.lit(300)),
                f.with_columns(duration=pl.lit(60)), f.with_columns(recovered=pl.lit(20000)),
                f.with_columns(duration=pl.when(pl.col("day")==7).then(121).otherwise(pl.col("duration")))):
        with pytest.raises(Refusal):
            fit(bad)
    with pytest.raises(Refusal):
        fit(f, independent_depletion_trials_reviewed=False)


def test_individual_recovery_interfaces(tmp_path):
    from test_extension_routes import check_interfaces
    check_interfaces(tmp_path, "work_balance", FIELDS, trials(1.35).rows(), OPTIONS)


def test_later_recovery_misses_are_visible_without_mutating_the_fit():
    from copy import deepcopy
    from dynamis_science.lab.studio.diagnostics import diagnostics

    frame = trials(1.35)
    shifted = frame.with_columns(recovered=pl.when(pl.col("day")>=6).then(1000).otherwise(pl.col("recovered")))
    for data, misses in [(frame,0),(shifted,2)]:
        result = dict(method="work_balance", request=dict(run=dict(method="work_balance")),
                      tables=fit(data), model_version="conditional-recovery/1")
        saved = deepcopy(result)
        check = diagnostics(result)["recovery"]
        assert result == saved and check["outside"] == misses
        assert [check["personal"],check["reference"],check["count"]] == result["tables"][2]["rows"][0]
        assert diagnostics(result | dict(estimates_withheld=True)) is None
        result["tables"][1]["rows"][0][2] = None
        assert diagnostics(result) is None
