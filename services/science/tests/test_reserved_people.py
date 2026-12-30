import math
from statistics import NormalDist

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import analyse, inference
from dynamis_science.lab.response import Refusal

FIELDS = dict(who=dict(type="category", role="subject", unit=None),
              y=dict(type="number", role=None, unit="N"), reserved=dict(type="integer", role=None, unit=None))
OPTIONS = dict(outcome="y", prior_mean=100, prior_mean_sd=20, prior_between_sd=8, prior_within_sd=5,
               held_out_person_flag="reserved")


def sample():
    rng = np.random.default_rng(40719)
    ids = np.repeat(np.arange(16), 5)
    return pl.DataFrame(dict(who=ids.astype(str), y=rng.normal(100, 6, 16)[ids]+rng.normal(0, 4, 80),
                             reserved=(ids>=12).astype(int)))


def evaluate(frame):
    request = analyse.Analyse(sheet="s", run=dict(method="bayesian_persons", **OPTIONS))
    return analyse.run(frame, FIELDS, request.run)["tables"]


def test_score_density_and_mixture_limits():
    fit = dict(w=np.array([.7,.3]), m=np.array([2.,5.]), v=np.array([1.,2.]),
               tau=np.array([3.,4.]), sigma=np.array([2.,1.]))
    data = pl.DataFrame(dict(who=["A","B","B"], y=[1.,4.,6.]))
    tables = inference._new_people(fit, data, "who", "y", 2., "N")
    for _, n, y, centre, low, high, nll, pit in tables[0]["rows"]:
        a = NormalDist(2, math.sqrt(10+4/n))
        b = NormalDist(5, math.sqrt(18+1/n))
        assert centre == pytest.approx(2.9)
        assert nll == pytest.approx(-math.log(.7*a.pdf(y)+.3*b.pdf(y)))
        for x, q in [(low,.025),(high,.975),(y,pit)]:
            assert .7*a.cdf(x)+.3*b.cdf(x) == pytest.approx(q, abs=1e-6)


def test_reserved_people_never_fit():
    data = sample()
    first = evaluate(data)
    other = evaluate(data.with_columns((pl.col("y")+50*pl.col("reserved")).alias("y")))
    assert first[:4] == other[:4]
    assert len(first[1]["rows"]) == 12 and len(first[4]["rows"]) == 4
    for a,b in zip(first[4]["rows"], other[4]["rows"], strict=True):
        assert a[3:6] == b[3:6]
        assert b[2]-a[2] == pytest.approx(50)
    assert other[5]["rows"][0][1] > first[5]["rows"][0][1]
    data[0,"reserved"] = 1
    with pytest.raises(Refusal, match="entirely"):
        evaluate(data)
