import math

import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


def test_consumed_results_and_revision_safety(tmp_path):
    lab = Lab(tmp_path/"workspace")
    path = tmp_path/"trace.csv"
    path.write_text("who,trial,t,known,a,b\n"+"".join(
        f"P,T,{j/1000},{j/1000+.001},{math.sin(j/100)},{1+math.sin(j/100)}\n" for j in range(801)))
    cols = dict(who=dict(type="category", role="subject"), trial=dict(type="category"),
                t=dict(type="number", unit="s", role="time"), known=dict(type="number", unit="s"),
                a=dict(type="number", unit="N"), b=dict(type="number", unit="N"))
    source = lab.call("add_sheet", dict(name="Input", path=str(path), columns=cols, origin="SYNTHETIC"))
    digest = source["digest"]
    run = dict(method="decimate", participant="P", trial_column="trial", trial_value="T", known_seconds="known",
               signal="a", grid_start_seconds=0, sample_rate_hz=1000, expected_samples=801, factor=4,
               cutoff_seconds=1., acquisition_record="Synthetic regular sampling")
    summary = dict(method="result_summary", source=1, port="filtered_signal")
    links = [dict(role="steward", requires=[], note="Signal check"),
             dict(role="computational", requires=[1], note="Use filtered values")]
    request = dict(question="Summarize supported points", steps=[dict(sheet=digest,run=run),
                   dict(sheet=digest,run=summary)], links=links)
    review = lab.review_workflow(request)
    saved = lab.execute_workflow_review(review)
    assert saved["evidence_graph"]["version"] == 2
    first, second = saved["evidence_graph"]["analyses"]
    assert second["input"] == dict(port="filtered_signal", source=1, receipt=first["receipt"])
    assert saved["nodes"][1]["providers"][0]["reference"]["method"] == "descriptive.sample"
    assert Lab(tmp_path/"workspace").call("replay", dict(digest=saved["digest"]))["matches"]

    def mean(result):
        t = result["tables"][-1]
        return t["rows"][0][t["head"].index("Mean")]

    assert mean(saved) == pytest.approx(sum(r[2] for r in saved["tables"][0]["rows"])/len(saved["tables"][0]["rows"]))
    run["signal"] = "b"
    updated = lab.look("workflow", request)
    assert mean(updated) == pytest.approx(mean(saved)+1)
    assert updated["evidence_graph"]["analyses"][1]["receipt"] != second["receipt"]
    summary["port"] = "score_gain"
    with pytest.raises(Refusal, match="incompatible"):
        lab.review_workflow(request)
    summary["port"] = "filtered_signal"
    links[1]["requires"] = []
    with pytest.raises(Refusal, match="dependency"):
        lab.review_workflow(request)
    links[1]["requires"] = [2]
    with pytest.raises(Refusal, match="earlier"):
        lab.review_workflow(request)
