import numpy as np
import polars as pl
import pytest
from scipy.linalg import block_diag

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal


def test_augmented_precision_and_future_isolation():
    times = np.array([0., 2., 5., 9.])
    rows = [(str(i), t, t, 100+i+t*np.sin(i), .5) for i in range(8) for t in times]
    future = [("0", 12., 12., 98., .5), ("8", 12., 12., 108., .5)]
    cols = dict(who=dict(type="category", role="subject", unit=None))
    for name in ("day", "known", "y", "sd"):
        cols[name] = dict(type="number", unit="day" if name in ("day", "known") else "N",
                          role="time" if name == "day" else None)
    config = dict(method="random_slopes", outcome="y", measurement_sd="sd", known_day="known", cutoff_day=9,
                  intercept_mean=100, slope_mean=0, intercept_prior_sd=5, slope_prior_sd=.5,
                  person_intercept_sd=3, person_slope_sd=.3, intercept_slope_correlation=-.3,
                  residual_sd=1.5, decay_days=3, calibration_record="Independent calibration",
                  design_and_missingness_reviewed=True, measurement_calibration_verified=True)

    def run(values):
        frame = pl.DataFrame(values, schema=list(cols), orient="row")
        req = analyse.Analyse(sheet="x", run=config)
        from dynamis_science.lab.studio.diagnostics import diagnostics
        tables = analyse.run(frame, cols, req.run)["tables"]
        body = dict(tables=tables, method="random_slopes", request=dict(run=config))
        summary = diagnostics(body)
        assert summary["slope"] == tables[0]["rows"][0][3]
        for row in tables[1]["rows"]:
            item = next(g for g in summary["gains"] if g["group"] == row[0])
            assert item["gain"] == pytest.approx(row[7] - row[11])
        assert diagnostics(dict(body, estimates_withheld=True)) is None
        return [t["rows"] for t in tables]

    estimates, scores, tails = run(rows+future)
    design = np.column_stack([np.ones(4), times])
    x = np.column_stack([np.tile(design, (8, 1)), np.kron(np.eye(8), design)])
    residual = 2.25*np.exp(-abs(times[:, None]-times)/3)+.25*np.eye(4)
    precision = np.kron(np.eye(8), np.linalg.inv(residual))
    prior = block_diag(np.diag([25, .25]), np.kron(np.eye(8), [[9, -.27], [-.27, .09]]))
    covariance = np.linalg.inv(np.linalg.inv(prior)+x.T @ precision @ x)
    beta = covariance @ x.T @ precision @ np.array([r[3]-100 for r in rows])
    for i, row in enumerate(estimates):
        contrast = np.eye(2, 18)
        if i:
            contrast[:, 2*i:2*i+2] = np.eye(2)
        assert row[2:4] == pytest.approx(contrast @ beta+[100, 0], abs=1e-8)
        assert row[4] == pytest.approx(np.sqrt((contrast @ covariance @ contrast.T)[1, 1]), abs=1e-8)
    changed, other, checks = run(rows+[("0", 12., 12., 300., .5), future[1]])
    assert changed == estimates and tails == checks
    assert scores[0][4:7] == other[0][4:7] and scores[0][7] != other[0][7]
    assert scores[1] == other[1]
    assert [r[0] for r in scores] == ["returning", "unseen"]
    with pytest.raises(Refusal, match="delayed"):
        run([("0", 0., 11., 100., .5)]+rows[1:]+future)
    with pytest.raises(Refusal, match="eight"):
        run(rows[4:]+future)
    with pytest.raises(Refusal, match="one future"):
        run(rows)
    with pytest.raises(Refusal, match="Predictive diagnostic"):
        run([(w, t, k, y + 100*(t == 2), sd) for w,t,k,y,sd in rows]+future)
    config["measurement_calibration_verified"] = False
    with pytest.raises(Refusal, match="Verify measurement"):
        run(rows+future)
