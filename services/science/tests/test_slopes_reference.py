"""The exact noisy Windows fixture against an independent high precision solve."""
import numpy as np
import polars as pl

from dynamis_science.lab import analyse
from scripts.slopes_reference import assess
from test_panel_trace_routes import fixture


def test_registered_decimal_reference(record_testsuite_property):
    fields, rows, options = fixture("random_slopes")
    rng = np.random.default_rng(107790000)
    rows = [(p, d, y+rng.normal(0, 1.5), k, sd) for p, d, y, k, sd in rows]
    fields = {k: dict(role=None, unit=None) | v for k, v in fields.items()}
    data = pl.DataFrame(rows, schema=list(fields), orient="row")
    run = analyse.Analyse(sheet="x", run=dict(method="random_slopes", **options)).run
    tables = analyse.run(data, fields, run)["tables"]
    checks = assess(tables, rows)
    assert len(checks) == 76
    assert all(item["within"] for item in checks), [c for c in checks if not c["within"]]
    record_testsuite_property("maximum_decimal_error", max(float(item["absolute"]) for item in checks))
    tables[0]["rows"][0][3] += .0001
    assert not all(item["within"] for item in assess(tables, rows))
