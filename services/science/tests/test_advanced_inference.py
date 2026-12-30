"""Advanced inference against dense, brute-force and closed-form references, and its reasons to refuse."""
import numpy as np
import polars as pl
import pytest
import statsmodels.api as sm
from scipy import stats

from dynamis_science.lab import analyse, experiment, inference
from dynamis_science.lab.response import Refusal
from scripts.qualify_general import ask
from scripts.qualify_inference import registered


def test_series_matches_a_dense_likelihood_with_gaps():
    rng = np.random.default_rng(1)
    t = np.delete(np.arange(30.), [4, 5, 19])
    X = np.column_stack([np.ones(27), t - 15, t >= 15, np.where(t >= 15, t - 15, 0)])
    y = X @ [3, .1, 1, -.1] + rng.normal(size=27)
    w, beta, scale = inference.series_fit(X, y, t)
    logs = []
    for i in range(0, 191, 19):
        V = inference.RHO[i] ** np.abs(t[:, None] - t)
        fit = sm.GLS(y, X, sigma=V).fit()
        assert beta[i] == pytest.approx(fit.params, rel=1e-8) and scale[i] == pytest.approx(fit.bse, rel=1e-8)
        iV = np.linalg.inv(V)
        logs.append(-.5 * np.linalg.slogdet(V)[1] - .5 * np.linalg.slogdet(X.T @ iV @ X)[1] - 11.5 * np.log(fit.resid @ iV @ fit.resid))
    ratio = np.log(w[::19]) - logs
    assert ratio == pytest.approx(ratio[0], abs=1e-7)
    with pytest.raises(Refusal, match="At least 8"):
        ask(pl.DataFrame(dict(t=t, y=y)), method="interrupted", outcome="y", time="t", change_at=26)
    with pytest.raises(Refusal, match="regular grid"):
        ask(pl.DataFrame(dict(t=np.r_[t[:-1], 29.37], y=y)), method="interrupted", outcome="y", time="t", change_at=15)


def test_hierarchy_matches_brute_force_integration_of_the_full_covariance():
    rng = np.random.default_rng(2)
    n = np.array([1, 2, 3, 4, 2])
    owner = np.repeat(np.arange(5), n)
    y = rng.normal(100, 6, 5)[owner] + rng.normal(0, 3, 12)
    mean = np.array([y[owner == i].mean() for i in range(5)])
    fit = inference.hierarchy(n.astype(float), mean, ((y - mean[owner]) ** 2).sum(), 95, 15, 8, 4)
    Z = owner[:, None] == owner
    top = stats.multivariate_normal(np.full(12, 95.), 225 * np.ones((12, 12)) + 36 * Z + 9 * np.eye(12)).logpdf(y)

    def joint(sigma, tau, k=0):
        cov = 225 * np.ones((12, 12)) + tau ** 2 * Z + sigma ** 2 * np.eye(12)
        return tau ** k * np.exp(stats.multivariate_normal(np.full(12, 95.), cov).logpdf(y) - top - tau ** 2 / 128 - sigma ** 2 / 32)
    x, wx = np.polynomial.legendre.leggauss(60)
    tau, wt, sig, ws = 20 * (x + 1), 20 * wx, .5 + 9.75 * (x + 1), 9.75 * wx
    grid = np.array([[joint(s, t) for s in sig] for t in tau])
    total = wt @ grid @ ws
    assert fit["w"] @ fit["tau"] == pytest.approx((wt * tau) @ grid @ ws / total, rel=2e-3)
    assert fit["w"] @ fit["sigma"] == pytest.approx(wt @ grid @ (ws * sig) / total, rel=2e-3)
    assert fit["evidence"] == pytest.approx(np.log(total) + top + 6 * np.log(2 * np.pi) + .5 * np.log(n).sum(), abs=.005)
    # one person's level at fixed spreads: condition the full normal directly
    tau0, s0 = 5., 3.
    one = dict(tau=np.array([tau0]), sigma=np.array([s0]))
    h = 1 / (tau0 ** 2 + s0 ** 2 / n)
    one["v"] = np.array([1 / (h.sum() + 1 / 225)])
    one["m"] = np.array([((h * mean).sum() + 95 / 225) * one["v"][0]])
    c, e = inference.person_level(one, n[1], mean[1])
    K = 225 * np.ones((12, 12)) + tau0 ** 2 * Z + s0 ** 2 * np.eye(12)
    k = 225 + tau0 ** 2 * (owner == 1)
    assert c[0] == pytest.approx(95 + k @ np.linalg.solve(K, y - 95), rel=1e-9)
    assert e[0] ** 2 == pytest.approx(225 + tau0 ** 2 - k @ np.linalg.solve(K, k), rel=1e-9)


