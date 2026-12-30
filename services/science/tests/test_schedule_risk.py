"""Exhaustive scheduling and direct binomial inversion on fixed synthetic worlds."""
from itertools import combinations
from math import comb,fsum

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import analyse, planning
from dynamis_science.lab.response import Refusal
from scripts.qualify_planning import PLAN,options

FIELDS = dict(who=dict(type="category",role="subject"),day=dict(type="integer",role="time",unit="day"),
              session=dict(type="category"),world=dict(type="category"),gain=dict(type="number",unit="N"),
              load=dict(type="number",unit="kg"),confirm=dict(type="integer"))
RUN = PLAN | dict(confirmation_flag="confirm",scenario_gain_floor=0.,maximum_shortfall_probability=.1,
                  independent_worlds_reviewed=True,most_per_person=2,bad_share=.175,caution=.4)


def sample(seed=483700):
    return options(np.random.default_rng(seed),people=1,worlds=60).with_columns(
        confirm=(pl.col("world")>="w020").cast(pl.Int64))


def fit(frame, **extra):
    spec = analyse.Analyse(sheet="s",run=RUN|extra)
    return analyse.run(frame,{k:dict(unit=None,role=None)|v for k,v in FIELDS.items()},spec.run)


def evaluate(seed):
    f = sample(seed)
    choices = {}
    for row in f.filter(pl.col("confirm")==0).iter_rows(named=True):
        choices.setdefault((row["day"],row["session"]),[]).append(row["gain"])
    best = 0.
    for size in (1,2):
        for keys in combinations(choices,size):
            if len({d for d,_ in keys})<size:
                continue
            gains = sorted(map(sum,zip(*(choices[key] for key in keys))))
            if gains[0]>=0:
                best = max(best,.6*fsum(gains)/20+.4*(fsum(gains[:3])+.5*gains[3])/3.5)
    result = fit(f)
    row = result["tables"][1]["rows"][0]
    assert abs(best-(.6*row[3]+.4*row[4]))<1e-6
    stress = fit(f.with_columns(gain=pl.col("gain")-20*pl.col("confirm")))
    assert [r[:4] for r in result["tables"][0]["rows"]]==[r[:4] for r in stress["tables"][0]["rows"]]
    if row[1]:
        assert not stress["risk_check_passed"]
    return seed,row[1],best,result["risk_check_passed"],stress["risk_check_passed"],result["tables"][4]["rows"][0][3]


def test_risk_limit_independent_binomial_oracle():
    for k in range(41):
        p = planning.risk_upper(k,40)
        if k==40:
            assert p==1.
        else:
            assert sum(comb(40,i)*p**i*(1-p)**(40-i) for i in range(k+1))==pytest.approx(.05,abs=1e-10)


def test_fixed_split():
    evaluate(483700)
    f = sample()
    with pytest.raises(Refusal,match="whole scenario"):
        fit(f.with_columns(confirm=pl.when(pl.col("day")==1).then(1).otherwise(pl.col("confirm"))))
    with pytest.raises(Refusal,match="selection gain floor"):
        fit(f,scenario_gain_floor=10000.)
    with pytest.raises(Refusal,match="reviewed"):
        fit(f,independent_worlds_reviewed=False)


if __name__ == "__main__":
    for seed in range(483700,483716):
        print(*evaluate(seed),flush=True)
