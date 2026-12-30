"""Carry the same immutable synthetic sheet through every analysis entry point."""
import csv
import json
import math
import subprocess
import sys

import numpy as np
import pytest

from dynamis_science.lab.response import Refusal

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.studio import research


def fixture(method):
    fields = dict(person=dict(type="category", role="subject"), time=dict(type="number", role="time", unit="s"),
                  signal=dict(type="number", unit="N"))
    if method == "new_participant":
        from scripts.qualify_saturation import generate
        panel, _, _ = generate(107923004)
        fields = dict(person=dict(type="category", role="subject"),
                      time=dict(type="number", role="time", unit="day"),
                      known=dict(type="number", unit="day"), dose=dict(type="number", unit="ratio"),
                      force=dict(type="number", unit="N"), velocity=dict(type="number", unit="m/s"))
        rows = [(f"P{p}", t, known, *[v if channel == c else None for c in ("dose","force","velocity")])
                for p, records in panel.items() for t, known, channel, v, _ in records]
        return fields, rows, dict(participant="P0", known_day="known", daily_dose="dose", force_n="force",
            velocity_m_s="velocity", cutoff_day=12, decay_days=4, population_sd=.7, coefficient_prior_sd=.3,
            force_reference=0., force_per_latent_unit=1., force_noise_sd=.2, velocity_reference=0.,
            velocity_per_latent_unit=1., velocity_noise_sd=.2, calibration_record="Synthetic calibrated dose fixture")
    if method == "measurement_value":
        fields = dict(state=dict(type="category"), action=dict(type="category"), prior=dict(type="number"),
                      positive=dict(type="number"), points=dict(type="number", unit="points"))
        rows = [(f"S{i}", f"A{j}", [.4,.6][i], [.2,.8][i], 10*(i==j)) for i in range(2) for j in range(2)]
        return fields, rows, dict(state="state", alternative="action", prior_probability="prior",
            positive_probability="positive", utility="points", cost_per_reading=.5, maximum_readings=6,
            seed=108000001, draws=65536, decision_model_reference="Synthetic matching decision",
            measurement_reference="Synthetic binary test", independent_given_fixed_state=True,
            model_qualification_reviewed=True)
    if method == "decimate":
        fields.update(trial=dict(type="category"), known=dict(type="number", unit="s"))
        rows = [("P", i/1000, math.cos(i/10), "T", i/1000+.01) for i in range(501) if i != 170]
        return fields, rows, dict(participant="P", trial_column="trial", trial_value="T", known_seconds="known",
          signal="signal", grid_start_seconds=0, sample_rate_hz=1000, expected_samples=501, factor=2,
          cutoff_seconds=1, acquisition_record="Synthetic 1 kHz clock")
    if method == "trace_projection":
        fields.update(split=dict(type="category"))
        rows = [(f"P{i}", t, 100+i*t, "train" if i < 8 else "test")
                for i in range(10) for t in (0, .1, .3, .4)]
        return fields, rows, dict(outcome="signal", partition="split", maximum_gap_seconds=.2)
    fields["time"]["unit"] = "day"
    fields.update(known=dict(type="number", unit="day"), sd=dict(type="number", unit="N"))
    rows = [(f"P{i}", t, 100+i+t*.1*i, t, .5) for i in range(8) for t in (0, 2, 5, 9)]
    rows.extend([("P1", 12, 102, 12, .5), ("P8", 12, 108, 12, .5)])
    return fields, rows, dict(outcome="signal", measurement_sd="sd", known_day="known", cutoff_day=9,
        intercept_mean=100, slope_mean=0, intercept_prior_sd=5, slope_prior_sd=.5,
        person_intercept_sd=3, person_slope_sd=.3, intercept_slope_correlation=-.3,
        residual_sd=1.5, decay_days=3, calibration_record="Synthetic independent calibration",
        design_and_missingness_reviewed=True, measurement_calibration_verified=True)


def alike(a, b):
    """The same result from another process, which may round the last digits differently."""
    if isinstance(a, dict):
        assert a.keys() == b.keys()
        for k in a:
            alike(a[k], b[k])
    elif isinstance(a, list):
        assert len(a) == len(b)
        for x, y in zip(a, b):
            alike(x, y)
    else:
        assert type(a) is type(b) and a == (pytest.approx(b, rel=1e-9, abs=1e-12, nan_ok=True) if isinstance(b, float) else b)


@pytest.mark.parametrize("method", ["new_participant", "decimate", "trace_projection", "random_slopes", "measurement_value"])
def test_panel_and_trace_routes(tmp_path, method):
    fields, rows, options = fixture(method)
    path = tmp_path/"source.csv"
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(list(fields))
        writer.writerows(rows)
    folder = tmp_path/"workspace"
    lab = Lab(folder)
    sheet = lab.call("add_sheet", dict(path=str(path), name="Samples", origin="SYNTHETIC", columns=fields))
    if method == "random_slopes":
        # Preserve the original noiseless fixture as a negative control.
        with pytest.raises(Refusal, match="Predictive diagnostic"):
            lab.call("analyse", dict(sheet=sheet["digest"], run=dict(method=method, **options)))
        rng = np.random.Generator(np.random.PCG64(107790000))
        path = tmp_path/"noisy.csv"
        with path.open("w", encoding="utf8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(list(fields))
            writer.writerows((who, day, y+rng.normal(0, 1.5), known, sd) for who, day, y, known, sd in rows)
        sheet = lab.call("add_sheet", dict(path=str(path), name="Noisy", origin="SYNTHETIC", columns=fields))
    request = dict(sheet=sheet["digest"], run=dict(method=method, **options))
    manual = lab.call("analyse", request)
    body = dict(capability="analyse", request=request)
    preview = research.ask(lab, body)
    saved = research.ask(lab, dict(body, keep=True, preview=preview["preview"]))
    review = lab.review_workflow(dict(question="Examine repeated measurements", steps=[request]))
    reviewed = lab.execute_workflow_review(review)
    cli = subprocess.check_output([sys.executable, "-B", "-X", "utf8", "-m", "dynamis_science.lab",
                                   str(folder), "analyse", json.dumps(request)], timeout=60)
    assert manual["tables"] == saved["tables"] == preview["tables"]
    alike(json.loads(cli)["tables"], manual["tables"])
    assert reviewed["tables"] == [dict(t, title="1. "+t["title"]) for t in manual["tables"]]
    reopened = Lab(folder)
    assert research.result(reopened, saved["digest"])["tables"] == manual["tables"]
    assert reopened.call("replay", dict(digest=saved["digest"]))["matches"]

    ports = {"random_slopes": "score_gain", "trace_projection": "reconstruction_error", "decimate": "filtered_signal"}
    if method in ports:
        summary = dict(sheet=sheet["digest"], run=dict(method="result_summary", source=1, port=ports[method]))
        flow = dict(question="Examine derived values", steps=[request, summary],
                    links=[dict(role="methodologist", note="Confirm scope", requires=[]),
                           dict(role="critic", note="Check distribution", requires=[1])])
        body = dict(capability="workflow", request=flow)
        preview = research.ask(lab, body)
        frozen = lab.execute_workflow_review(lab.review_workflow(flow))
        cli = subprocess.check_output([sys.executable, "-B", "-X", "utf8", "-m", "dynamis_science.lab",
                                       str(folder), "workflow", json.dumps(flow)], timeout=60)
        assert preview["tables"] == frozen["tables"]
        alike(json.loads(cli)["tables"], preview["tables"])
        assert Lab(folder).call("replay", dict(digest=frozen["digest"]))["matches"]
