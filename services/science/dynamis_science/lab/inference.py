"""A change within one series, persons in a full Bayesian hierarchy, outcomes that went missing, and spread in the response to a treatment."""
from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field
from scipy import linalg, optimize, stats

from .response import Refusal
from .sheets import Ref
from .squad import Request

Positive = Annotated[float, Field(gt=1e-9, le=1e12)]


class Interrupted(Request):
    """One person or group followed over time: how far the level and the slope moved when something changed. Neighbouring values may resemble each other, and the uncertainty about how much is included."""
    method: Literal["interrupted"] = "interrupted"
    outcome: Ref
    time: Ref
    change_at: float                                # first time that belongs to the new period


class BayesianPersons(Request):
    """Everyone's own level in one Bayesian hierarchy with your priors, solved by numerical integration. Persons with few tests lean on the group."""
    method: Literal["bayesian_persons"] = "bayesian_persons"
    outcome: Ref
    prior_mean: float
    prior_mean_sd: Positive
    prior_between_sd: Positive            # scale of a half-normal prior
    held_out_person_flag: Ref | None = None
    log_ratio_reference: Positive | None = None
    shared_level_probability: float | None = Field(default=None, ge=.001, le=.999)
    prior_within_sd: Positive             # scale of a half-normal prior
    seed: int = Field(default=1, ge=0, le=2147483647)


class MissingOutcomes(Request):
    """Two groups with outcomes that went missing: multiple imputation, then how much worse the unseen values would have to be before the conclusion changes."""
    method: Literal["missing_outcomes"] = "missing_outcomes"
    outcome: Ref
    by: Ref
    known_before: Annotated[list[Ref], Field(max_length=5)] = []     # numbers known for everybody, such as the first test
    shifted_group: Annotated[str, Field(min_length=1, max_length=80)]
    largest_shift: float                            # in outcome units, added to every imputed value of that group
    imputations: int = Field(default=50, ge=20, le=500)
    seed: int = Field(default=1, ge=0, le=2147483647)


class HiddenCause(Request):
    """How strong would something nobody measured have to be before a link disappears? Straight-line model with the measured causes held equal."""
    method: Literal["hidden_cause"] = "hidden_cause"
    outcome: Ref
    exposure: Ref
    equal: Annotated[list[Ref], Field(min_length=1, max_length=8)]           # measured causes, held equal
    compare_with: Ref                                                        # the measured cause that the hidden one is compared with


class ResponseSpread(Request):
    """Do persons really differ in their response? Compares the spread of change with a treatment against the spread without it."""
    method: Literal["response_spread"] = "response_spread"
    change: Ref
    by: Ref
    without: Annotated[str, Field(min_length=1, max_length=80)]       # the group that did not get the treatment
    smallest: Positive


def _table(title, head, rows):
    return dict(title=title, head=head, rows=rows)


def mixture(weights, centres, scales, law, level):
    """Quantile of a weighted mixture; law is a standard cdf."""
    centres, scales = np.broadcast_arrays(centres, scales)
    low, high = (centres - 1e3 * scales).min(), (centres + 1e3 * scales).max()
    return float(optimize.brentq(lambda x: (weights * law((x - centres) / scales)).sum() - level, low, high, xtol=1e-10 * (high - low), rtol=1e-12))


# one series --------------------------------------------------------------------------------------------

RHO = np.linspace(-.95, .95, 191)


def series_fit(X, y, steps):
    """Regression with AR(1) errors: flat prior on the correlation, integrated out over a grid; the rest is exact."""
    n, p = X.shape
    logs, beta, scale = [], [], []
    gaps = np.diff(steps)
    for rho in RHO:
        keep = np.sqrt(1 - rho ** (2 * gaps))
        A, b = X.copy(), y.copy()                    # whitened row by row, also over missing times
        A[1:], b[1:] = (X[1:] - (rho ** gaps)[:, None] * X[:-1]) / keep[:, None], (y[1:] - rho ** gaps * y[:-1]) / keep
        q, R = np.linalg.qr(A)
        coef = linalg.solve_triangular(R, q.T @ b)
        rss = float(((b - A @ coef) ** 2).sum())
        inverse = linalg.solve_triangular(R, np.eye(p))
        logs.append(-np.log(keep).sum() - np.log(np.abs(np.diag(R))).sum() - (n - p) / 2 * np.log(rss))
        beta.append(coef)
        scale.append(np.sqrt(rss / (n - p) * (inverse ** 2).sum(1)))
    w = np.exp(np.array(logs) - max(logs))
    return w / w.sum(), np.array(beta), np.array(scale)


def interrupted(s, r, **_):
    from .analyse import _done

    s.number(r.outcome), s.number(r.time)
    if r.outcome == r.time:
        raise Refusal("Choose different columns for the outcome and time.")
    names = [r.outcome, r.time, *([s.subject] if s.subject else [])]
    used, lost = s.complete(*names)
    if s.subject and used[s.subject].n_unique() > 1:
        raise Refusal("This method follows one person or one group. Filter the sheet to one first.")
    used = used.sort(r.time)
    t, y = (used[c].to_numpy().astype(float) for c in (r.time, r.outcome))
    if not (np.isfinite(t).all() and np.isfinite(y).all()):
        raise Refusal("Time and outcome must be finite.")
    if (np.diff(t) <= 0).any():
        raise Refusal("Every time may appear once.")
    step = np.diff(t).min()
    steps = (t - t[0]) / step
    if np.abs(steps - np.round(steps)).max() > 1e-6:
        raise Refusal("Times must lie on one regular grid. Gaps are fine.")
    after = t >= r.change_at - 1e-9 * step
    if min(after.sum(), (~after).sum()) < 8:
        raise Refusal(f"At least 8 values are needed before and after the change; there are {int((~after).sum())} and {int(after.sum())}.")
    X = np.column_stack([np.ones(len(t)), t - r.change_at, after, np.where(after, t - r.change_at, 0)])
    line = X @ np.linalg.lstsq(X, y, rcond=None)[0]
    if ((y - line) ** 2).sum() <= 1e-20 * max(1, (y ** 2).sum()):
        raise Refusal("The values lie exactly on the lines, so there is no error to judge against.")
    w, beta, scale = series_fit(X, y, np.round(steps))
    law, df = (lambda z: stats.t.cdf(z, len(y) - 4)), len(y) - 4
    rows = []
    unit, clock = s.columns[r.outcome]["unit"] or "units", s.columns[r.time]["unit"] or "step"
    for j, name in ((2, f"Jump in level ({unit})"), (3, f"Change in slope ({unit} per {clock})"), (1, f"Slope before ({unit} per {clock})")):
        below = float((w * law(-beta[:, j] / scale[:, j])).sum())
        rows.append([name, float(w @ beta[:, j]), *(mixture(w, beta[:, j], scale[:, j], law, q) for q in (.025, .975)), 2 * min(below, 1 - below)])
    ends = [float(RHO[min(np.searchsorted(np.cumsum(w), q), len(RHO) - 1)]) for q in (.025, .975)]
    jump = rows[0]
    cautions = ["The change is judged against the line before it. Anything else that happened at the same time is mixed in.",
                "One series, one change: this cannot show what would happen in others."]
    if ends[1] > .8:
        cautions.append("Neighbouring values may be strongly linked. The series could drift this far by itself, and the interval widens for that.")
    return _done(f"The level moved by {jump[1]:.3g} {unit} at the change, 95% range {jump[2]:.3g} to {jump[3]:.3g}.",
                 [_table("What changed", ["Effect", "Estimate", "Low 95%", "High 95%", "Two-sided tail"], rows),
                  _table("Link between neighbouring values", ["Average", "Low 95%", "High 95%"], [[float(w @ RHO), *ends]]),
                  _table("Series", [r.time, r.outcome, "Fitted lines"], [[float(a), float(b), float(c)] for a, b, c in zip(t, y, X @ (w @ beta))])],
                 lost, cautions, values=len(y), degrees_of_freedom=df, model_version="segmented-ar1-integrated/1")


