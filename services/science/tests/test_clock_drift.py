"""Independent linear-program bounds and a calibrated signal on an irregular clock."""
import numpy as np
import pytest
from scipy.optimize import linprog

from dynamis_science.lab.advanced import clock_bounds, clock_region
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal
from test_panel_trace_routes import alike


def test_marker_bounds_against_linear_programs():
    times = np.linspace(0, 10, 6)
    design = np.column_stack((times, np.ones(len(times))))
    for seed in range(107810000, 107810064):
        rng = np.random.Generator(np.random.PCG64(seed))
        reference = 1 + 1.001*times + rng.uniform(-.001, .001, len(times))
        vertices = clock_region(list(zip(times, reference)), .001, 3000)
        for t in range(11):
            low, centre, high = clock_bounds(vertices, t)
            assert low <= centre <= high and low <= 1 + 1.001*t <= high
            for sign, bound in ((1, low), (-1, high)):
                fit = linprog([sign*t, sign], np.vstack((design, -design)),
                              np.r_[reference+.001, -reference+.001],
                              bounds=[(.997, 1.003), (None, None)],
                              options={"primal_feasibility_tolerance": 1e-10, "dual_feasibility_tolerance": 1e-10})
                assert fit.success
                assert abs(sign*fit.fun - bound) < 1e-8, (seed, t, sign)


def test_clock_calibration_and_cutoff(tmp_path):
    path = tmp_path / "trial.csv"
    path.write_text("""person,trial,event,known,force,speed,marker
A,T,0,2,,,1
A,T,2,4,,,3.002
A,T,4,7,,,5.004
A,T,5,20,,,12
A,T,0,2,,3,
A,T,2,4,,7.004,
A,T,4,6,,11.008,
A,T,2.001,3,80,,
A,T,4.003,5,90,,
""")
    fields = dict(person=dict(type="category", role="subject"), trial=dict(type="category"),
                  event=dict(type="number", role="time", unit="s"), known=dict(type="number", unit="s"),
                  force=dict(type="number", unit="N"), speed=dict(type="number", unit="m/s"),
                  marker=dict(type="number", unit="s"))
    lab = Lab(tmp_path/"workspace")
    sheet = lab.call("add_sheet", dict(path=str(path), name="Signals", origin="SYNTHETIC", columns=fields))
    config = dict(method="drift_alignment", participant="A", trial_column="trial", trial_value="T",
                  known_seconds="known", reference_signal="force", second_signal="speed",
                  reference_source="Plate", second_source="Encoder", frame_and_sign="Up positive",
                  synchronization_record="Synchronized pulses", cutoff_seconds=8, maximum_gap_seconds=2.01,
                  continuous_channels=True, marker_reference="marker", marker_error_seconds=.001,
                  maximum_drift_ppm=3000, maximum_clock_uncertainty_seconds=.002)

    def run(**changes):
        return lab.call("analyse", dict(sheet=sheet["digest"], run=config | changes))

    result = run()
    from dynamis_science.lab.studio.diagnostics import diagnostics
    assert result["left_out"] == 1
    summary = diagnostics(result)
    assert summary["span_ms"] == pytest.approx(max((r[4]-r[2])*1000 for r in result["tables"][2]["rows"]))
    assert diagnostics(dict(result, alignment_version="old")) is None
    rows = result["tables"][1]["rows"]
    assert [row[2] for row in rows] == pytest.approx([5.002, 9.006], abs=1e-10)
    assert [row[3] for row in rows] == [7, 7]
    assert lab.call("replay", dict(digest=result["digest"]))["matches"]
    import json
    import subprocess
    import sys
    from dynamis_science.lab.studio import research

    req = dict(sheet=sheet["digest"], run=config)
    body = dict(capability="analyse", request=req)
    preview = research.ask(lab, body)
    saved = research.ask(lab, dict(body, keep=True, preview=preview["preview"]))
    reviewed = lab.execute_workflow_review(lab.review_workflow(dict(question="Align trial T", steps=[req])))
    folder = tmp_path/"workspace"
    cli = subprocess.check_output([sys.executable, "-B", "-X", "utf8", "-m", "dynamis_science.lab",
                                   str(folder), "analyse", json.dumps(req)], timeout=60)
    assert saved["tables"] == preview["tables"] == result["tables"]
    alike(json.loads(cli)["tables"], result["tables"])
    assert reviewed["tables"] == [dict(t, title="1. " + t["title"]) for t in saved["tables"]]
    assert Lab(folder).call("replay", dict(digest=saved["digest"]))["matches"]
    for changes, reason in [
        (dict(cutoff_seconds=6), "markers"), (dict(cutoff_seconds=50), "Inconsistent"),
        (dict(maximum_drift_ppm=100), "Inconsistent"), (dict(maximum_gap_seconds=2), "gap"),
        (dict(maximum_clock_uncertainty_seconds=.0001), "uncertainty"),
        (dict(continuous_channels=False), "continuous")]:
        with pytest.raises(Refusal, match=reason):
            run(**changes)
    with pytest.raises(Refusal, match="duplicate"):
        clock_region([(0, 1), (0, 2), (3, 3)], .01, 50)
