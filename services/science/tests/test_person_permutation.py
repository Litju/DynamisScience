"""Whole-person randomization on a registered curve. No per-time significance claims."""
import itertools
import json

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab.multimodal import _peak_contrasts, person_permutation
from dynamis_science.lab.response import Refusal
from scripts.qualify_multimodal import ask, traces


def test_integer_oracle_every_allocation():
    ys = np.random.default_rng(318).integers(-5,6,(8,19))
    groups = list(itertools.combinations(range(8),4))
    masks = np.array([[i in g for i in range(8)] for g in groups])
    actual = _peak_contrasts(ys,masks,4)
    for row,group in zip(actual,groups,strict=True):
        expected = [abs(sum(int(x) if i in group else -int(x) for i,x in enumerate(col)))/4 for col in ys.T]
        assert list(row)==expected
    scores = [person_permutation(ys*scale,masks[0],1999,18)[0] for scale in (1.,2**-53,2.**49)]
    assert scores[0][1:]==scores[1][1:]==scores[2][1:]
    with pytest.raises(Refusal, match="Duplicate aligned profiles"):
        person_permutation(np.ones((8,3)),masks[0],1000,18)
    tied = person_permutation(np.eye(8),masks[0],1000,18)[0]
    assert tied[1:4] == [1000,1000,1.]


def test_registered_paths_and_refusals():
    frame = traces(np.random.default_rng(42),[("A",1.)]*10+[("B",1.)]*10)
    spec = dict(method="registered_curves",outcome="y",landmarks=["p1","p2"],maximum_gap=.02,
                gaussian_grid=True,draws=1000,exchangeable_people_reviewed=True)
    with pytest.raises(Refusal, match="two groups"):
        ask(frame,**spec)
    fit = ask(frame,by="g",**spec)
    assert fit==ask(frame.reverse(),by="g",**spec)
    assert fit["global_test"]=="person-label-maximum/1"
    seen,hits,count,p,lo,hi = fit["tables"][-2]["rows"][0]
    assert seen==pytest.approx(max(abs(row[1]) for row in fit["tables"][0]["rows"]))
    assert (hits+1)/(count+1)==p and lo<=hits/count<=hi
    assert len(fit["tables"][-1]["rows"])==101
    broken = frame.with_row_index("idx").with_columns(y=pl.when(pl.col("idx")>0).then(pl.col("y"))).drop("idx")
    with pytest.raises(Refusal, match="complete"):
        ask(broken,by="g",**spec)


def test_cancel_and_work_bound():
    membership = np.arange(64)<32
    values = np.arange(64*101).reshape(64,101)
    with pytest.raises(Refusal, match="million"):
        person_permutation(values,membership,20000,0)
    def stop(_):
        raise InterruptedError
    with pytest.raises(InterruptedError):
        person_permutation(values,membership,1000,0,stop)


def stress(seed):
    z = np.random.default_rng(seed).normal(size=(20,101))
    label = np.arange(20)>=10
    shift = z.copy()
    shift[10:,40:61] += 2.
    for name,y in (("Gaussian",z),("Skew",np.exp(1.5*z)),("Shift",shift),
                   ("Duplicates",np.repeat(z[[0,10]],10,axis=0))):
        try:
            summary,_ = person_permutation(y,label,1999,2000000+seed)
            yield dict(seed=seed,world=name,summary=summary)
        except Refusal as exc:
            yield dict(seed=seed,world=name,refused=str(exc))


if __name__=="__main__":
    for seed in range(916200,916328):
        for row in stress(seed):
            print(json.dumps(row,allow_nan=False),flush=True)
