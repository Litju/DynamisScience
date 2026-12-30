"""A result table of one step feeds any later method, with declared types, and nothing is guessed."""
import csv

import numpy as np
import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


def test_a_result_table_feeds_a_later_method(tmp_path):
    rng = np.random.default_rng(5)
    path = tmp_path / "runs.csv"
    with path.open("w", encoding="utf8", newline="") as stream:
        csv.writer(stream).writerows([["who", "g", "y"], *((f"P{i}", g, rng.normal(i + (g == "B"), .5)) for i in range(12) for g in "ABC")])
    lab = Lab(tmp_path / "workspace")
    sheet = lab.call("add_sheet", dict(path=str(path), name="Runs", origin="SYNTHETIC", columns=dict(who=dict(type="category", role="subject"), g=dict(type="category"), y=dict(type="number", unit="N"))))["digest"]
    first = dict(sheet=sheet, run=dict(method="describe", columns=["y"], by="g"))
    table = lab.look("analyse", first)["tables"][0]
    mean, sd = table["head"].index("Mean"), table["head"].index("SD")
    second = dict(sheet=sheet, input=dict(source=1, table=1, columns=dict(Mean=dict(type="number", unit="N"), SD=dict(type="number", unit="N"))), run=dict(method="describe", columns=["Mean"]))
    third = dict(sheet=sheet, input=dict(source=2, table=1, columns={"Mean": dict(type="number", unit="N"), "Measurement": dict(type="category")} if "Measurement" in table["head"] else {"Mean": dict(type="number", unit="N")}), run=dict(method="describe", columns=["Mean"]))
    links = [dict(role="methodologist", requires=[j] if j else [], note="") for j in range(2)]
    request = dict(question="Spread of the group means", steps=[first, second], links=links)
    saved = lab.execute_workflow_review(lab.review_workflow(request))
    out = saved["tables"][-1]
    assert out["rows"][0][out["head"].index("Mean")] == pytest.approx(np.mean([q[mean] for q in table["rows"]]))
    a, b = saved["evidence_graph"]["analyses"]
    assert b["input"] == dict(source=1, port=table["title"], receipt=a["receipt"]) and saved["evidence_graph"]["version"] == 2
    assert any("not new observations" in c for c in saved["cautions"])
    assert Lab(tmp_path / "workspace").call("replay", dict(digest=saved["digest"]))["matches"]

    def refused(match, **change):
        with pytest.raises(Refusal, match=match):
            lab.look("workflow", request | dict(steps=[first, second | dict(input=second["input"] | change)]))
    refused("no column", columns=dict(Guess=dict(type="number")))
    refused("type category", columns=dict(Mean=dict(type="category")))
    refused("type integer", columns=dict(Mean=dict(type="integer")))
    refused("tables", table=9)
    with pytest.raises(Refusal, match="dependency"):
        lab.look("workflow", request | dict(links=[links[0], links[0]]))
    with pytest.raises(Refusal, match="two rows"):
        lab.look("workflow", request | dict(steps=[first, second, third], links=[*links, dict(role="critic", requires=[2], note="")]))
    assert sd != mean


@pytest.mark.parametrize("values", [[None,None], [1.,float("inf")], [float("nan"),0], [2**53,3]])
def test_port_rejects_empty_or_inexact_values(values):
    from types import SimpleNamespace as Record
    from dynamis_science.lab.lab import table_port

    port = Record(table=1, source=1, columns={"Value":Record(type="number")})
    table = dict(title="Summary",head=["Value"],rows=[[x] for x in values])
    with pytest.raises(Refusal,match="no observed|non-finite|precision"):
        table_port(Record(sheet="s",input=port), Record(sheet="s"), {"tables":[table]}, lambda _:None)
