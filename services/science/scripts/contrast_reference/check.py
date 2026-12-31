"""Run from services/science with python -m scripts.contrast_reference.check."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import polars as pl

from dynamis_science.lab import analyse, engines

ROOT = Path(__file__).resolve().parent
SLEEP = [.7, -1.6, -.2, -1.2, -.1, 3.4, 3.7, .8, 0., 2., 1.9, .8, 1.1, .1, -.1, 4.4, 5.5, 1.6, 4.6, 3.4]


def reference(engine, filename, flags):
    runtime = engines.find(engine)
    script = ROOT / filename
    with tempfile.TemporaryDirectory() as scratch:
        env = engines._environment(engine, scratch, runtime.path)
        output = subprocess.check_output([runtime.path, *flags, script], cwd=scratch,
                                         env=env, timeout=60, text=True)
    return list(map(float, output.split())), dict(version=runtime.version,
                                                 script_sha256=hashlib.sha256(script.read_bytes()).hexdigest())


def compare(frame):
    columns = dict(person=dict(type="category", role="subject", unit=None, label=None),
                   group=dict(type="category", role=None, unit=None, label=None),
                   value=dict(type="number", role=None, unit=None, label=None))
    request = analyse.Compare(outcome="value", by="group")
    result = analyse.run(frame, columns, request)
    if result["providers"] != analyse.run(frame.reverse(), columns, request)["providers"]:
        raise ValueError("Row reversal changed contrast evidence")
    evidence = result["providers"][0]["envelope"]
    if evidence["schema_version"] != "dynamis-stats/result-3" or evidence["qualification"]["inference"] != "not_validated":
        raise ValueError("Unexpected evidence profile")
    return evidence, result["tables"]


def main():
    r, r_id = reference("r", "reference.R", ["--vanilla"])
    julia, julia_id = reference("julia", "reference.jl", ["--startup-file=no", "--history-file=no"])
    paired, independent = [
        compare(pl.DataFrame(dict(person=[str(i % n) for i in range(20)], group=["a"]*10 + ["b"]*10, value=SLEEP)))
        for n in (10, 20)
    ]
    if paired[0]["qualification"]["intervals"]["g_rms_ci"] != "withheld" or paired[0]["value"]["g_rms_ci"] is not None:
        raise ValueError("Ten-pair RMS interval must remain withheld")
    plant = pl.read_csv(ROOT.parents[1] / "tests/lab_reference/plant.csv").rename({"weight": "value"})
    _, tables = compare(plant.with_row_index("person").with_columns(pl.col("person").cast(pl.String)))
    a, b = paired[1][0]["rows"][0], independent[1][0]["rows"][0]
    r_values = a[3:7] + b[3:7] + [tables[0]["rows"][0][k] for k in (1, 4)] + [row[10] for row in tables[1]["rows"]]
    j_values = [a[3], a[7], independent[0]["value"]["pairs"][0]["df"]]
    checks = []
    for provider, expected, measured, atol, rtol in [
        ("R", r, r_values, 1e-10, 1e-8), ("Julia", julia, j_values, 1e-12, 1e-12)
    ]:
        for i, (x, v) in enumerate(zip(expected, measured, strict=True)):
            checks.append(dict(provider=provider, index=i, expected=x, measured=v,
                               absolute_error=abs(v-x), passed=abs(v-x) <= atol + rtol*abs(x)))
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    print(json.dumps(dict(head=head, R=r_id, Julia=julia_id, checks=checks), indent=2, allow_nan=False))
    if not all(c["passed"] for c in checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