def test_joint_replications_against_dense_conditioning():
    # Independent check via conditioning the two latent levels on all three noisy readings.
    n = np.array([1,2])
    owner = np.array([0,1,1])
    y = np.array([2.,-1.,1.])
    mean = np.array([2.,0.])
    latent = np.full((2,2), 9.) + np.eye(2)
    design = np.eye(2)[owner]
    weight = np.linalg.solve(design @ latent @ design.T + 4*np.eye(3), design @ latent)
    target = latent-latent @ design.T @ weight
    variance = 1/(1/9 + np.sum(1/(1+4/n)))
    centre = variance*np.sum(mean/(1+4/n))
    grid = dict(m=np.array([centre]), v=np.array([variance]), tau=np.array([1.]), sigma=np.array([2.]))
    draws = inference._joint_levels(np.random.default_rng(107704), grid, np.zeros(100000, dtype=int), n, mean)
    assert draws.mean(axis=0) == pytest.approx(y @ weight,abs=.025)
    assert np.cov(draws.T) == pytest.approx(target,abs=.04)


def test_bayesian_persons_pull_the_sparse_person_most_and_flag_wrong_priors():
    rng = np.random.default_rng(3)
    who = np.repeat(np.arange(8), [1, 6, 6, 6, 6, 6, 6, 6])
    y = np.r_[130, (rng.normal(100, 4, 8)[who] + rng.normal(0, 4, 43))[1:]]
    frame = pl.DataFrame(dict(who=who.astype(str), y=y))
    run = dict(method="bayesian_persons", outcome="y", prior_mean=100, prior_mean_sd=20, prior_between_sd=8, prior_within_sd=5)
    tables = ask(frame, **run)
    people = tables[1]["rows"]
    assert abs(people[0][3] - people[0][2]) > 3 * max(abs(p[3] - p[2]) for p in people[1:])
    assert tables == ask(frame, **run)
    with pytest.raises(Refusal, match="repeated tests"):
        ask(frame.unique("who"), **run)


def test_imputation_reproduces_the_observed_regression_and_moves_linearly():
    rng = np.random.default_rng(4)
    x, g = rng.normal(50, 5, 60), np.tile(["A", "B"], 30)
    y = .8 * x + 4 * (g == "B") + rng.normal(0, 2, 60)
    gone = np.arange(60) % 6 == 1
    frame = pl.DataFrame(dict(who=np.arange(60).astype(str), g=g, x=x, y=[None if m else v for m, v in zip(gone, y)]))
    run = dict(method="missing_outcomes", outcome="y", by="g", known_before=["x"], shifted_group="B", largest_shift=-30, imputations=500)
    rows = ask(frame, **run)[0]["rows"]
    ref = sm.OLS(y[~gone], np.column_stack([np.ones(50), g[~gone] == "B", x[~gone]]).astype(float)).fit()
    assert rows[0][1] == pytest.approx(ref.params[1], abs=.1)
    assert (rows[0][3] - rows[0][2]) / (ref.conf_int()[1] @ [-1, 1]) == pytest.approx(1, abs=.05)
    steps = np.diff([row[1] for row in rows])
    assert steps == pytest.approx(steps[0], rel=1e-8) and steps[0] < 0
    assert rows[0][2] > 0 > rows[-1][3] or rows[-1][2] < 0          # the conclusion tips inside the range
    q, se, df, lam = inference.rubin(np.array([1., 2., 3.]), np.array([.5, .5, .5]), 40)
    assert (q, se ** 2, lam) == pytest.approx((2, .5 + 4 / 3, 4 / 3 / (.5 + 4 / 3)))
    with pytest.raises(Refusal, match="nothing to shift"):
        ask(frame.filter(~((pl.col("g") == "B") & pl.col("y").is_null())), **run)


def test_spread_of_responses_is_signed_and_follows_the_chi_square_limits():
    rng = np.random.default_rng(5)
    a, b = rng.normal(0, 3, 25), rng.normal(0, 2, 20)
    frame = pl.DataFrame(dict(who=np.arange(45).astype(str), g=["A"] * 25 + ["B"] * 20, y=np.r_[a, b]))
    est, low, high, _ = ask(frame, method="response_spread", change="y", by="g", without="A", smallest=1)[0]["rows"][0]
    assert est == pytest.approx(-np.sqrt(a.var(ddof=1) - b.var(ddof=1)))
    flipped = ask(frame, method="response_spread", change="y", by="g", without="B", smallest=1)[0]["rows"][0]
    assert flipped[:3] == pytest.approx([-est, -high, -low])


