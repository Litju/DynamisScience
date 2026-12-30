from types import SimpleNamespace

from dynamis_science.lab.studio.panels import panels
from dynamis_science.lab.studio.projections import projections


def lab(kind="number"):
    columns = {"t": {"type": kind, "unit": "s"}, "y": {"unit": "N"}}
    return SimpleNamespace(store=SimpleNamespace(get=lambda *_: {"columns": columns}))


def result(method, head, rows, **options):
    run = dict(method=method, **options)
    return dict(method=method, sheet="s", request=dict(run=run), tables=[dict(head=head, rows=rows)])


def test_group_named_rows_keeps_row_mean_separate_from_person_interval():
    head = ["Measurement", "Rows", "Rows", "Missing", "Persons", "Mean", "SD", "Median", "Quarter 1",
            "Quarter 3", "Lowest", "Highest", "Mean of persons, low 95%", "high 95%"]
    r = result("describe", head, [["y (N)", "A", 20, 1, 3, 2, 3, 2, 0, 5, 0, 10, 4, 7]],
               columns=["y"], by="Rows")
    item = projections(lab(), r)["description"]["items"][0]
    assert item["groups"] == [dict(group="A", rows=20, missing=1, persons=3, row_mean=2, sd=3,
                                   minimum=0, maximum=10, person_mean_95=[4, 7])]
    head[5] = "Other"
    assert not projections(lab(), r)


def test_clock_comes_from_sheet_and_unavailable_limits_are_never_plotted():
    rows = [["1", 15, 14, 11, 16], ["10", 14, 12, 10, 14]]
    r = result("trend", ["Time", "y (N)", "Level", "Low 95%", "High 95%"], rows, outcome="y")
    r["figure"] = dict(kind="level", x="t", y="y")
    assert projections(lab(), r)["levels"]["time"] == [1, 10]
    assert not projections(lab("date"), r)
    rows[0][0], rows[1][0] = "2026-01-31", "2026-02-03"
    assert projections(lab("date"), r)["levels"]["time"] == [0, 3]
    rows[0][3] = None
    assert not projections(lab("date"), r)


def test_assumption_bound_contrast_excludes_se_and_sensitivity_bounds():
    r = result("standardize", ["Difference", "SE", "Welch df", "Low 95%", "High 95%"],
               [[2, .2, 25, 1.5, 2.5]], outcome="y")
    r["tables"].append(dict(head=["Bound", "Lower", "Upper"], rows=[[1, .5, 3.5]]))
    from dynamis_science.lab.studio.diagnostics import diagnostics
    assert diagnostics(r)["sensitivity"] == dict(lower=.5, upper=3.5, assumptions={"Bound": 1})
    assert diagnostics(dict(r, estimates_withheld=True)) is None
    assert diagnostics(dict(r, tables=r["tables"][:1])) is None
    p, = panels(lab(), r)
    assert p["points"] == [dict(x=0, label="y", estimate=2, lower=1.5, upper=2.5, observation=None)]
    assert p["unit"] == "N" and not panels(lab(), dict(r, estimates_withheld=True))


def test_joint_response_requires_provider_version_and_actual_limits():
    r = result("respond", ["Outcome", "Exposure", "Persons who", "Persons", "Estimate", "Low 95%", "High 95%"],
               [["y (N)", "work", "A", 20, 2, None, None]], outcomes=["y"], exposures=["work"])
    assert not panels(lab(), r)
    p, = panels(lab(), dict(r, version="joint@1.1.0"))
    assert p["level"] is None and p["points"][0]["estimate"] == 2
