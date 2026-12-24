"""Several outcomes and groups in one model: agreement with one dense normal distribution, known truth, missing outcomes, refusals."""
import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import analyse, engines
from dynamis_science.lab.engines import Budget
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.qualify_joint import BASE, study
from dynamis_science.lab.response import Refusal

pytestmark = pytest.mark.skipif(not next(s for s in engines.status() if s["engine"] == "julia")["available"], reason="Julia is not on this computer")
KINDS = {"who": dict(type="category", role="subject", unit=None), "day": dict(type="date", role="time", unit=None), "role": dict(type="category", role=None, unit=None), "weight": dict(type="number", role=None, unit="kg"),
         "x": dict(type="number", role=None, unit="min"), "jump": dict(type="number", role=None, unit="cm"), "sprint": dict(type="number", role=None, unit="s")}
ASK = dict(method="respond", outcomes=["jump", "sprint"], exposures=["x"], moderators=["role"], fades_from=5, fades_to=80)


def go(frame, **more):
    return analyse.run(frame, {k: v for k, v in KINDS.items() if k in frame.columns}, analyse.Analyse(sheet="x", run=ASK | more).run)


def test_the_worker_agrees_with_one_dense_normal():
    """Log posterior, shared effects and own effects from the full covariance matrix over persons, outcomes and days."""
    rng, P, span = np.random.default_rng(4), 5, 60.
    rows = []       # person, outcome, time; some outcomes missing on some days
    for p in range(P):
        for d in np.sort(rng.choice(np.arange(3., 60), 6, False)):
            rows += [(p, o, d) for o in range(2) if rng.random() < .8]
    p, o, t = np.array(sorted(rows)).T
    p, o, n = p.astype(int), o.astype(int), len(rows)
    y, day = rng.normal(size=n) + p, np.unique(np.c_[p, t], axis=0, return_inverse=True)[1].reshape(-1)
    amount = rng.gamma(2, 1, (P, 60))
    usual, M, pool = amount.mean(1), np.c_[np.ones(P), np.arange(P) < 2, np.arange(P) >= 2].astype(float), np.array([0., 1, 1])
    tau, walk, pull, A, B = np.array([[8.], [20.]]), np.array([.7, .4]), np.array([.5, .3]), rng.normal(size=(4, 6)), rng.normal(size=(2, 4))
    G, R, X, prior = A @ A.T / 6, B @ B.T / 4, np.c_[np.ones(n), t / 60], np.array([10., 5])
    out, _ = engines.run("julia", "joint", dict(outcomes=2, span=span, drift=1, draws=4, warm=1, thin=1), dict(outcome=y, time=t, person=p + 1., which=o + 1., day=day + 1., shared=X, moderators=M[p], pool=pool, event_person=np.repeat(np.arange(1., 6), 60),
                         event_term=np.ones(300), event_time=np.tile(np.arange(60.), P), event_amount=amount.reshape(-1), usual=usual[:, None], begins=np.zeros((P, 1)), fade_low=np.array([3.]), fade_high=np.array([50.]), scale=np.array([2.]), prior=prior,
                         check_tau=tau, check_walk=walk, check_pull=pull, check_own=G, check_scatter=R), outputs=("log_posterior", "beta", "own"), budget=Budget(120, 1536))
    F = np.array([(np.expm1(1 / tau[k, 0]) * sum(amount[i, s] * np.exp(-(a - s) / tau[k, 0]) for s in range(60) if s < a) - usual[i] * (1 - np.exp(-a / tau[k, 0]))) / 2 for i, k, a in zip(p, o, t)])
    Z = np.zeros((n, 4))
    Z[np.arange(n), 2 * o], Z[np.arange(n), 2 * o + 1] = 1, F
    same, first = p[:, None] == p, np.array([t[(p == i) & (o == k)].min() for i, k in zip(p, o)])
    V = same * (Z @ G @ Z.T) + same * (o[:, None] == o) * (walk[o] ** 2 / span)[:, None] * (np.minimum.outer(t, t) - first) + (day[:, None] == day) * R[np.ix_(o, o)]
    W, sd = np.zeros((n, 10)), np.concatenate([np.r_[prior, 5, pull[k], pull[k]] for k in range(2)])
    for k in range(2):
        W[:, 5 * k:5 * k + 5] = (o == k)[:, None] * np.c_[X, F[:, None] * M[p]]
    full = V + W @ np.diag(sd ** 2) @ W.T
    half = lambda x: np.log1p(x) - np.log1p(x ** 2)       # noqa: E731

    def spreads(S, a):
        k, inverse = len(S), np.linalg.inv(S)
        return -(2 + 2 * k) / 2 * np.linalg.slogdet(S)[1] - (2 + k) / 2 * np.log(2 * np.diag(inverse) + 1 / a ** 2).sum() + (k + 1) / 2 * np.log(np.diag(S)).sum()

    exact = -np.linalg.slogdet(full)[1] / 2 - y @ np.linalg.solve(full, y) / 2 + half(walk).sum() + (np.log1p(pull) - pull ** 2 / 8).sum() + spreads(G, np.array([5., 1, 5, 1])) + spreads(R, np.ones(2))
    assert out["log_posterior"] == pytest.approx(exact, abs=1e-6)
    beta = sd ** 2 * (W.T @ np.linalg.solve(full, y))
    assert out["beta"].reshape(-1) == pytest.approx(beta, abs=1e-7)
    e = np.linalg.solve(V, y - W @ beta)
    centre = np.array([G @ (Z[p == i].T @ e[p == i]) for i in range(P)])
    spread = np.array([np.sqrt(np.diag(G - G @ Z[p == i].T @ np.linalg.solve(V[np.ix_(p == i, p == i)], Z[p == i] @ G))) for i in range(P)])
    mean, sd = (out["own"][:, c].reshape(6, P).T[:, :4] for c in (0, 1))
    assert np.abs((mean - centre) / spread).max() < 5 / np.sqrt(4000) and sd == pytest.approx(spread, rel=.08)
