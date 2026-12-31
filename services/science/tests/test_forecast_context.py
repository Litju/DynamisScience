from copy import deepcopy
from types import SimpleNamespace

from dynamis_science.lab.studio.panels import panels
from dynamis_science.lab.studio.research import forecast_context


def test_support_is_specific_to_the_outcome_and_scoring_revision():
    columns = {"force":{"unit":"N"},"speed":{"unit":"m/s"}}
    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *args:dict(columns=columns)))
    body = dict(method="learned_twin",sheet="s",model_version="learned-state-space/2",
                request=dict(run=dict(method="learned_twin",outcomes=list(columns),forecast_day=30)),
                supported=True,reading="Archived text",cautions=[],
                tables=[dict(rows=[["force",8,7,9,False],["speed",4,3,5,True]]),
                        dict(rows=[["force",1,-1,2],["speed",1,-1,2]]),
                        dict(rows=[["speed","Learned twin",20,.1,.3,92.,1.],["speed","No load",20,.2,.4,84.,1.]]),
                        {},{},dict(rows=[["speed",4,1,2,0,3]])])
    original = deepcopy(body)
    message = forecast_context(body)["cautions"][0]
    assert "Only speed passed" in message and "No forecast support for force" in message
    figures = panels(lab, body)
    scores = next(f for f in figures if "CRPS" in f["title"])
    assert [p["estimate"] for p in scores["points"]]==[.1,.2]
    assert scores["level"] is None and body==original
    old = body|dict(model_version="learned-state-space/1")
    assert "Archived forecast" in forecast_context(old)["reading"]
    assert not any("passed" in f["title"] or "held-out" in f["title"] for f in panels(lab,old))
    assert forecast_context(body|dict(withdrawn=True))["cautions"]==[]
