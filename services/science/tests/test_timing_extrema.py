"""Independent forward-clock oracle for bounded timing shifts."""
from bisect import bisect_right

import numpy as np
import pytest

from dynamis_science.lab.multimodal import timing_extrema
from dynamis_science.lab.response import Refusal
from scripts.qualify_multimodal import ask, traces

RUN = dict(method="registered_curves", outcome="y", landmarks=["p1","p2"],
           maximum_gap=.02, draws=1000, landmark_error_bound=.01)


def test_peak_inside_timing_box():
    t = np.array([0.,.4,.49,.6,1.])
    k = np.array([0.,.5,1.])
    bounds = timing_extrema(t,np.array([1.,2.,11.,3.,4.]),k,k,k,.1)
    np.testing.assert_allclose(bounds, [[1,2,4],[1,11,4]])
    with pytest.raises(Refusal, match="touch"):
        timing_extrema(t,t,t,t,t,.05)


def interpolate(x, y, u):
    i = min(len(x)-2,max(0,bisect_right(x,u)-1))
    return y[i]+(u-x[i])*(y[i+1]-y[i])/(x[i+1]-x[i])


def forward(person, target, grid, rng):
    t, y = person["t"].to_list(), person["y"].to_list()
    events = [0]+[person[c][0]+rng.uniform(-.01,.01) for c in ("p1","p2")]+[1]
    times = sorted(set(t+events))
    aligned = [interpolate(events,target,x) for x in times]
    values = [interpolate(t,y,x) for x in times]
    return [interpolate(aligned,values,x) for x in grid]


def study(seed):
    rng = np.random.default_rng(seed)
    frame = traces(rng,[("A",1.)]*12+[("B",1.5)]*12)
    out = ask(frame,by="g",**RUN)
    grid, mean, low, high = np.array(out["tables"][-1]["rows"]).T
    assert out["model_version"] == "landmark-supt/2"
    target = [0.,frame["p1"].mean(),frame["p2"].mean(),1.]
    realized = np.array([forward(p,target,grid,rng) for p in frame.partition_by("who",maintain_order=True)])
    diff = realized[12:].mean(0)-realized[:12].mean(0)
    for value in (diff,mean):
        assert np.all(low-1e-10 <= value) and np.all(value <= high+1e-10)
    return seed,len(grid),max(high-low)


def test_forward_time_and_one_group():
    study(378100)
    frame = traces(np.random.default_rng(42),[("A",1.)]*12)
    out = ask(frame,**RUN)
    base = ask(frame,**(RUN | dict(landmark_error_bound=None)))
    assert out["tables"][:-1] == base["tables"]
    assert base["model_version"] == "landmark-supt/1"
    for _,mean,low,high in out["tables"][-1]["rows"]:
        assert low <= mean <= high
    with pytest.raises(Refusal,match="touch"):
        ask(frame, **(RUN | dict(landmark_error_bound=.3)))


if __name__ == "__main__":
    for seed in range(378100,378132):
        print(*study(seed),flush=True)