def test_blocked_and_factorial_draws_are_balanced_and_analysed_as_registered():
    base = dict(name="S", question="Synthetic", design="groups", conditions=["No", "Yes"], persons=[f"P{i}" for i in range(24)], outcome="y", smallest=1, noise=1, between=1)
    blocks = ["a"] * 8 + ["b"] * 16
    plan = experiment.register(experiment.RegisterExperiment(**base, blocks=blocks, second=["Low", "High"]))
    rows = plan["tables"][0]["rows"]
    for block, each in (("a", 2), ("b", 4)):
        cells = [tuple(row[2:]) for row, own in zip(rows, blocks) if own == block]
        assert {cells.count(c) for c in set(cells)} == {each} and len(set(cells)) == 4
    assert "Holm" in plan["analysis"]
    # A plain two-group registration keeps its earlier draw.
    old = experiment.register(experiment.RegisterExperiment(**base))
    order = np.random.default_rng(1).permutation(24)
    assert {p for p, _, c in old["tables"][0]["rows"] if c == "No"} == {f"P{i}" for i in order[::2]}
    with pytest.raises(ValueError, match="belong to groups"):
        experiment.RegisterExperiment(**base | dict(design="crossover", blocks=blocks))
    with pytest.raises(ValueError, match="block of every person"):
        experiment.RegisterExperiment(**base, blocks=blocks[:-1])
    assert set(registered(np.random.default_rng(1), True)) == {"first", "second", "interaction"}


def test_factorial_effects_match_robust_regression():
    rng = np.random.default_rng(8)
    people = [f"P{i:02d}" for i in range(24)]
    blocks = ["a"] * 12 + ["b"] * 12
    q = experiment.RegisterExperiment(name="S", question="Synthetic", design="groups", conditions=["No", "Yes"], persons=people, blocks=blocks, second=["Low", "High"], outcome="y", smallest=1, noise=1, between=1)
    rows = experiment.register(q)["tables"][0]["rows"]
    y = rng.normal(size=24)
    both = pl.DataFrame([(*row, v) for row, v in zip(rows, y)], schema=["_who", "_n", "_given", "_second", "_y"], orient="row")
    from dynamis_science.lab.analyse import Sheet
    mean, low, high, p, n, _, extras, _ = experiment._adjusted(q, both, Sheet(both, dict(_who=dict(type="category", role="subject", unit=None))))
    a, b = (np.array([row[i] == v for row in rows]) - .5 for i, v in ((2, "Yes"), (3, "High")))
    ref = sm.OLS(y, np.column_stack([np.ones(24), a, b, a * b, np.array(blocks) == "b"]).astype(float)).fit(cov_type="HC3", use_t=True)
    assert [mean, low, high, p] == pytest.approx([ref.params[1], *ref.conf_int()[1], ref.pvalues[1]], rel=1e-8)
    assert extras[0]["rows"][1][1:5] == pytest.approx([ref.params[3], *ref.conf_int()[3], ref.pvalues[3]], rel=1e-8)


def test_hidden_cause_formula_equals_the_regression_that_measured_it():
    rng = np.random.default_rng(21)
    n = 60
    x, u = rng.normal(size=n), rng.normal(size=n)
    d = x + .8 * u + rng.normal(size=n)
    y = d + x + 1.5 * u + rng.normal(size=n)

    def fit(y, *columns):
        X = np.column_stack([np.ones(n), *columns])
        q = np.linalg.lstsq(X, y, rcond=None)[0]
        rss = ((y - X @ q) ** 2).sum()
        return q[1], np.sqrt(rss / (n - X.shape[1]) * np.linalg.inv(X.T @ X)[1, 1]), rss
    short, long = fit(y, d, x), fit(y, d, x, u)
    of_y, of_d = 1 - long[2] / short[2], 1 - fit(d, x, u)[2] / fit(d, x)[2]
    assert inference.shifted(short[0], short[1], n - 3, of_y, of_d) == pytest.approx(long[:2])
    frame = pl.DataFrame(dict(who=[f"P{i}" for i in range(n)], y=y, dose=d, x=x))
    columns = {c: dict(type="category" if c == "who" else "number", role="subject" if c == "who" else None, unit=None) for c in frame.columns}

    def ask(frame, **run):
        return analyse.run(frame, columns, analyse.Analyse(sheet="s", run=run).run)["tables"]
    out = ask(frame, method="hidden_cause", outcome="y", exposure="dose", equal=["x"], compare_with="x")
    unsure, gone = (v / 100 for v in out[1]["rows"][0])
    assert out[0]["rows"][0][0] == pytest.approx(short[0])
    assert inference.shifted(short[0], short[1], n - 3, gone, gone)[0] == pytest.approx(0, abs=1e-9)
    moved, wide = inference.shifted(short[0], short[1], n - 3, unsure, unsure)
    assert moved - stats.t.ppf(.975, n - 4) * wide == pytest.approx(0, abs=1e-9)
    with pytest.raises(Refusal, match="one row per person"):
        ask(pl.concat([frame, frame]), method="hidden_cause", outcome="y", exposure="dose", equal=["x"], compare_with="x")
