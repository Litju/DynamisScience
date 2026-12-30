"""Reference marginal likelihood, locked person partition and paired predictive stress."""
import json
import numpy as np
import polars as pl
import pytest
from scipy.special import expit, logsumexp, logit, roots_legendre
from scipy.stats import halfnorm

from dynamis_science.lab import analyse, inference
from dynamis_science.lab.response import Refusal

OPTIONS = dict(outcome="force", prior_mean=0., prior_mean_sd=2., prior_between_sd=2.,
               prior_within_sd=1., shared_level_probability=.5)
FIELDS = dict(person=dict(type="category",role="subject",unit=None),
              force=dict(type="number",role="outcome",unit="N"),
              reserved=dict(type="integer",role=None,unit=None))


def comparisons(y, ids, probability=.5):
    counts = np.bincount(ids).astype(float)
    means = np.bincount(ids,weights=y)/counts
    ss = ((y-means[ids])**2).sum()
    r = inference.BayesianPersons(**(OPTIONS | dict(shared_level_probability=probability)))
    fit = inference.hierarchy(counts,means,ss,0.,2.,2.,1.)
    shared, rows = inference.pooling_comparison(counts,means,ss,r,[(2.,fit)],lambda _:None)
    return fit, shared, rows[0]


def test_bayes_factor_dense_covariance_unequal_repeats():
    y = np.array([.7,-.3,.5,1.,1.4,1.3,-1.,.3,1.9,-.8])
    ids = np.repeat(np.arange(5), [1,2,3,1,3])
    u,w = roots_legendre(80)
    sigma = 5*(1+u)
    weights = np.log(5*w) + halfnorm.logpdf(sigma)

    def likelihood(tau):
        cov = 4. + tau**2*(ids[:,None]==ids) + sigma[:,None,None]**2*np.eye(len(y))
        solved = np.linalg.solve(cov,np.broadcast_to(y[None,:,None],(len(u),len(y),1)))
        logl = -.5*(np.linalg.slogdet(cov)[1] + solved[:,:,0]@y)
        return logsumexp(weights + logl)

    expected = likelihood(0.) - logsumexp(weights + [likelihood(2*s) for s in sigma])
    for probability in (.1,.8):
        _,_,(_,bf,prior,posterior,change) = comparisons(y,ids,probability)
        assert abs(bf-expected)<.005
        assert logit(posterior)-bf == pytest.approx(logit(prior))
        assert change<.002


def sample(seed, heterogeneous):
    rng = np.random.default_rng(seed)
    mean,tau,sigma = rng.normal(size=3)*[2.,2.*heterogeneous,1.]
    return mean+abs(tau)*rng.normal(size=(16,1))+abs(sigma)*rng.normal(size=(16,3))


def evaluate(y, **options):
    data = pl.DataFrame(dict(person=np.repeat(np.arange(16),3).astype(str),force=y.ravel(),
                             reserved=np.repeat([0]*12+[1]*4,3)))
    request = inference.BayesianPersons(held_out_person_flag="reserved",**(OPTIONS|options))
    return analyse.run(data,FIELDS,request)["tables"]


def test_no_validation_leak_and_actual_mixture_scores():
    panel = sample(641100,True)
    a = evaluate(panel)
    panel[12:] += 10
    b = evaluate(panel)
    assert a[:4]==b[:4] and a[-5]==b[-5]
    p = a[-5]["rows"][0][3]
    for x,y,z in zip(a[4]["rows"],a[-4]["rows"],a[-2]["rows"],strict=True):
        assert x[:3]==y[:3]==z[:3]
        assert z[3]==pytest.approx((1-p)*x[3]+p*y[3])
        assert z[6]==pytest.approx(-np.logaddexp(np.log1p(-p)-x[6],np.log(p)-y[6]))
        assert z[7]==pytest.approx((1-p)*x[7]+p*y[7])
    assert b[-2]["rows"]!=a[-2]["rows"]


def test_unresolved_scales_refuse():
    for p in (0,1,-.2,1.1):
        with pytest.raises(ValueError):
            inference.BayesianPersons(**(OPTIONS|dict(shared_level_probability=p)))
    with pytest.raises(Refusal,match="edge|boundary|resolution|resolved"):
        evaluate(sample(641100,True),prior_within_sd=.0001)


def stress(seed, heterogeneous):
    data = sample(seed,heterogeneous)
    ids = np.repeat(np.arange(12),3)
    separate, shared, (_,bf,_,p,change) = comparisons(data[:12].ravel(),ids)
    held = pl.DataFrame(dict(person=np.repeat(np.arange(4),3).astype(str), force=data[12:].ravel()))
    results = {}
    for label, fit in (("shared",shared),("separate",separate),("mixture",inference._model_average(shared,separate,p))):
        scores = inference._new_people(fit,held,"person","force",float(data[:12].mean()),"N")
        results[label] = scores[0]["rows"]
    return dict(bf=bf,p=p,change=change,results=results)


if __name__=="__main__":
    for seed in range(641100,641164):
        for heterogeneous in (False,True):
            try:
                item = stress(seed,heterogeneous)
            except Refusal as exc:
                item = dict(refused=str(exc))
            print(json.dumps(dict(seed=seed,heterogeneous=heterogeneous,**item),allow_nan=False),flush=True)


def test_design_conditioned_prior_sd_against_raw_draws():
    counts = np.array([1,2,2,3,14])
    owner = np.repeat(np.arange(len(counts)),counts)
    rng = np.random.default_rng(81094)
    size = 30000
    for p in (None,.8):
        r = inference.BayesianPersons(**(OPTIONS|dict(shared_level_probability=p)))
        mean = rng.normal(0,2,(size,1))
        tau = rng.normal(0,2,(size,1))
        tau[rng.random(size)<(p or 0)] = 0.
        levels = mean + tau*rng.normal(size=(size,len(counts)))
        data = levels[:,owner]+rng.normal(size=(size,1))*rng.normal(size=(size,len(owner)))
        direct = data.std(axis=1,ddof=1)
        fast = inference._replicated_spread(counts,r,draws=size)
        # Compare the two independent empirical CDFs.
        from scipy.stats import ks_2samp
        assert ks_2samp(fast,direct).statistic < .02
        # Trace of the covariance after subtracting the grand mean.
        expected = 1 + 4*(1-(p or 0))*(len(owner)-counts@counts/len(owner))/(len(owner)-1)
        assert np.mean(fast**2) == pytest.approx(expected,rel=.04)
