"""Frozen units and distinct estimands survive result-table handoffs."""
import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


@pytest.fixture
def plan(tmp_path):
    lab = Lab(tmp_path / "ws")
    path = tmp_path / "fixtures.csv"
    path.write_text("g,force,power,peak\nA,1,20,7\nA,3,25,8\nB,2,30,9\nB,6,35,10\n", encoding="utf8")
    sheet = lab.call("add_sheet", dict(path=str(path), name="Study", origin="SYNTHETIC", columns=dict(
        g=dict(type="category"), force=dict(type="number", unit="N"),
        power=dict(type="number", unit="W"), peak=dict(type="number", unit="N"))))["digest"]

    def check(measures, fields):
        steps = [dict(sheet=sheet, run=dict(method="describe", columns=measures, by="g")),
                 dict(sheet=sheet, input=dict(source=1, table=1, columns=fields),
                      run=dict(method="describe", columns=["Mean"]))]
        return lab.look("workflow", dict(question="Summarize groups", steps=steps,
                                        links=[dict(role="methodologist", requires=[], note=""),
                                               dict(role="computational", requires=[1], note="")]))

    return check


@pytest.mark.parametrize("other", ["power", "peak"])
def test_separate_estimands_even_if_units_match(plan, other):
    with pytest.raises(Refusal, match="single measurement"):
        plan(["force", other], dict(Mean=dict(type="number", unit="N")))


@pytest.mark.parametrize("wrong", ["W", "kN", None])
def test_relabeling_does_not_convert(plan, wrong):
    with pytest.raises(Refusal, match="source unit"):
        plan(["force"], dict(Mean=dict(type="number", unit=wrong)))


@pytest.mark.parametrize("extra,reason", [
    (dict(g=dict(type="category", role="subject")), "role"),
    (dict(g=dict(type="category", unit="N")), "unit"),
    (dict(Rows=dict(type="integer", role="time")), "role"),
    (dict(Rows=dict(type="integer", unit="N")), "count"),
])
def test_aggregate_rows_are_not_raw_observations(plan, extra, reason):
    with pytest.raises(Refusal, match=reason):
        plan(["force"], dict(Mean=dict(type="number", unit="N"), **extra))


def test_grouped_force_remains_force(plan):
    result = plan(["force"], dict(Mean=dict(type="number", unit="N", role="outcome"),
                                  g=dict(type="category", role="group")))
    table = result["tables"][-1]
    assert table["rows"][0][0] == "Mean (N)"
    assert table["rows"][0][table["head"].index("Mean")] == 3
