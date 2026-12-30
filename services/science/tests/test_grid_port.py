"""Preserve fixed-grid uncertainty when the Canvas passes actual fitted curves downstream."""
from math import fsum

import numpy as np
import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal
from scripts.qualify_multimodal import COLUMNS, traces


@pytest.mark.parametrize("by", [None, "g"])
def test_registered_time_mean(tmp_path, by):
    frame = traces(np.random.default_rng(488), [("A", 1.)]*10 + [("B", 2.)]*11)
    path = tmp_path/"curves.csv"
    frame.write_csv(path)
    lab = Lab(tmp_path/"work")
    digest = lab.call("add_sheet", dict(name="Grid", path=str(path), origin="SYNTHETIC",
                      columns={k:COLUMNS[k] for k in frame.columns}))["digest"]
    run = dict(method="registered_curves", outcome="y", by=by, landmarks=["p1","p2"],
               maximum_gap=.02, gaussian_grid=True, landmark_error_bound=.01)
    summary = dict(method="result_summary", port="aligned_time_mean", source=1)
    links = [dict(role="methodologist", requires=[], note="Gaussian margins"),
             dict(role="computational", requires=[1], note="Fixed grid mean")]
    request = dict(question="Average over aligned time", steps=[dict(sheet=digest, run=run),
                   dict(sheet=digest, run=summary)], links=links)
    review = lab.review_workflow(request)
    child_review = review["methods_review"][1]
    assert child_review["handoff"]["input"]["port"] == "aligned_time_mean"
    assert child_review["result_tables"][0]["rows"] == 1
    events = lab.store.events()
    child_review["result_tables"][0]["sample"][0][2] += 1
    with pytest.raises(Refusal, match="review changed"):
        lab.execute_workflow_review(review)
    assert events == lab.store.events()
    fresh = lab.review_workflow(request)
    out = lab.execute_workflow_review(fresh)
    assert fresh["methods_review"][1]["result_tables"][0]["sample"] == out["tables"][-1]["rows"]
    source, child = out["evidence_graph"]["analyses"]
    assert child["input"]["receipt"] == source["receipt"]
    rows = out["tables"][0]["rows"]
    first, last, *values = out["tables"][-1]["rows"][0]
    assert first == 0 and last == 1
    # Direct hat-function areas, with half weights at the endpoints.
    times = [first, *(r[0] for r in rows), last]
    for col, got in enumerate(values, 1):
        expected = fsum(row[col]*(times[j+2]-times[j])/2 for j,row in enumerate(rows))
        assert got == pytest.approx(expected, abs=1e-12)
    assert values[1] < values[0] < values[2]
    assert lab.call("replay", dict(digest=out["digest"]))["matches"]
    run["gaussian_grid"] = False
    with pytest.raises(Refusal, match="Gaussian grid"):
        lab.review_workflow(request)
