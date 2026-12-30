"""Dense joint Gaussian oracle for the sequential cohort estimator."""
from copy import deepcopy

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import analyse, dynamic
from dynamis_science.lab.response import Refusal


def cohort():
    rng = np.random.default_rng(10790017)
    panel = {}
    for i in range(9):
        rows = [(d, d, "dose", float(rng.uniform(.1, 2.5)), None) for d in range(12)]
        for d in range(12):
            time = d + (.25 if d % 2 else .5)
            rows.append((time, time + .1, "force" if d % 2 else "velocity", float(rng.normal()), .2))
        panel[str(i)] = rows
    panel["0"].append((12, 12, "force", 1., .2))
    return panel


def forecast(panel):
    return dynamic.cohort_forecast(panel, "0", 12, 4., .3, .7)


def test_direct_joint_conditioning():
    panel = cohort()
    result = forecast(panel)
    # Integrate out all random slopes at once, without filtering or posterior recycling.
    def loading(person, at):
        return sum(dose * np.exp(-(at-day)/4) for day, _, ch, dose, _ in panel[person]
                   if ch == "dose" and day < at)

    rows = [(person, t, loading(person, t), y) for person, history in panel.items()
            for t, known, ch, y, _ in history if known < 12 and ch != "dose"]
    rows.append(("0", 12, loading("0", 12), 0.))
    ids, times, design, y = map(np.asarray, zip(*rows))
    same = ids[:, None] == ids
    covariance = same * np.exp(-np.abs(times[:, None] - times) / 4)
    covariance += (.7**2 + same * .3**2) * np.outer(design, design)
    system = covariance[:-1, :-1] + np.eye(len(y)-1) * .2**2
    weights = np.linalg.solve(system, covariance[:-1, -1])
    expected = [weights @ y[:-1], covariance[-1, -1] - weights @ covariance[:-1, -1]]
    target = result["models"]["Partial pooling"]["latent"]
    np.testing.assert_allclose([target["mean"], target["variance"]], expected, rtol=1e-9, atol=1e-9)
    for _, name, value, mean, variance, error, loss in result["scores"]:
        assert error == pytest.approx((value - mean)**2)
        if name in result["models"]:
            assert loss == pytest.approx(.5 * (np.log(2*np.pi*variance) + error/variance))
    changed = deepcopy(panel)
    changed["0"][-1] = (12, 12, "force", 20., .2)
    changed["1"].append((5, 13, "velocity", 100., .2))
    assert forecast(changed)["models"] == result["models"]
    assert forecast(changed)["scores"] != result["scores"]


def test_exposure_records_required_and_unique():
    missing = cohort()
    missing["1"].pop(1)
    with pytest.raises(ValueError, match="Missing daily"):
        forecast(missing)
    duplicate = cohort()
    duplicate["2"].append(duplicate["2"][-1])
    with pytest.raises(ValueError, match="duplicate"):
        forecast(duplicate)


def test_cohort_sheet_admission():
    rows = [[p, t, k, *[x if ch == c else None for c in ("dose", "force", "velocity")]]
            for p, history in cohort().items() for t, k, ch, x, _ in history]
    names = ["who", "day", "known", "dose", "force", "velocity"]
    frame = pl.DataFrame(rows, schema=names, orient="row", strict=False)
    cols = {name: dict(type="number", role=None, unit=unit) for name, unit in
            zip(names, [None, "day", "day", "ratio", "N", "m/s"])}
    cols["who"].update(type="category", role="subject")
    cols["day"]["role"] = "time"
    req = dict(method="cohort_forecast", participant="0", known_day="known", daily_dose="dose",
               force_n="force", velocity_m_s="velocity", cutoff_day=12, decay_days=4, population_sd=.7,
               coefficient_prior_sd=.3, force_reference=0., force_per_latent_unit=1., force_noise_sd=.2,
               velocity_reference=0., velocity_per_latent_unit=1., velocity_noise_sd=.2,
               calibration_record="Synthetic unit fixture")
    def run():
        return analyse.run(frame, cols, analyse.Analyse(sheet="x", run=req).run)
    assert run()["tables"][2]["rows"] == forecast(cohort())["scores"]
    req["method"] = "new_participant"
    from scripts.qualify_saturation import generate
    from dynamis_science.lab.saturation import compare
    panel, _, _ = generate(107923003)
    frame = pl.DataFrame([[p, t, k, *[x if ch == c else None for c in ("dose", "force", "velocity")]]
                          for p, history in panel.items() for t, k, ch, x, _ in history],
                         schema=names, orient="row", strict=False)
    result = run()
    assert [table["rows"] for table in result["tables"]] == list(compare(panel, "0", 12, 4., .3, .7))
    assert result["status"] == "EXPLORATORY"
    req["method"] = "cohort_forecast"
    req["calibration_record"] = " " * 10
    with pytest.raises(Refusal, match="calibration"):
        run()
