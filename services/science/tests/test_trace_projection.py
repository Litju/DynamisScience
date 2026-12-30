"""Independent analytic trapezoidal projection and training isolation."""
import polars as pl
import pytest

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal


def test_projection():
    columns = dict(person=dict(type="category", role="subject"), t=dict(type="integer", unit="ms", role="time"),
                   split=dict(type="category"), force=dict(type="number", unit="N"))
    rows = [(str(i), t, "train" if i < 8 else "test", 100+i*t/1000)
            for i in [*range(8), 9, 10] for t in (0, 100, 300, 400)]

    def run(values, gap=.2):
        frame = pl.DataFrame(values, schema=list(columns), orient="row")
        req = analyse.Analyse(sheet="example", run=dict(method="trace_projection", outcome="force",
                                                       partition="split", maximum_gap_seconds=gap))
        return analyse.run(frame, {k: dict({"role": None, "unit": None}, **v) for k, v in columns.items()},
                           req.run)["tables"]

    from dynamis_science.lab.studio.diagnostics import diagnostics
    tables = run(rows)
    projection = diagnostics(dict(tables=tables, method="trace_projection", request=dict(run={"method": "trace_projection"})))
    for i, item in enumerate(projection["errors"], 2):
        assert item["value"] == pytest.approx(sum(row[i] for row in tables[2]["rows"])/2)
    norm2 = .15*.1**2 + .15*.3**2 + .05*.4**2
    for who, score, baseline, error in tables[2]["rows"]:
        expected = (int(who)-3.5)*norm2**.5
        assert [score, baseline, error] == pytest.approx([expected, expected**2, 0], abs=1e-9)
    perturbed = run(rows[:-1]+[("10", 400, "test", 300.)])
    assert perturbed[:2] == tables[:2]
    assert perturbed[2] != tables[2]
    for values, reason in [(rows[:-1], "grid"), (rows+[rows[-1]], "Duplicate"),
                           (rows+[("1", 0, "test", 0.)], "both"),
                           (rows[:-1]+[("10", 400, "other", 0.)], "different values")]:
        with pytest.raises(Refusal, match=reason):
            run(values)
    with pytest.raises(Refusal, match="gap"):
        run(rows, .1)
