"""End-to-end review and exact replay of prior-weighted predictive intervals."""
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.studio import research
from test_reserved_people import sample, FIELDS, OPTIONS


def test_shared_level_review_replay(tmp_path):
    lab = Lab(tmp_path/"workspace")
    path = tmp_path/"synthetic.csv"
    sample().write_csv(path)
    sheet = lab.call("add_sheet",dict(path=str(path),name="Pooling",columns=FIELDS,origin="SYNTHETIC"))
    step = dict(sheet=sheet["digest"],run=dict(method="bayesian_persons",**OPTIONS,shared_level_probability=.5))
    saved = lab.call("analyse",step)
    opened = research.result(lab,saved["digest"])
    plots = opened["panels"]["plots"]
    assert len(plots)==6
    review = lab.review_workflow(dict(question="Reproduce synthetic pooling comparison",steps=[step]))
    flow = lab.execute_workflow_review(review)
    assert [t["rows"] for t in flow["tables"]] == [t["rows"] for t in opened["tables"]]
    for record in (saved,flow):
        assert lab.call("replay",dict(digest=record["digest"]))["matches"]
