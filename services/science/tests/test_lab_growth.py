"""Conditional recovery on a balanced panel and worker refusal on non-overlap."""
import numpy as np
import pytest

from dynamis_science.lab import engines, methods
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


def test_growth_recovers_shared_curve(tmp_path):
    try:
        engines.find("r")
    except Refusal:
        pytest.skip("R is unavailable")
    rng = np.random.default_rng(70217)
    time = np.tile(np.arange(16.),16)
    ids = np.repeat(np.arange(16.),16)
    truth = 6 + time - .04*time**2
    outcome = truth + (ids-7.5)/5 + rng.normal(0,.25,len(time))
    path = tmp_path/"study.csv"
    np.savetxt(path,np.column_stack((ids,time,outcome)),delimiter=",",header="person,day,height",comments="")
    lab = Lab(tmp_path/"lab")
    cols = dict(person=dict(type="category",role="subject"),day=dict(type="number",unit="day",role="time"),
                height=dict(type="number",unit="cm"))
    sheet = lab.call("add_sheet",dict(path=str(path),name="Growth",origin="SYNTHETIC",columns=cols))
    req = dict(sheet=sheet["digest"],run=dict(method="growth",outcome="height",common_time_origin=True))
    result = lab.call("analyse",req)
    curve=np.array(result["tables"][1]["rows"],dtype=float)
    assert np.max(abs(curve[:,1]-(6+curve[:,0]-.04*curve[:,0]**2))) < .25
    assert np.all(curve[:,2] < curve[:,1]) and np.all(curve[:,1] < curve[:,3])
    assert result["worker"]["mgcv"]
    assert lab.call("replay",dict(digest=result["digest"]))["matches"]
    workflow = dict(question="What is the shared growth curve?",steps=[req])
    reviewed = lab.review_workflow(workflow)
    saved = lab.execute_workflow_review(reviewed)
    assert saved["tables"][1]["rows"] == result["tables"][1]["rows"]
    assert saved["nodes"][0]["worker"]["mgcv"] == result["worker"]["mgcv"]
    with pytest.raises(Refusal,match="shared time"):
        methods.call("growth",{},dict(group=ids,time=time+ids*20,outcome=outcome))
