"""Matched refinements and an explicit common-bias counterexample."""
import numpy as np
import polars as pl
import pytest
from statistics import variance

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal
from test_split_reference import FIELDS, OPTIONS, sample

FIELDS3 = FIELDS | {"oldest": FIELDS["fine"]}
OPTIONS3 = OPTIONS | dict(oldest_refinement="oldest", refinement_factor=2, minimum_order=1.4, maximum_order=2.6)


def fixture(seed=395200, bias=0.):
    f = sample(seed)
    order = np.linspace(1.5, 2.5, 44)
    error = np.linspace(.0005, .001, 44)*(-1.)**np.arange(44)
    truth = f["fine"][:44].to_numpy()+bias
    def series(level):
        return (truth+error*2**(level*order)).tolist()+[None]*120
    return f.with_columns(fine=pl.Series(series(0)), prior=pl.Series(series(1)), oldest=pl.Series(series(2)))


def run(frame, **overrides):
    request = analyse.Analyse(sheet="s", run=dict(method="multifidelity", **(OPTIONS3|overrides))).run
    return analyse.run(frame, FIELDS3, request)


def audit(seed):
    frame = fixture(seed)
    fit = run(frame)
    assert fit["model_version"] == "split-fidelity/2"
    observed = {x:(p,e) for x,p,e in fit["tables"][-2]["rows"]}
    assert len(observed)==44
    for j, x in enumerate(frame["x"][:44]):
        p,e = observed[x]
        assert abs(p-(1.5+j/43)) < 1e-8 and abs(e-(.0005+.0005*j/43)) < 1e-8
    shifted = run(fixture(seed, 1.))
    assert shifted["reference_check_passed"] == fit["reference_check_passed"]
    if not fit["reference_check_passed"]:
        return seed, False, None, None, None
    _, mu, se, _, lo, hi = fit["tables"][5]["rows"][0]
    _, alt, _, _, lower, upper = shifted["tables"][5]["rows"][0]
    assert abs(alt-mu-1) < 1e-10
    ratio = fit["tables"][-1]["rows"][0][-1]
    assert abs(ratio-variance(frame["fine"].to_list()[20:44])/se**2*100/4564)<1e-10
    return seed, True, lo<=19.5<=hi, lower<=19.5<=upper, ratio


def test_refinement():
    assert audit(395200)[1]
    frame = fixture()
    for factor in (-4, 0, .5, 8):
        with pytest.raises(Refusal, match="order|shrinking"):
            run(frame.with_columns(oldest=pl.col("prior")+factor*(pl.col("prior")-pl.col("fine"))))
    with pytest.raises(Refusal, match="together"):
        run(frame, minimum_order=None)
    with pytest.raises(Refusal, match="distinct"):
        run(frame, oldest_refinement="prior")


if __name__ == "__main__":
    for seed in range(395200,395264):
        print(*audit(seed))
