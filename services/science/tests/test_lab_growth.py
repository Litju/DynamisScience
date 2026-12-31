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
    from dynamis_science.lab.studio.panels import panels
    sample = lab.look("analyse", dict(sheet=sheet["digest"], run=req["run"] | dict(conditional_posterior=True)))
    graphs = panels(lab, sample)
    assert len(graphs) == 7
    first = graphs[0]["points"][0]
    assert [first[k] for k in ("x", "estimate", "lower", "upper")] == sample["tables"][0]["rows"][0]
    assert graphs[1]["points"][0]["observation"] == sample["tables"][2]["rows"][0][2]
    assert graphs[-1]["points"][-1]["estimate"] == sample["tables"][5]["rows"][-1][-1]
    workflow = dict(question="What is the shared growth curve?",steps=[req])
    reviewed = lab.review_workflow(workflow)
    saved = lab.execute_workflow_review(reviewed)
    assert saved["tables"][1]["rows"] == result["tables"][1]["rows"]
    assert saved["nodes"][0]["worker"]["mgcv"] == result["worker"]["mgcv"]
    with pytest.raises(Refusal,match="shared time"):
        methods.call("growth",{},dict(group=ids,time=time+ids*20,outcome=outcome))


def test_draw_diagnostics_detect_a_shifted_chain():
    from dynamis_science.lab.inference import chain_quality
    draws = np.random.default_rng(70217).normal(size=(4, 1200))
    rhat, bulk, tail, mcse = chain_quality(draws)
    assert rhat < 1.01 and min(bulk, tail) > 400 and 0 < mcse < .03
    draws[0] += 3
    assert chain_quality(draws)[0] > 1.01
    with pytest.raises(Refusal):
        chain_quality(np.zeros_like(draws))


def test_conditional_growth_against_precision_and_masked_visits():
    from dynamis_science.lab.inference import growth_summary
    try:
        engines.find("r")
    except Refusal:
        pytest.skip("R is unavailable")
    rng = np.random.default_rng(70217)
    time = np.tile(np.arange(16.), 16)
    ids = np.repeat(np.arange(16.), 16)
    truth = 6 + time - .04*time**2
    y = truth + (ids-7.5)/5 + rng.normal(0, .25, len(time))

    def check(outcome):
        out, proof = methods.call("growth_posterior", {}, dict(group=ids, time=time, outcome=outcome), seed=70217)
        proof["mgcv"] = ".".join(str(int(x)) for x in out["mgcv"])
        return growth_summary(out, proof, np.arange(16), "cm")
    result = check(y)
    table = np.array(result["tables"][0]["rows"])
    assert np.max(abs(table[:,1]-(6+table[:,0]-.04*table[:,0]**2))) < .3
    assert np.all(table[:,2] < table[:,1]) and np.all(table[:,1] < table[:,3])
    other = check(y+1000*(time == 7))
    assert result["tables"][:2] == other["tables"][:2]
    assert result["tables"][2] != other["tables"][2]
