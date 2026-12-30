from math import fsum
from statistics import variance

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal

OPTIONS = dict(cheap="cheap",accurate="fine",inputs=["x"],independent_runs=True,reference_partition="split",
               previous_refinement="prior",physical_quantity="Force",coordinate_frame="Vertical positive up",
               load_protocol="Static axial",coarse_method_revision="Synthetic affine v1",
               fine_method_revision="Synthetic reference v2",reference_uncertainty_bound=.01,
               discrepancy_limit=.3,coarse_cost_seconds=1.,fine_cost_seconds=100.)
FIELDS = {c:dict(type="number",role=None,unit="N") for c in ("x","cheap","fine","prior")}
FIELDS["split"] = dict(type="category",role=None,unit=None)


def sample(seed=391800):
    rng = np.random.default_rng(seed)
    x = np.r_[np.linspace(0,1,20),rng.uniform(size=144)]
    y = 10+2*x
    fine = 3+1.5*y[:44]+rng.normal(0,.05,44)
    return pl.DataFrame(dict(x=x,cheap=y,fine=fine.tolist()+[None]*120,prior=(fine-.005).tolist()+[None]*120,
                             split=["calibrate"]*20+["confirm"]*24+["target"]*120))


def run(frame, **kwargs):
    request = analyse.Analyse(sheet="s",run=dict(method="multifidelity",**(OPTIONS|kwargs))).run
    return analyse.run(frame,FIELDS,request)


def evaluate(seed):
    f = sample(seed)
    result = run(f)
    a,b = (f[c].to_list() for c in ("cheap","fine"))
    slope = (fsum((a[j]-a[i])*(b[j]-b[i]) for j in range(20) for i in range(j)) /
             fsum((a[j]-a[i])**2 for j in range(20) for i in range(j)))
    residual = [b[j]-slope*a[j] for j in range(20,44)]
    estimate = fsum(residual)/24+slope*fsum(a[44:])/120
    var = variance(residual)/24+slope**2*variance(a[44:])/120
    assert abs(result["tables"][1]["rows"][0][0]-slope)<1e-10
    assert result["tables"][3]["rows"][0]==[164,44,4564.,12000.,12000/4564]
    biased = run(f.with_columns([pl.when(pl.col("split")=="confirm").then(pl.col(c)+1).otherwise(pl.col(c)).alias(c)
                                 for c in ("prior","fine")]))
    assert biased["tables"][1] == result["tables"][1]
    assert not biased["reference_check_passed"] and len(biased["tables"]) == 5
    if not result["reference_check_passed"]:
        return seed,False,False,None,None
    _,mean,se,df,lo,hi = result["tables"][5]["rows"][0]
    assert abs(mean-estimate)<1e-10 and abs(var-se**2)<1e-10
    return seed,True,lo<=19.5<=hi,mean,se


def test_split_cost_and_accuracy():
    assert evaluate(391800)[1]


def test_refusals():
    f = sample()
    for other in [f.with_columns(x=pl.when(pl.col("split")=="target").then(pl.col("x")+1).otherwise(pl.col("x"))),
                  f.with_columns(prior=pl.col("prior")+.5),pl.concat([f,f.head(1)]),
                  f.with_columns(split=pl.lit("calibrate")),f.with_columns(fine=pl.col("fine").fill_null(0))]:
        with pytest.raises(Refusal):
            run(other)
    with pytest.raises(Refusal):
        run(f,coordinate_frame=" ")


if __name__ == "__main__":
    for seed in range(391800,391864):
        print(*evaluate(seed),flush=True)
