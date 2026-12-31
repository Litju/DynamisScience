"""Hand-calculated synthetic checks for prepared performance measurements."""
import polars as pl
import pytest

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal


def specs(unit, time="day"):
    def field(kind, role, unit=None):
        return dict(type=kind, role=role, unit=unit)

    return dict(person=field("category", "subject"), t=field("number", "time", time),
                protocol=field("category", "protocol"), value=field("number", "outcome", unit),
                trial=field("integer", "trial"), mass=field("number", "covariate", "kg"),
                work=field("number", "exposure", "J"))


def sample():
    return pl.DataFrame(dict(person=["A", "A", "A", "B", "B", "C", "C"], t=[0, 0, 2, 1, 3, 1, 3],
                             protocol=["device-v1"] * 7, value=[8, 12, 11, 10, 12, 10, 13],
                             trial=[1, 2, 1, 1, 1, 1, 1], mass=[70, 70, 71, 70, 69, 75, 75],
                             work=[1, 1, 2, 2, 3, 3, 4]))


def calculate(frame, columns, **options):
    request = analyse.Analyse(sheet="x", run=dict(outcome="value", **options))
    return analyse.run(frame, columns, request.run)


@pytest.mark.parametrize("domain, unit", [("strength", "N"), ("endurance", "W"), ("mobility", "deg"),
                                          ("functional", "reps"), ("cardiorespiratory", "mL/kg/min"),
                                          ("body composition", "%")])
def test_people_are_weighted_once_and_mass_is_linked_at_each_visit(domain, unit):
    args = dict(method="visits", domain=domain, body_mass="mass", observed_exposure="work")
    out = calculate(sample().reverse(), specs(unit), **args)
    row = out["tables"][0]["rows"][0]
    assert row[:3] == [3, 2., 1.]
    assert row[3:] == pytest.approx([2 - 4.30265273 / 3**.5, 2 + 4.30265273 / 3**.5])
    assert out["tables"][1]["rows"][0][-4:] == [70, 71, 1, 2]
    assert out["providers"][0]["reference"]["method"] == "descriptive.sample"
    unequal = sample().with_columns(t=pl.when(pl.col("value") == 13).then(5).otherwise("t"))
    assert calculate(unequal, specs(unit), **args)["tables"][0]["rows"][0][-2:] == [None, None]


def test_visits_refuse_unlinked_or_noncomparable_rows():
    args = dict(method="visits", domain="strength", body_mass="mass")
    for frame, unit in [(sample().head(2), "N"), (sample(), "deg"),
                        (sample().with_columns(trial=pl.lit(1)), "N"),
                        (sample().with_columns(mass=pl.col("value")), "N"),
                        (sample().with_columns(protocol=pl.col("person")), "N"),
                        (sample().with_columns(protocol=pl.lit(None)), "N")]:
        with pytest.raises(Refusal):
            calculate(frame, specs(unit), **args)


@pytest.mark.parametrize("unit", ["N", "m/s"])
def test_irregular_linear_ramp_uses_elapsed_time(unit):
    # y = 2t from 0 to 3, plus an unrelated shorter window.
    data = pl.DataFrame(dict(person=["A"] * 5, trial=[1, 1, 1, 2, 2], t=[0, 1000, 3000, 0, 1000],
                             protocol=["v1"] * 5, value=[0, 2, 6, 1, 1]))
    args = dict(method="trace", maximum_gap_seconds=2)
    out = calculate(data, specs(unit, "ms"), **args)
    assert out["tables"][0]["rows"][0][2:] == pytest.approx([3, 0, 3, 8/3, 3, 12**.5, 9])
    assert not out["aligned_endpoints"]
    assert out["providers"][0]["reference"]["method"] == "simulation.window"
    for bad in [data.reverse(), data.with_columns(t=pl.lit(1)), data.head(4)]:
        with pytest.raises(Refusal):
            calculate(bad, specs(unit, "ms"), **args)
    with pytest.raises(Refusal, match="gap"):
        calculate(data, specs(unit, "ms"), method="trace", maximum_gap_seconds=1)


@pytest.mark.parametrize("start", [0, 3])
def test_trace_repeated_trial_in_two_sessions(start):
    data = pl.DataFrame(dict(person=["007"]*4, session_id=["01","01","02","02"], trial=[1]*4,
                             t=[0,1,start,start+1], protocol=["v1"]*4, value=[2,4,10,14]))
    columns = specs("N", "s") | dict(session_id=dict(type="category", role="note", unit=None))
    out = calculate(data, columns, method="trace", maximum_gap_seconds=1.1)
    rows = out["tables"][0]["rows"]
    assert [r[:3] for r in rows] == [["007","01","1"], ["007","02","1"]]
    assert [r[-1] for r in rows] == pytest.approx([3, 12])
    assert [p["session"] for p in out["providers"]] == ["01","02"]


@pytest.mark.parametrize("method, question", [
    ("visits", "Compare visits for strength value"),
    ("trace", "Processed trace of value maximum gap 2 seconds"),
])
def test_domain_requests_share_review_and_manual_authority(tmp_path, method, question):
    from dynamis_science.lab.lab import Lab
    from dynamis_science.lab.studio import research

    lab = Lab(tmp_path / "ws")
    path = tmp_path / "fixture.csv"
    frame = sample()
    if method == "trace":
        frame = frame.filter(pl.col("trial") == 1)
    frame.write_csv(path)
    sheet = lab.call("add_sheet", dict(path=str(path), name="Study", origin="SYNTHETIC",
                                       columns=specs("N", "s" if method == "trace" else "day")))["digest"]
    plan = lab.look("plan_question", dict(question=question, sheet=sheet))
    assert not plan["missing"] and plan["review"]["inputs"]["run"]["method"] == method
    result = lab.execute_review(plan["review"])
    import hashlib
    import json
    event = lab.store.events()[0]
    receipt = event["detail"]
    assert event["actor"] == "local-agent"
    assert hashlib.sha256(receipt["review_json"].encode()).hexdigest() == receipt["review_sha256"]
    assert json.loads(receipt["review_json"])["proposal"] == plan["review"]
    manual = dict(capability="analyse", request=plan["review"]["inputs"])
    assert lab.call(**manual, actor="local-agent", approval="not-a-review") == result
    assert lab.store.events()[0]["actor"] == "researcher"
    with pytest.raises(Refusal, match="Inspect a preview"):
        research.ask(lab, dict(manual, keep=True))
    preview = research.ask(lab, manual)
    saved = research.ask(lab, dict(manual, keep=True, preview=preview["preview"]))
    context = saved["source_context"]
    assert context == preview["source_context"]
    assert context["revision"] == sheet and context["current"]
    assert context["rows"] == frame.height and context["origin"] == "SYNTHETIC"
    assert context["columns"] == specs("N", "s" if method == "trace" else "day")
    assert saved == (result | dict(drawing=None, source_context=context))
    assert lab.call("replay", dict(digest=result["digest"]))["matches"]
    assert lab.look("plan_question", dict(question="Processed trace of value", sheet=sheet))["missing"]
