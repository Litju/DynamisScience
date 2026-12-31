"""RES-1077 exact marginal likelihood checks and prespecified large-shift study."""
from itertools import combinations
from math import log

import numpy as np
import polars as pl
import pytest
from scipy.special import softmax
from scipy.stats import multivariate_normal

from dynamis_science.lab.response import Refusal
from scripts.qualify_gaps import COLUMNS, ask


OPTIONS = dict(time="t", outcome="y", bayesian_partitions=True, level_prior_mean=0.,
               level_prior_sd=4., known_noise_sd=.5, iid_noise_reviewed=True)


def observations(size=10):
    y = np.repeat([0., 6., -3.], [size, size, size+5])
    return pl.DataFrame(dict(t=np.arange(len(y)), y=y))


def fit(frame, **options):
    return ask(frame, method="change_point", **(OPTIONS | options))["tables"]


def test_direct_gaussian_enumeration():
    frame = observations()
    count, location, future = fit(frame)
    y = frame["y"].to_numpy()[:30]
    partitions, evidence = [], []
    for k in range(3):
        options = [c for c in combinations(range(1,30), k) if min(np.diff((0,*c,30)))>=8]
        for c in options:
            groups = np.searchsorted(c, np.arange(30), side="right")
            cov = .25*np.eye(30)+16*(groups[:,None]==groups[None,:])
            evidence.append(multivariate_normal.logpdf(y, cov=cov)-log(len(options)))
            partitions.append(c)
    weights = softmax(evidence)
    for k, mass in count["rows"]:
        assert mass == pytest.approx(sum(p for p,c in zip(weights,partitions) if len(c)==k),abs=1e-9)
    for i, mass in location["rows"]:
        assert mass == pytest.approx(sum(p for p,c in zip(weights,partitions) if i in c),abs=1e-9)
        if i in (10,20):
            assert mass > .99
    other = fit(frame.with_columns(y=pl.when(pl.col("t")>=30).then(0).otherwise(pl.col("y"))))
    assert other[:2] == [count,location] and other[2] != future


def test_large_shift_sequences():
    rng = np.random.Generator(np.random.PCG64(107701))
    failed = []
    for i in range(50):
        f = observations(20)
        counts, _, scores = fit(f.with_columns(y=f["y"]+rng.normal(0,.5,len(f))))
        if counts["rows"][2][1] <= .95 or sum(a-b for _,a,b,_ in scores["rows"]) <= 0:
            failed.append(i)
    assert len(failed) <= 3, failed


def test_partition_refusal_and_interfaces(tmp_path):
    from test_extension_routes import check_interfaces
    f = observations()
    for kw in [dict(iid_noise_reviewed=False), dict(maximum_changes=4), dict(steady_trend=True)]:
        with pytest.raises(Refusal):
            fit(f, **kw)
    with pytest.raises(Refusal):
        fit(f.filter(pl.col("t")!=16))
    check_interfaces(tmp_path, "change_point", {k:COLUMNS[k] for k in f.columns}, f.rows(), OPTIONS)
