"""Direct covariance quadrature and prior-generated held-out lognormal panels."""
import numpy as np
import polars as pl
import pytest
from scipy.special import logsumexp, ndtr
from scipy.stats import norm

from dynamis_science.lab import analyse, inference
from dynamis_science.lab.response import Refusal

FIELDS = dict(person=dict(type="category",role="subject"),force=dict(type="number",unit="N"),
              reserve=dict(type="integer"))
OPTIONS = dict(outcome="force",prior_mean=0.,prior_mean_sd=.2,prior_between_sd=.12,prior_within_sd=.08,
               held_out_person_flag="reserve",log_ratio_reference=100.)


def sample(seed=438000):
    rng = np.random.default_rng(seed)
    mu,tau,sigma = rng.normal(size=3)*[.2,.12,.08]
    z = mu+abs(tau)*rng.normal(size=(12,1))+abs(sigma)*rng.normal(size=(12,4))
    return pl.DataFrame(dict(person=np.repeat(np.arange(12),4).astype(str),
                             force=100*np.exp(z.ravel()), reserve=np.repeat([0]*10+[1]*2,4))),mu


def fit(frame,**other):
    spec = analyse.Analyse(sheet="s",run=dict(method="bayesian_persons",**(OPTIONS|other)))
    return analyse.run(frame,{c:dict(role=None,unit=None)|v for c,v in FIELDS.items()},spec.run)


def dense(z, observed):
    # Quadrature in physical SD coordinates over the full Gaussian observation covariance.
    nodes,weights = np.polynomial.legendre.leggauss(96)
    grid = (nodes+1)*5
    logw = norm.logpdf(grid)+np.log(weights)
    ones = np.ones(len(z))
    by = np.kron(np.eye(len(z)//4),np.ones((4,4)))
    blocks = []
    for i,a in enumerate(.12*grid):
        matrix = .2**2*np.outer(ones,ones)+a*a*by+(.08*grid[:,None,None])**2*np.eye(len(z))
        sol = np.linalg.solve(matrix,np.broadcast_to(np.column_stack((z,ones)),(len(nodes),len(z),2)))
        logp = logw[i]+logw-.5*(np.linalg.slogdet(matrix)[1]+sol[:,:,0]@z)
        mean = .2**2*sol[:,:,0].sum(1)
        var = .2**2+a*a+(.08*grid)**2/4-.2**4*sol[:,:,1].sum(1)
        blocks.append(np.column_stack((logp,mean,norm.logpdf(np.log(observed/100),mean,np.sqrt(var)))))
    logp,means,logs = np.vstack(blocks).T
    w = logp-logsumexp(logp)
    return np.exp(w)@means,np.log(observed)-logsumexp(w+logs)


def test_positive_density_and_scale():
    frame,_ = sample()
    result = fit(frame)
    tables = result["tables"]
    observed = np.exp(np.log(frame["force"].to_numpy()[40:44]).mean())
    mean,loss = dense(np.log(frame["force"].to_numpy()[:40]/100),observed)
    assert tables[0]["rows"][0][1] == pytest.approx(mean,abs=.001)
    assert tables[-1]["rows"][0][6] == pytest.approx(loss,abs=.01)
    scaled = fit(frame.with_columns(force=pl.col("force")*10),log_ratio_reference=1000.)["tables"]
    assert scaled[0]["rows"][0][1] == pytest.approx(tables[0]["rows"][0][1],abs=1e-10)
    assert scaled[-1]["rows"][0][6]-tables[-1]["rows"][0][6] == pytest.approx(np.log(10),abs=1e-9)
    shifted = fit(frame.with_columns(force=pl.col("force")*(1+pl.col("reserve"))))["tables"]
    assert shifted[:4] == tables[:4] and shifted[-2] == tables[-2]
    with pytest.raises(Refusal,match="positive"):
        fit(frame.with_columns(force=pl.col("force")*0))


def calibration(seed):
    frame,mu = sample(seed)
    z = np.log(frame["force"].to_numpy()/100).reshape(12,4)
    means = z.mean(1)
    result = inference.hierarchy(np.full(10,4.),means[:10],((z[:10]-means[:10,None])**2).sum(),0.,.2,.12,.08)
    inference.check_log_grid(result,inference.BayesianPersons(**OPTIONS))
    w = result["w"]
    p = w@ndtr((mu-result["m"])/np.sqrt(result["v"]))
    scale = np.sqrt(result["v"]+result["tau"]**2+result["sigma"]**2/4)
    held = [w@ndtr((m-result["m"])/scale) for m in means[-2:]]
    return [seed,float(p),*map(float,held)]


if __name__ == "__main__":
    for seed in range(438000,438064):
        try:
            print(*calibration(seed),flush=True)
        except Refusal as exc:
            print(seed,"refused",str(exc),flush=True)