# persons -----------------------------------------------------------------------------------------------

def hierarchy(n, mean, within, m0, s0, a, b, *, resolution=80):
    """Joint posterior of the two SDs on an adaptive grid. Person levels and the group mean are integrated exactly."""
    persons, rows = len(n), n.sum()

    def surface(tau, sigma):
        # Bound person-axis scratch without changing the order of any reduction.
        step = max(1, 500000 // (persons*len(sigma)))
        if step >= len(tau):
            return block(tau,sigma)
        blocks = [block(tau[i:i+step],sigma) for i in range(0,len(tau),step)]
        return tuple(np.concatenate(values) for values in zip(*blocks))

    def block(tau, sigma):
        v = tau[:, None, None] ** 2 + sigma[None, :, None] ** 2 / n          # tau x sigma x person
        h = 1 / v
        P = h.sum(-1) + 1 / s0 ** 2
        m = ((h * mean).sum(-1) + m0 / s0 ** 2) / P
        quad = (h * (mean - m[..., None]) ** 2).sum(-1) + (m - m0) ** 2 / s0 ** 2
        log = (-.5 * np.log(v).sum(-1) - .5 * np.log(P * s0 ** 2) - .5 * quad - (rows - persons) * np.log(sigma) - within / (2 * sigma ** 2)
               - tau[:, None] ** 2 / (2 * a * a) - sigma ** 2 / (2 * b * b) + np.log(tau)[:, None] + np.log(sigma))
        return log, m, 1 / P
    tau, sigma = np.geomspace(a * 1e-4, a * 10, 120), np.geomspace(b * 1e-4, b * 10, 400)
    for size in (60, 80, resolution):
        log, m, v = surface(tau, sigma)
        w = np.exp(log - log.max())
        if not np.isfinite(w).all():
            raise Refusal("The posterior grid exceeds numerical range. Check units and priors.")
        i, j = np.flatnonzero(w.max(1) > 1e-9), np.flatnonzero(w.max(0) > 1e-9)
        tau = np.geomspace(tau[max(i[0] - 1, 0)], tau[min(i[-1] + 1, len(tau) - 1)], size)
        sigma = np.geomspace(sigma[max(j[0] - 1, 0)], sigma[min(j[-1] + 1, len(sigma) - 1)], size)
    log, m, v = surface(tau, sigma)
    top = log.max()
    w = np.exp(log - top)
    steps = np.log(tau[1] / tau[0]) * np.log(sigma[1] / sigma[0])
    for axis in (0, 1):                               # trapezoid ends
        np.moveaxis(w, axis, 0)[[0, -1]] *= .5
    evidence = float(top + np.log(w.sum() * steps))
    T, S = np.meshgrid(tau, sigma, indexing="ij")
    keep = w > 1e-12 * w.max()
    return dict(w=w[keep] / w[keep].sum(), tau=T[keep], sigma=S[keep], m=m[keep], v=v[keep], evidence=evidence)


def person_level(fit, n, mean):
    """Centre and spread of one person's level at every grid point."""
    h = fit["tau"] ** 2 / (fit["tau"] ** 2 + fit["sigma"] ** 2 / n)
    return h * mean + (1 - h) * fit["m"], np.sqrt((1 - h) * fit["tau"] ** 2 + (1 - h) ** 2 * fit["v"])


def _joint_levels(rng, fit, pick, n, mean):
    """One common population draw per replicate, then independent conditional levels."""
    population = rng.normal(fit["m"][pick], np.sqrt(fit["v"][pick]))
    between = fit["tau"][pick]**2
    within = fit["sigma"][pick]**2
    levels = []
    for count, average in zip(n, mean, strict=True):
        sampling = within/count
        total = between+sampling
        conditional = (between*average+sampling*population)/total
        levels.append(rng.normal(conditional, np.sqrt(between*sampling/total)))
    return np.column_stack(levels)


def _quantile(w, x, q):
    order = np.argsort(x)
    return float(np.interp(q, np.cumsum(w[order]) - w[order] / 2, x[order]))


def _summary(data, who, y):
    g = data.group_by(who).agg(pl.len().alias("n"), pl.col(y).mean().alias("m"), ((pl.col(y) - pl.col(y).mean()) ** 2).sum().alias("ss")).sort(who)
    return g[who].to_list(), g["n"].to_numpy().astype(float), g["m"].to_numpy(), g["ss"].to_numpy()


def _new_people(fit, held, who, y, train_mean, unit):
    """Score each unseen person's observed mean once, integrating all grid uncertainty."""
    from scipy.special import logsumexp
    ids, counts, observed, _ = _summary(held, who, y)
    weights, mu = fit["w"], fit["m"]
    centre = float(weights @ mu)
    limits, rows = {}, []
    for person, count, value in zip(ids, counts, observed):
        scale = np.sqrt(fit["v"] + fit["tau"]**2 + fit["sigma"]**2/count)
        if count not in limits:
            limits[count] = [mixture(weights, mu, scale, stats.norm.cdf, q) for q in (.025, .975)]
        lower, upper = limits[count]
        score = -float(logsumexp(np.log(weights) + stats.norm.logpdf(value, mu, scale)))
        pit = float(weights @ stats.norm.cdf(value, mu, scale))
        rows.append([person, int(count), float(value), centre, lower, upper, score, pit])
    values = np.array([r[2:] for r in rows])
    if not np.isfinite(values).all():
        raise Refusal("Held-out prediction is outside numerical support. Check the units.")
    return [_table(f"Held-out person means ({unit})", ["Person", "Tests", "Observed", "Predicted",
                   "Low 95%", "High 95%", "Negative log density", "Predictive CDF"], rows),
            _table("New persons, weighted equally", ["Persons", "Mean negative log density", "Coverage",
                   "Model MAE", "Training person mean MAE"],
                   [[len(rows), float(values[:,4].mean()),
                     float(np.mean((values[:,0]>=values[:,2]) & (values[:,0]<=values[:,3]))),
                     float(np.mean(abs(observed-centre))), float(np.mean(abs(observed-train_mean)))]])]


def check_log_grid(fit,r):
    w = fit["w"]
    for key,scale in (("tau",r.prior_between_sd),("sigma",r.prior_within_sd)):
        values = fit[key] / scale
        if w[(values >= 9.5) | (values <= .00011)].sum() > .001:
            raise Refusal("Posterior grid reaches the edge of the scale range. Recheck priors and units.")


def positive_predictions(fit, validation, r, unit):
    """Predict positive levels and person geometric means, conditional on the test count."""
    from scipy.special import logsumexp
    from scipy.stats import norm

    ref = r.log_ratio_reference
    weights, mu = fit["w"], fit["m"]
    def physical(x):
        value = float(np.exp(np.log(ref)+x))
        if not np.isfinite(value) or value <= 0:
            raise Refusal("Positive predictions exceed numerical range. Check the reference and log priors.")
        return value

    def quantiles(scale):
        return [physical(mixture(weights,mu,scale,norm.cdf,p)) for p in (.5,.025,.975)]

    rng = np.random.default_rng(r.seed+710001)
    prior = (rng.normal(r.prior_mean,r.prior_mean_sd,4000)
             + rng.normal(0,r.prior_between_sd,4000)*rng.normal(size=4000)
             + rng.normal(0,r.prior_within_sd,4000)*rng.normal(size=4000))
    latent = fit["v"]+fit["tau"]**2
    rows = [["Prior predictive test",*[physical(x) for x in np.quantile(prior,[.5,.025,.975])]],
            ["Posterior new person level",*quantiles(np.sqrt(latent))],
            ["Posterior predictive test",*quantiles(np.sqrt(latent+fit["sigma"]**2))]]
    tables = [_table(f"New person ({unit})",["Quantity","Median","Low 95%","High 95%"],rows)]
    if validation:
        values = []
        for person,count,observed,_,_,_,_,pit in validation[0]["rows"]:
            scale = np.sqrt(latent+fit["sigma"]**2/count)
            actual = physical(observed)
            score = float(np.log(actual)-logsumexp(np.log(weights)+norm.logpdf(observed,mu,scale)))
            values.append([person,count,actual,*quantiles(scale),score,pit])
        tables.append(_table(f"Held-out geometric means ({unit})",
            ["Person","Tests","Observed","Median","Low 95%","High 95%","Negative log density","Predictive CDF"],values))
    return tables


def _replicated_spread(n, r, draws=4000):
    """Sample SD under the actual repeat counts. Draw sufficient statistics in small blocks."""
    rng = np.random.default_rng(r.seed+120043)
    total = int(n.sum())
    values = []
    for start in range(0,draws,128):
        size = min(draws-start,128)
        tau = r.prior_between_sd*rng.normal(size=size)
        if r.shared_level_probability is not None:
            tau[rng.random(size)<r.shared_level_probability] = 0.
        sigma = r.prior_within_sd*rng.normal(size=size)
        # A common mean cancels. Sample means and within-person sums of squares
        # are independent conditional on the two SDs.
        means = rng.normal(size=(size,len(n))) * np.sqrt(tau[:,None]**2+sigma[:,None]**2/n)
        grand = (means*n).sum(axis=1)/total
        residual = sigma**2*rng.chisquare(total-len(n),size)
        ss = ((means-grand[:,None])**2*n).sum(axis=1) + residual
        values.append(np.sqrt(ss/(total-1)))
    return np.concatenate(values)


def _common_level(n, means, within, r, size):
    """One shared mean. Retain the same sufficient-statistic constants as hierarchy()."""
    from scipy.special import logsumexp

    count = n.sum()
    average = float(np.average(means, weights=n))
    ss = within + n @ ((means-average)**2)
    b = r.prior_within_sd
    sigma = np.geomspace(b*1e-4, b*10, size)
    variance = sigma**2 / count
    marginal = variance + r.prior_mean_sd**2
    log = (.5*np.log(n).sum() - count*np.log(sigma) - .5*ss/sigma**2
           - .5*np.log(marginal/variance) - .5*(average-r.prior_mean)**2/marginal
           - .5*(sigma/b)**2 + np.log(sigma))
    log[[0,-1]] -= np.log(2.)
    z = logsumexp(log)
    w = np.exp(log-z)
    if not np.isfinite(w).all() or w[(sigma < b*.00011) | (sigma > b*9.5)].sum() > .001:
        raise Refusal("The common-level posterior reaches the grid boundary. Check noise and units.")
    v = variance * r.prior_mean_sd**2 / marginal
    m = average + (r.prior_mean-average)*variance/marginal
    keep = w > w.max()*1e-12
    return dict(w=w[keep]/w[keep].sum(), m=m[keep], v=v[keep], sigma=sigma[keep],
                tau=np.zeros(keep.sum()), evidence=float(z + np.log(np.log(sigma[1]/sigma[0]))))


def pooling_comparison(n, means, within, r, fits, tick):
    from scipy.special import expit, logit

    shared = _common_level(n, means, within, r, 4001)
    delta = abs(shared["evidence"]-_common_level(n, means, within, r, 2001)["evidence"])
    rows = []
    for index, (scale, fit) in enumerate(fits):
        tick(.76+.04*index)
        prior = r.model_copy(update=dict(prior_between_sd=scale))
        check_log_grid(fit, prior)
        refined = hierarchy(n, means, within, r.prior_mean, r.prior_mean_sd, scale, r.prior_within_sd,
                            resolution=159)
        check_log_grid(refined, prior)
        error = delta + abs(refined["evidence"]-fit["evidence"])
        # The within-scale normalization cancels. Only the alternative includes tau.
        log_bf = shared["evidence"]-fit["evidence"] + np.log(scale*np.sqrt(np.pi/2))
        if not np.isfinite([log_bf,error]).all() or error > .002:
            raise Refusal("Marginal likelihoods are not resolved on both quadrature grids.")
        p = expit(logit(r.shared_level_probability)+log_bf)
        rows.append([float(scale),float(log_bf),r.shared_level_probability,float(p),float(error)])
    return shared, rows


def _model_average(shared, separate, probability):
    keys = ("m","v","sigma","tau")
    fit = {k:np.concatenate((shared[k],separate[k])) for k in keys}
    fit["w"] = np.concatenate((probability*shared["w"],(1-probability)*separate["w"]))
    active = fit["w"]>0
    return {k:v[active] for k,v in fit.items()}



def bayesian_persons(s, r, tick=lambda _:None, **_):
    from .analyse import _done

    y, who = s.number(r.outcome), s.person()
    flag = r.held_out_person_flag
    held = None
    if flag is not None:
        if flag in (who, y) or s.columns.get(flag, {}).get("type") != "integer":
            raise Refusal("Use a separate integer indicator for held-out persons.")
        used, lost = s.complete(y, who, flag)
        if lost or set(used[flag].to_list()) != {0,1}:
            raise Refusal("Use complete records with 0 for training and 1 for validation.")
        if used.select(who, flag).unique().height != used[who].n_unique():
            raise Refusal("Keep each person entirely in one partition.")
        held = used.filter(pl.col(flag)==1).select(pl.col(who).cast(pl.String), pl.col(y).cast(pl.Float64))
        if not 2 <= held[who].n_unique() <= 100:
            raise Refusal("Reserve between 2 and 100 whole persons for this predictive check.")
        used = used.filter(pl.col(flag)==0)
    else:
        used, lost = s.complete(y, who)
    data = used.select(pl.col(who).cast(pl.String), pl.col(y).cast(pl.Float64))
    if not data[y].is_finite().all() or (held is not None and not held[y].is_finite().all()):
        raise Refusal("The outcome must be finite.")
    ref = r.log_ratio_reference
    if ref is not None:
        if lost or not s.columns[y]["unit"] or any((f[y]<=0).any() for f in (data,held) if f is not None):
            raise Refusal("Log ratios need complete positive measurements and a reference in the outcome unit.")
        if max(abs(r.prior_mean),r.prior_mean_sd,r.prior_between_sd,r.prior_within_sd)>20:
            raise Refusal("Check log-scale priors. Use absolute log means and scales no larger than 20.")
        def transform(frame):
            return frame.with_columns((pl.col(y).log()-float(np.log(ref))).alias(y))
        data = transform(data)
        if held is not None:
            held = transform(held)
    names, n, mean, ss = _summary(data, who, y)
    k = len(n)
    if not 4 <= k <= 500:
        raise Refusal(f"Between 4 and 500 persons are needed; there are {k}.")
    if n.sum() - k < 4 or ss.sum() <= 0:
        raise Refusal("At least 4 repeated tests are needed to separate a person from the noise of one test.")
    priors = (r.prior_mean, r.prior_mean_sd, r.prior_between_sd, r.prior_within_sd)
    if r.shared_level_probability is not None and lost:
        raise Refusal("Model comparison requires complete measurements for every person.")
    fit = hierarchy(n, mean, ss.sum(), *priors)
    fits = [(r.prior_between_sd, fit)]
    w, unit = fit["w"], s.columns[y]["unit"] or "units"
    original_unit = unit
    if ref is not None:
        unit = f"log ratio to {ref:g} {original_unit}"
    check_log_grid(fit,r)
    group = [f"Group average ({unit})", float(w @ fit["m"]), *(mixture(w, fit["m"], np.sqrt(fit["v"]), stats.norm.cdf, q) for q in (.025, .975))]
    spreads = [[label, float(w @ fit[key]), _quantile(w, fit[key], .025), _quantile(w, fit[key], .975)]
               for label, key in ((f"SD between persons ({unit})", "tau"), (f"SD of one test ({unit})", "sigma"))]
    people = []
    for name, count, average in zip(names, n, mean):
        c, e = person_level(fit, count, average)
        people.append([name, int(count), float(average), float(w @ c), *(mixture(w, c, e, stats.norm.cdf, q) for q in (.025, .975))])
    new = np.sqrt(fit["v"] + fit["tau"] ** 2)
    ahead = [["Level of a new person", *(mixture(w, fit["m"], new, stats.norm.cdf, q) for q in (.025, .975))],
             ["One test of a new person", *(mixture(w, fit["m"], np.sqrt(new ** 2 + fit["sigma"] ** 2), stats.norm.cdf, q) for q in (.025, .975))]]

    # Replicated data from the fitted model, against features that the model does not fit by construction.
    rng, draws = np.random.Generator(np.random.PCG64(r.seed)), 1000
    pick = rng.choice(len(w), draws, p=w)
    owner = np.repeat(np.arange(k), n.astype(int))
    levels = _joint_levels(rng, fit, pick, n, mean)
    sheet = data.sort(who, y)[y].to_numpy()
    many = n >= 3

    def features(values, centre, sigma):
        z = (values - centre) / sigma
        out = [np.abs(z).max(), float(stats.skew(z))]
        if many.sum() >= 2:
            own = np.array([values[owner == i].std(ddof=1) for i in np.flatnonzero(many)])
            out.append(own.max() / max(own.min(), 1e-300))
        return out
    seen, made = [], []
    for i, g in enumerate(pick):
        if i%50==0:
            tick(.2+.5*i/draws)
        centre, sigma = levels[i][owner], fit["sigma"][g]
        seen.append(features(sheet, centre, sigma))
        made.append(features(rng.normal(centre, sigma), centre, sigma))
    share = (np.array(made) >= np.array(seen)).mean(0)
    replicated = [[label, float(v)] for label, v in zip(("Largest residual", "Skew of residuals", "Most against least variable person"), share)]
    prior_sd = _replicated_spread(n,r)
    observed = float(data[y].std())
    prior_share = float((prior_sd >= observed).mean())
    sensitive = []
    for label, factor in (("Half the prior spread between persons", .5), ("Twice the prior spread between persons", 2.)):
        other = hierarchy(n, mean, ss.sum(), r.prior_mean, r.prior_mean_sd, r.prior_between_sd * factor, r.prior_within_sd)
        check_log_grid(other,r.model_copy(update=dict(prior_between_sd=r.prior_between_sd*factor)))
        fits.append((r.prior_between_sd*factor, other))
        sensitive.append([label, float(other["w"] @ other["m"]), float(other["w"] @ other["tau"]), float(other["evidence"] - fit["evidence"] - np.log(factor))])
    cautions = ["Ranges are 95% posterior ranges. They depend on the priors you gave and on normal, independent errors."]
    if any(v < .01 or v > .99 for _, v in replicated):
        cautions.insert(0, "The data show a feature that this model rarely produces. Look at the model checks before using the ranges.")
    if prior_share < .01 or prior_share > .99:
        cautions.insert(0, "The observed spread is far from what your priors expect. Check the units and the priors.")
    if max(abs(row[2] / spreads[0][1] - 1) for row in sensitive) > .2:
        cautions.append("The spread between persons depends on its prior: halving or doubling the prior moves it by more than 20%.")
    comparison = []
    if r.shared_level_probability is not None:
        shared, results = pooling_comparison(n, mean, ss.sum(), r, fits, tick)
        comparison.append(_table("Shared level against person-specific levels",
            ["Between SD prior scale", "Log Bayes factor for shared level", "Prior probability shared",
             "Posterior probability shared", "Summed absolute grid changes"], results))
        cautions.append("The first row uses your prior. Remaining rows vary its scale. "
                        "Person estimates condition on heterogeneity. Model odds depend on both priors "
                        "and assume independent normal errors. They do not establish equivalence.")
        if held is not None:
            averaged = _model_average(shared, fit, results[0][3])
            for label, model in (("Shared level",shared), ("Model average",averaged)):
                for table in _new_people(model, held, who, y, float(mean.mean()), unit):
                    comparison.append(dict(table,title=label+" · "+table["title"]))
            cautions.append("Comparison scores are on the fitted scale. Each reserved person is scored "
                            "separately with training weights fixed.")
    validation = []
    if held is not None:
        validation = _new_people(fit, held, who, y, float(mean.mean()), unit)
        cautions.append("Only flag 0 was fitted. Flag 1 scores unseen person means given their test counts. "
                        "Prespecify the split. Scores share training data and do not establish future performance.")
    if ref is not None:
        tick(.9)
        validation += positive_predictions(fit,validation,r,original_unit)
        cautions.append("All fitted effects and priors are on the natural log ratio scale. "
                        "The last tables show positive medians and quantiles, not arithmetic means. "
                        "Prior predictive intervals use 4,000 independent simulations.")
    return _done(f"Persons differ with an SD of {spreads[0][1]:.3g} {unit}, 95% range {spreads[0][2]:.3g} to {spreads[0][3]:.3g}. One test varies by {spreads[1][1]:.3g} {unit}.",
                 [_table("Group and spread", ["Quantity", "Posterior mean", "Low 95%", "High 95%"], [group, *spreads]),
                  _table(f"Each person ({unit})", ["Person", "Tests", "Own average", "Estimate", "Low 95%", "High 95%"], people),
                  _table(f"Someone new ({unit})", ["Quantity", "Low 95%", "High 95%"], ahead),
                  _table("Other priors", ["Prior", "Group average", "SD between persons", "Log evidence against yours"], sensitive), *validation, *comparison],
                 lost, cautions, [dict(name="Share of model replications at least as extreme as the data", rows=replicated),
                                  dict(name="Simulation SE of each replication share (1,000 independent draws)",
                                       rows=[[label, float(np.sqrt(p*(1-p)/(draws-1)))] for label,p in replicated]),
                                  dict(name="Prior predictive SD for the observed repeat counts (4,000 draws)",
                                       rows=[["Observed",observed],["Median",float(np.median(prior_sd))],
                                             ["Lower 2.5%",float(np.quantile(prior_sd,.025))],
                                             ["Upper 97.5%",float(np.quantile(prior_sd,.975))],
                                             ["Share at least as large",prior_share]])],
                 persons=k, model_version="shared-level-comparison/1" if comparison else "lognormal-hierarchy-grid/1" if ref is not None else "normal-hierarchy-grid/1", replication_policy="joint-levels/3")


# missing outcomes --------------------------------------------------------------------------------------

def rubin(estimate, variance, complete_df):
    """Pooled estimate, its SE and degrees of freedom (Barnard and Rubin 1999)."""
    m, q, u, b = len(estimate), estimate.mean(), variance.mean(), estimate.var(ddof=1)
    total = u + (1 + 1 / m) * b
    lam = (1 + 1 / m) * b / total
    seen = (complete_df + 1) / (complete_df + 3) * complete_df * (1 - lam)
    df = seen if lam < 1e-12 else 1 / (lam ** 2 / (m - 1) + 1 / seen)
    return float(q), float(np.sqrt(total)), float(df), float(lam)


def missing_outcomes(s, r, tick=lambda f: None):
    from .analyse import _done

    y, by, who = s.number(r.outcome), s.category(r.by, 2), s.person()
    before = [s.number(c) for c in r.known_before]
    if len({y, by, who, *before}) < 3 + len(before):
        raise Refusal("Use each column once.")
    frame = s.frame.select(who, by, *before, y)
    used = frame.drop_nulls([who, by, *before]).sort(who)
    lost = len(frame) - len(used)
    if used[who].is_duplicated().any():
        raise Refusal("Give one row per person, also for persons whose outcome is missing.")
    group = used[by].cast(pl.String).to_numpy()
    levels = sorted(set(group))
    if len(levels) != 2 or r.shifted_group not in levels:
        raise Refusal("Two groups are needed, and the shifted group must be one of them.")
    value = used[y].cast(pl.Float64).to_numpy()
    here = np.isfinite(value)
    side = (group == levels[1]).astype(float)
    n, gaps = len(value), int((~here).sum())
    X = np.column_stack([np.ones(n), side, *((c := used[b].to_numpy().astype(float)) - c.mean() for b in before)])
    p = X.shape[1]
    if not np.isfinite(X).all() or np.linalg.matrix_rank(X[here]) < p:
        raise Refusal("The columns known before must be finite and carry different information.")
    if min((here & (side == g)).sum() for g in (0, 1)) < max(10, p + 5):
        raise Refusal(f"Each group needs at least {max(10, p + 5)} persons with an outcome.")
    moved = ~here & (group == r.shifted_group)
    if not moved.any():
        raise Refusal(f"Nobody in {r.shifted_group} has a missing outcome, so there is nothing to shift.")
    if gaps > .5 * n:
        raise Refusal("More than half of the outcomes are missing. The answer would come from the model, not from the data.")
    q, R = np.linalg.qr(X[here])
    coef = linalg.solve_triangular(R, q.T @ value[here])
    df = here.sum() - p
    rss = float(((value[here] - X[here] @ coef) ** 2).sum())
    if rss <= 1e-20 * max(1, float((value[here] ** 2).sum())):
        raise Refusal("The outcome does not vary around the model.")
    rng = np.random.Generator(np.random.PCG64(r.seed))
    sets = np.tile(np.where(here, value, 0.), (r.imputations, 1))
    for i in range(r.imputations):
        sigma = np.sqrt(rss / rng.chisquare(df))
        beta = coef + sigma * linalg.solve_triangular(R, rng.normal(size=p))
        sets[i, ~here] = X[~here] @ beta + rng.normal(0, sigma, gaps)
    pinv = np.linalg.pinv(X)
    unit_var = float((pinv[1] ** 2).sum())

    def pooled(shift):
        full = sets + shift * moved
        b = full @ pinv.T
        res = ((full - b @ X.T) ** 2).sum(1) / (n - p)
        est, se, v, lam = rubin(b[:, 1], res * unit_var, n - p)
        t = stats.t.ppf(.975, v)
        return est, est - t * se, est + t * se, float(2 * stats.t.sf(abs(est) / se, v)), lam
    rows = [[float(d), *pooled(d)[:4]] for d in np.linspace(0, r.largest_shift, 11)]
    base, share = rows[0], pooled(0)[4]

    def verdict(row):
        return 0 if row[2] <= 0 <= row[3] else np.sign(row[1])
    turned = next((i for i, row in enumerate(rows) if verdict(row) != verdict(base)), None)
    tip = None
    if turned is not None:
        low, high = rows[turned - 1][0], rows[turned][0]
        for _ in range(50):
            mid = (low + high) / 2
            low, high = (mid, high) if verdict([mid, *pooled(mid)]) == verdict(base) else (low, mid)
        tip = float(high)
        tick(1)
    unit = s.columns[y]["unit"] or "units"
    more = (f"The conclusion changes once the unseen values in {r.shifted_group} are {tip:.3g} {unit} away from what the model expects."
            if tip is not None else f"The conclusion stays the same up to a shift of {r.largest_shift:.3g} {unit}.")
    seen = [[str(v), int((group == v).sum()), int((~here & (group == v)).sum())] for v in levels]
    return _done(f"{levels[1]} minus {levels[0]}: {base[1]:.3g} {unit}, 95% interval {base[2]:.3g} to {base[3]:.3g}, if the missing values follow the observed pattern. {more}",
                 [_table(f"Difference for each assumed shift ({unit})", ["Shift of unseen values", "Difference", "Low 95%", "High 95%", "p"], rows),
                  _table("Who is missing", [by, "Persons", "Without an outcome"], seen)],
                 lost, ["The data cannot tell which shift is true. Judge whether the tipping shift is believable.",
                        "Imputation assumes a linear model with normal errors and one slope for both groups."],
                 [dict(name="Share of the uncertainty that comes from missing values", rows=[[share]])],
                 persons=n, tipping_shift=tip, model_version="mi-delta/1")


# spread of responses -----------------------------------------------------------------------------------

def response_spread(s, r, **_):
    from .analyse import _done, _normal_p

    y, by, who = s.number(r.change), s.category(r.by, 2), s.person()
    used, lost = s.complete(y, by, who)
    if used[who].is_duplicated().any():
        raise Refusal("Give one change per person.")
    group = used[by].cast(pl.String).to_numpy()
    levels = sorted(set(group))
    if len(levels) != 2 or r.without not in levels:
        raise Refusal("Two groups are needed, and one of them must be the group without the treatment.")
    treated = next(v for v in levels if v != r.without)
    value = used[y].to_numpy().astype(float)
    a, b = value[group == r.without], value[group == treated]
    if min(len(a), len(b)) < 10:
        raise Refusal(f"Each group needs at least 10 persons; there are {len(a)} and {len(b)}.")
    va, vb = a.var(ddof=1), b.var(ddof=1)
    if min(va, vb) <= 0:
        raise Refusal("The changes in a group do not vary.")

    def limits(v, n):
        return (n - 1) * v / stats.chi2.ppf(.975, n - 1), (n - 1) * v / stats.chi2.ppf(.025, n - 1)
    (la, ua), (lb, ub) = limits(va, len(a)), limits(vb, len(b))
    gap = vb - va
    low, high = gap - np.sqrt((vb - lb) ** 2 + (ua - va) ** 2), gap + np.sqrt((ub - vb) ** 2 + (va - la) ** 2)
    root = [float(np.sign(v) * np.sqrt(abs(v))) for v in (gap, low, high)]
    unit = s.columns[y]["unit"] or "units"
    if root[1] > 0:
        reading = f"Responses to {treated} truly vary between persons: SD {root[0]:.3g} {unit}, 95% interval {root[1]:.3g} to {root[2]:.3g}."
    elif root[2] < r.smallest:
        reading = f"Responses to {treated} vary by less than {r.smallest:.3g} {unit} between persons (upper limit {max(root[2], 0):.3g})."
    else:
        reading = f"Unclear whether persons respond differently to {treated}: SD {root[0]:.3g} {unit}, 95% interval {root[1]:.3g} to {root[2]:.3g}."
    normal = [_normal_p(a), _normal_p(b)]
    cautions = ["A negative value means the changes varied more without the treatment. It is kept, not set to zero.",
                "This is spread between persons in one period. It does not say who responds, and it needs groups formed by chance.",
                "A different error of measurement or attendance in one group looks the same as a varying response."]
    if any(p is not None and p < .05 for p in normal):
        cautions.insert(0, "The changes are not normally spread in a group. The interval for a spread relies on that, so it may be wrong here.")
    return _done(reading, [_table(f"Spread of the response ({unit})", ["SD of responses", "Low 95%", "High 95%", "Smallest that matters"], [[*root, r.smallest]]),
                           _table("Groups", [by, "Persons", "Mean change", "SD of change"], [[g, len(v), float(v.mean()), float(v.std(ddof=1))] for g, v in ((r.without, a), (treated, b))])],
                 lost, cautions, [dict(name="Normal spread in each group (Shapiro-Wilk p)", rows=[normal])], persons=len(value), model_version="sd-ir-mover/1")


def shifted(estimate, se, df, with_outcome, with_exposure):
    """Estimate and SE after also holding equal a hidden cause with these partial R² (Cinelli and Hazlett 2020). Moved towards zero and past it."""
    bias = se * np.sqrt(df * with_outcome * with_exposure / (1 - with_exposure))
    return estimate - np.sign(estimate) * bias, se * np.sqrt((1 - with_outcome) / (1 - with_exposure) * df / (df - 1))


def hidden_cause(s, r, **_):
    from .analyse import _done

    names = [s.number(c) for c in (r.outcome, r.exposure, *r.equal)]
    who = s.person()
    if len(set(names)) < len(names) or r.compare_with not in r.equal:
        raise Refusal("Use each column once, and compare with one of the causes held equal.")
    used, lost = s.complete(*names, who)
    if used[who].is_duplicated().any():
        raise Refusal("Give one row per person. Repeated rows would make the link look surer than it is.")
    D = used.select(names).to_numpy().astype(float)
    n, k = len(D), len(names)               # intercept, exposure and the causes
    df = n - k
    if df < 20 or not np.isfinite(D).all():
        raise Refusal(f"At least {k + 20} persons with every value are needed; there are {n}.")
    y, X = D[:, 0], np.column_stack([np.ones(n), D[:, 1:]])
    size = X.std(0)
    size[0] = 1
    if (size <= 0).any() or np.linalg.cond(X / size) > 1e6:
        raise Refusal("Every cause must vary, and none may repeat the others.")

    def fit(X, y):
        q = np.linalg.lstsq(X, y, rcond=None)[0]
        rss = float(((y - X @ q) ** 2).sum())
        return q, rss
    q, rss = fit(X, y)
    if rss <= 1e-20 * ((y - y.mean()) ** 2).sum():
        raise Refusal("The outcome is reproduced exactly, so there is no scatter to judge against.")
    se = float(np.sqrt(rss / df * np.linalg.inv(X.T @ X)[1, 1]))
    b = float(q[1])
    half, f = float(stats.t.ppf(.975, df)) * se, abs(b) / se / np.sqrt(df)

    def needed(f):
        return float(.5 * (np.sqrt(f ** 4 + 4 * f ** 2) - f ** 2)) if f > 0 else 0.
    f_edge = f - stats.t.ppf(.975, df - 1) / np.sqrt(df - 1)
    zero, unsure = needed(f), needed(f_edge)
    j = 2 + r.equal.index(r.compare_with)
    rest = np.delete(X, 1, 1)
    r2_d = 1 - fit(rest, D[:, 1])[1] / fit(np.delete(rest, j - 1, 1), D[:, 1])[1]             # partial R² of the measured cause with the exposure
    r2_y = 1 - rss / fit(np.delete(X, j, 1), y)[1]                                            # and with the outcome, exposure held equal
    rows = []
    for times in (1, 2, 3):
        d = times * r2_d / (1 - r2_d)
        link = times * r2_d ** 2 / ((1 - times * r2_d) * (1 - r2_d)) if times * r2_d < 1 else np.inf
        if d >= 1 or link >= 1:
            rows.append([times, None, None, None, None, None])
            continue
        o = min(1., ((np.sqrt(times) + np.sqrt(link)) / np.sqrt(1 - link)) ** 2 * r2_y / (1 - r2_y))
        moved, wide = shifted(b, se, df, o, d)
        edge = stats.t.ppf(.975, df - 1) * wide
        rows.append([times, 100 * d, 100 * o, float(moved), float(moved - edge), float(moved + edge)])
    unit = f"{s.columns[names[0]]['unit'] or 'units'} per {s.columns[names[1]]['unit'] or 'unit'}"
    clear = abs(b) > half
    turns = next((row[0] for row in rows if row[1] is None or (row[4] <= 0 <= row[5]) or row[3] * b <= 0), None)
    reading = (f"{b:.3g} {unit} of {r.exposure}, 95% interval {b - half:.3g} to {b + half:.3g}. " +
               (f"A hidden cause that explains {100 * unsure:.0f}% of what is left of both would make this unclear; {100 * zero:.0f}% would remove it." if clear else "The link is unclear even without a hidden cause."))
    cautions = ["Nothing in the data can show whether such a hidden cause exists. Only knowledge of the setting, or an experiment, can.",
                "The comparison uses a measured cause as a yardstick. It does not prove that hidden causes are weaker.",
                "It holds for a straight-line link with the listed causes held equal, and equal scatter for everybody."]
    if clear and turns:
        cautions.insert(0, f"A hidden cause {'as strong as' if turns == 1 else f'{turns} times as strong as'} {r.compare_with} could be enough to change this conclusion.")
    return _done(reading, [_table(f"Link with the measured causes held equal ({unit})", ["Estimate", "Low 95%", "High 95%", "Persons"], [[b, b - half, b + half, n]]),
                           _table("Strength a hidden cause needs", ["To make it unclear, %", "To remove it, %"], [[100 * unsure if clear else 0., 100 * zero]]),
                           _table(f"If a hidden cause were as strong as {r.compare_with}", ["Times as strong", "Of the exposure, %", "Of the outcome, %", "Estimate at worst", "Low 95%", "High 95%"], rows)],
                 lost, cautions, persons=n, model_version="ovb-robustness/1")


REQUESTS = Interrupted | BayesianPersons | MissingOutcomes | ResponseSpread | HiddenCause
METHODS = dict(interrupted=interrupted, bayesian_persons=bayesian_persons, missing_outcomes=missing_outcomes, response_spread=response_spread, hidden_cause=hidden_cause)
TITLES = dict(interrupted="One series before and after a change", bayesian_persons="Bayesian levels of persons",
              missing_outcomes="Missing outcomes, stress-tested", response_spread="Do responses really differ",
              hidden_cause="How strong must a hidden cause be")


def chain_quality(samples):
    """Split chains, rank normalization, folded R-hat and initial monotone paired autocorrelations."""
    values = np.asarray(samples, float)
    if values.shape != (4, 1200) or not np.isfinite(values).all():
        raise Refusal("Expected four complete chains of 1200 draws.")
    split = values.reshape(8, 600)

    def ranks(x):
        return stats.norm.ppf((stats.rankdata(x).reshape(x.shape)-.375)/(x.size+.25))

    def quality(x):
        n = x.shape[1]
        means = x.mean(1)
        within = x.var(1, ddof=1).mean()
        if within <= 0:
            raise Refusal("A posterior diagnostic has no within-chain variation.")
        pooled = (n-1)/n*within + means.var(ddof=1)
        fft = np.fft.rfft(x-means[:, None], n=2*n, axis=1)
        cov = np.fft.irfft(abs(fft)**2, n=2*n, axis=1)[:, :n].mean(0)/n
        rho = 1-(within-cov)/pooled
        rho[0] = 1.
        paired = np.minimum.accumulate(rho[::2]+rho[1::2])
        tau = max(1., 2*paired[paired > 0].sum()-1)
        return float(np.sqrt(pooled/within)), float(x.size/tau)

    rank, bulk = quality(ranks(split))
    folded = quality(ranks(abs(split-np.median(split))))[0]
    tail = min(quality((split <= q).astype(float))[1] for q in np.quantile(split, [.05, .95]))
    return max(rank, folded), bulk, tail, float(values.std(ddof=1)/np.sqrt(quality(split)[1]))


def growth_summary(out, proof, people, unit):
    from .advanced import report

    grid, paths, conditional = out["curve"], out["paths"], out["conditional"]
    design, penalty, projection = out["design"], out["penalty"], out["projection"]
    p = len(people)+6
    if (paths.shape != (4800, 41) or conditional.shape != (41,) or np.any(conditional <= 0)
            or out["ppc"].shape != (4800,) or out["accepted"].shape != (4,)
            or design.shape != (len(out["train"]), p) or penalty.shape != (p, p)
            or projection.shape != (41, p) or out["prediction"].shape != (len(people), 6)
            or proof["mgcv"] != "1.9.4" or np.any(out["accepted"] <= 0) or np.any(out["accepted"] > 1)):
        raise Refusal("The conditional growth worker returned an invalid sample or calibration.")
    if (not np.isfinite(paths).all() or not np.isfinite(grid).all() or np.any(np.diff(grid[:, 0]) <= 0)
            or np.any((out["ppc"] < 0) | (out["ppc"] > 1))
            or not np.array_equal(np.sort(out["prediction"][:, 0]), np.arange(len(people)))):
        raise Refusal("The conditional posterior has unresolved values or masked visits.")
    precision = design.T @ design + penalty
    if np.linalg.cond(precision) > 1e10:
        raise Refusal("The penalized growth precision is poorly conditioned.")
    reference = np.linalg.solve(precision, design.T @ out["train"])
    exact = projection @ reference
    sd = out["diagnostics"][1]*np.sqrt(np.diag(projection @ np.linalg.solve(precision, projection.T)))
    if (not np.allclose(exact, grid[:, 1], atol=1e-7, rtol=1e-8) or
            not np.allclose(sd, conditional, atol=1e-8, rtol=1e-6)):
        raise Refusal("Conditional Gaussian posterior disagrees with the independent precision solve.")
    quality, curve = [], []
    for j, time in enumerate(grid[:, 0].tolist()):
        x = paths[:, j]
        rhat, bulk, tail, mcse = chain_quality(x.reshape(4, 1200))
        error = float(abs(x.mean()-exact[j]))
        ratio = float(x.std(ddof=1)/sd[j])
        quality.append([time, rhat, bulk, tail, mcse, float(exact[j]), float(sd[j]), error, ratio])
        if rhat > 1.01 or min(bulk, tail) < 400 or error > 6*mcse or abs(ratio-1) > .15:
            raise Refusal(f"Posterior unresolved at day {time:g}. R-hat {rhat:.5g}, bulk ESS {bulk:.4g}, "
                          f"tail ESS {tail:.4g}, MCSE {mcse:.4g}, mean error {error:.4g}, SD ratio {ratio:.4g}.")
        curve.append([time, float(x.mean()), *np.quantile(x, [.025, .975]).tolist()])
    held = []
    for person, t, y, line, mu, se in out["prediction"].tolist():
        if person != int(person) or not 0 <= person < len(people) or se <= 0:
            raise Refusal("Invalid masked visit identity or prediction uncertainty.")
        held.append([str(people[int(person)]), t, y, mu, mu-1.95996398454*se, mu+1.95996398454*se, line])
    ours, baseline = [float(np.mean([abs(row[2]-row[k]) for row in held])) for k in (3, 6)]
    ppc = float(out["ppc"].mean())
    warnings = ["Conditional on fitted smoothing and variance parameters. Pointwise intervals omit hyperparameter uncertainty.",
                "One central visit per participant was masked. Interpolation does not validate forecasting.",
                "Independent t proposals with a common fitted starting point. HMC energy and divergences do not apply."]
    if ours >= baseline:
        warnings.insert(0, "The fitted model did not beat linear interpolation on the masked visits.")
    if not .025 <= ppc <= .975:
        warnings.insert(0, "Posterior residual discrepancy flags possible lack of fit.")
    chains = paths[:, 20].reshape(4, 1200)
    return report(f"Conditional shared growth over {len(people)} people. Masked error {ours:.4g} {unit}, linear interpolation {baseline:.4g} {unit}.",
                  [(f"Shared trajectory ({unit})", ["Day", "Mean", "Low 95%", "High 95%"], curve),
                   ("Chain diagnostics", ["Day", "R-hat", "Bulk ESS", "Tail ESS", "Mean MCSE", "Exact mean", "Exact SD", "Mean error", "SD ratio"], quality),
                   ("Masked visits", ["Person", "Day", "Observed", "Mean", "Low 95%", "High 95%", "Linear"], held),
                   ("Conditional fit", ["Residual discrepancy probability", "Mean absolute error", "Linear error", "Smooth EDF", "Residual SD", "Residual correlation", "Basis shift"], [[ppc, ours, baseline, *out["diagnostics"].tolist()]]),
                   ("Independent proposal acceptance", ["Chain", "Accepted fraction"], [[i+1, x] for i, x in enumerate(out["accepted"].tolist())]),
                   ("Midpoint chains, every tenth draw", ["Draw", "Chain 1", "Chain 2", "Chain 3", "Chain 4"], [[j+1, *chains[:, j].tolist()] for j in range(0, 1200, 10)])],
                  warnings, worker=proof, model_version="conditional-growth-mh/1")
