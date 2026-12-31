"""Compare the numerical kernel and the analytical information schedule to independent workers."""
import json
import math
import subprocess

import polars as pl

from dynamis_science.lab import analyse, slopes
from .check import reference


def main():
    r, rid = reference("r", "innovations.R", ["--vanilla"])
    j, jid = reference("julia", "histories.jl", ["--startup-file=no", "--history-file=no"])
    training = [(str(i), t, 100+i+t*math.sin(i), .5) for i in range(8) for t in (0, 2, 5, 9)]
    testing = [("0", 12, 98, .5), ("8", 12, 108, .5)]
    estimates, scores, _ = slopes.fit(training, testing, [100, 0], [5, .5], [3, .3], -.3, 1.5, 3)
    measured = estimates[0][2:5]+scores[0][4:8]+scores[1][4:8]
    frame = pl.DataFrame(dict(state=["low","low","high","high"], action=["a","b","a","b"],
                              prior=[.4,.4,.6,.6], positive=[.2,.2,.8,.8], value=[10.,0.,0.,10.]))
    columns = {k: dict(type="category" if k in ("state","action") else "number",
                       role=None, unit="points" if k=="value" else None) for k in frame.columns}
    req = analyse.Analyse(sheet="fixture", run=dict(method="measurement_value", state="state", alternative="action",
        prior_probability="prior", positive_probability="positive", utility="value", cost_per_reading=.5,
        maximum_readings=6, draws=65536, seed=108000001, decision_model_reference="Synthetic matching utility",
        measurement_reference="Synthetic binary law", independent_given_fixed_state=True, model_qualification_reviewed=True))
    result = analyse.run(frame, columns, req.run)
    gains = [row[1] for row in result["tables"][0]["rows"][1:]]
    checks = []
    for engine, values, actual, threshold in [("R", r, measured, 1e-8), ("Julia", j, gains, 1e-10)]:
        for i, (ref, value) in enumerate(zip(values, actual, strict=True)):
            checks.append(dict(engine=engine, index=i, expected=ref, measured=value, tolerance=threshold,
                               absolute_error=abs(value-ref), passed=abs(value-ref)<threshold))
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    print(json.dumps(dict(head=head, R=rid, Julia=jid, checks=checks), indent=2, allow_nan=False))
    if not all(c["passed"] for c in checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
