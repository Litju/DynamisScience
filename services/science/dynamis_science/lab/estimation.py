"""Regression with values known to different precision, values missing at random, an unknown moment of change, and a check for hidden causes."""
from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field
from scipy import linalg, optimize, stats

from .inference import RHO, series_fit
from .response import Refusal
from .sheets import Ref
from .squad import Request


class Weighted(Request):
    """Regression where each value comes with its own standard error. Precise values count more; the scatter the errors do not explain is estimated."""
    method: Literal["weighted"] = "weighted"
    outcome: Ref
    standard_error: Ref
    terms: Annotated[list[Ref], Field(min_length=1, max_length=10)]


class Imputed(Request):
    """Regression with missing numbers filled in many times (multiple imputation). Right only if what is missing depends on the columns used here. Optionally state a positive shift in outcome units to check both directions of departure for missing outcomes, holding predictor imputations fixed."""
    method: Literal["imputed"] = "imputed"
    outcome: Ref
    terms: Annotated[list[Ref], Field(min_length=1, max_length=8)]
    also_known: Annotated[list[Ref], Field(max_length=5)] = []       # helps to fill in, is not a term
    outcome_shift: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    copies: int = Field(default=50, ge=20, le=200)
    seed: int = Field(default=1, ge=0, le=2147483647)


class ChangePoint(Request):
    """Test one unknown level change, or opt into exact Bayesian partitions with 2–4 possible changes. Set the Gaussian level prior and independently known IID noise SD in outcome units. Bayesian forecasts hold the last level fixed. Draws, seed and trend apply to the single-change test only."""
    method: Literal["change_point"] = "change_point"
    outcome: Ref
    time: Ref
    steady_trend: bool = False
    bayesian_partitions: bool = Field(default=False, strict=True)
    maximum_changes: int = Field(default=2, ge=2, le=4)
    minimum_segment: int = Field(default=8, ge=5, le=100)
    held_out_tail: int = Field(default=5, ge=1, le=50)
    level_prior_mean: float | None = None
    level_prior_sd: float | None = Field(default=None, gt=0)
    known_noise_sd: float | None = Field(default=None, gt=0)
    iid_noise_reviewed: bool = Field(default=False, strict=True)
    draws: int = Field(default=1999, ge=999, le=9999)
    seed: int = Field(default=1, ge=0, le=2147483647)


class NegativeControl(Request):
    """Repeat an adjusted comparison on an outcome the exposure cannot change. An effect there points to a hidden difference between persons."""
    method: Literal["negative_control"] = "negative_control"
    outcome: Ref
    control_outcome: Ref
    exposure: Ref
    equal: Annotated[list[Ref], Field(max_length=9)] = []
    control_cannot_be_affected: bool = False
    same_hidden_bias: bool = False                                    # allows the corrected estimate


def _table(title, head, rows):
    return dict(title=title, head=head, rows=rows)


def _once(s, used):
    if used[s.subject].is_duplicated().any():
        raise Refusal("Give one row per person. Several rows of one person are not independent; summarise them first.")


def _ranked(X, y, names):
    n, p = X.shape
    if n < max(20, 5 * p):
        raise Refusal(f"{p} coefficients need at least {max(20, 5 * p)} persons; there are {n}.")
    if not np.isfinite(X).all() or not np.isfinite(y).all():
        raise Refusal("Every number must be finite.")
    if np.linalg.matrix_rank(X / np.maximum(np.abs(X).max(0), 1e-300)) < p:
        raise Refusal("Some terms say the same thing, so their effects cannot be told apart. Leave one out.")


def weighted(s, r, **_):
    from .analyse import NOT_CAUSAL, _done, _effect, _fair, _terms, design

    _terms(s, r)
    if r.standard_error in (r.outcome, s.subject, *r.terms):
        raise Refusal("The standard error must be its own column.")
    if s.columns[r.outcome]["unit"] != s.columns[s.number(r.standard_error)]["unit"]:
        raise Refusal("The standard error must have the unit of the outcome.")
    used, lost = s.complete(r.outcome, s.subject, r.standard_error, *r.terms)
    _once(s, used)
    y, se = (used[c].to_numpy().astype(float) for c in (r.outcome, r.standard_error))
    if (se <= 0).any():
        raise Refusal("Every standard error must be above zero.")
    X, names, _places = design(s, used, r.terms, False)
    _ranked(X, y, names)
    n, p = X.shape

    def fit(tau2):
        h = 1 / np.sqrt(se ** 2 + tau2)
        q, R = np.linalg.qr(X * h[:, None])
        b = linalg.solve_triangular(R, q.T @ (y * h))
        return b, float((((y - X @ b) * h) ** 2).sum()), (linalg.solve_triangular(R, np.eye(p)) ** 2).sum(1)
    top = 1000 * (y.var(ddof=1) + (se ** 2).max())
    tau2 = 0. if fit(0.)[1] <= n - p else float(optimize.brentq(lambda v: fit(v)[1] - (n - p), 0, top, xtol=1e-14 * top, rtol=1e-14))
    b, rss, inverse = fit(tau2)
    e = np.sqrt(inverse * max(1., rss / (n - p)))            # never narrower than the stated errors allow
    q = stats.t.ppf(.975, n - p)
    rows = [[k, float(v), float(v - q * w), float(v + q * w), float(2 * stats.t.sf(abs(v / w), n - p))] for k, v, w in zip(names, b, e)]
    plain = np.linalg.lstsq(X, y, rcond=None)[0]
    weight = 1 / (se ** 2 + tau2)
    weight /= weight.sum()
    heavy = float(np.sort(weight)[-max(1, n // 10):].sum())
    cautions = [NOT_CAUSAL, "The stated standard errors are taken as right and as unrelated between persons.", *_fair(s, used, r.terms)]
    if heavy > .5:
        cautions.insert(0, f"The most precise tenth of the persons carries {100 * heavy:.0f}% of the weight. Check those rows first.")
    return _done(_effect(s, r.outcome, rows[1]),
                 [_table(f"Effect on {s.label(r.outcome)}", ["Effect", "Estimate", "Low 95%", "High 95%", "p"], rows[1:] + rows[:1]),
                  _table("With and without weights", ["Effect", "Weighted", "All persons equal"], [[k, float(v), float(w)] for k, v, w in list(zip(names, b, plain))[1:]]),
                  _table("Scatter the standard errors do not explain", ["SD", "Share of weight in the most precise tenth, %"], [[float(tau2 ** .5), 100 * heavy]])],
                 lost, cautions, persons=n, degrees_of_freedom=n - p, model_version="meta-regression-pm-hk/1")


def _pooled(fits, names, n):
    B, V = (np.array(v) for v in zip(*fits))
    m, df0 = len(fits), n - len(names)
    b, inside, between = B.mean(0), V.mean(0), B.var(0, ddof=1)
    total = inside + (1 + 1 / m) * between
    if not np.isfinite(total).all() or (total <= 0).any() or (inside <= 0).any():
        raise Refusal("Cannot estimate residual uncertainty for these columns.")
    lam = (1 + 1 / m) * between / total
    old, seen = (m - 1) / np.maximum(lam, 1e-12) ** 2, (df0 + 1) / (df0 + 3) * df0 * (1 - lam)
    df = 1 / (1 / old + 1 / seen)                                      # Barnard and Rubin 1999
    e, q = np.sqrt(total), stats.t.ppf(.975, df)
    rows = [[k, float(v), float(v - a * w), float(v + a * w), float(2 * stats.t.sf(abs(v / w), d)), float(100 * f)] for k, v, w, a, d, f in zip(names, b, e, q, df, lam)]
    return rows, b, lam


def imputed(s, r, tick=lambda f: None):
    from statsmodels.imputation.bayes_mi import BayesGaussMI

    from .analyse import NOT_CAUSAL, _done, _effect, _terms, design

    _terms(s, r)
    if len({r.outcome, s.subject, *r.terms, *r.also_known}) < 2 + len(r.terms) + len(r.also_known):
        raise Refusal("Use each column once.")
    columns = [r.outcome, *r.terms, *r.also_known]
    if gone := [c for c in columns if c not in s.columns]:
        raise Refusal(f"There is no column {gone[0]!r}.")
    numbers = [c for c in columns if s.columns[c]["type"] in ("number", "integer")]
    others = [c for c in columns if c not in numbers]
    used = s.frame.select(s.subject, *columns).drop_nulls([s.subject, *others])
    used = used.filter(~pl.all_horizontal(pl.col(c).is_null() for c in numbers))
    lost = len(s.frame) - len(used)
    _once(s, used)
    holes = {c: used[c].null_count() for c in numbers}
    if not sum(holes.values()):
        raise Refusal("No number is missing, so there is nothing to fill in. Use an ordinary regression.")
    if worst := [c for c in numbers if holes[c] > .5 * len(used)]:
        raise Refusal(f"More than half of {worst[0]} is missing. Filling in would mostly return the assumptions.")
    Z = used.select(pl.col(numbers).cast(pl.Float64)).to_numpy()
    if not np.isfinite(Z[~np.isnan(Z)]).all():
        raise Refusal("Every number must be finite.")
    centre, size = np.nanmean(Z, 0), np.nanstd(Z, 0, ddof=1)
    if (size == 0).any():
        raise Refusal(f"{numbers[int(size.argmin())]} does not vary.")
    dummies = [(used[c].cast(pl.String) == v).to_numpy().astype(float) for c in others for v in used[c].cast(pl.String).unique().sort().to_list()[1:]]
    W = np.column_stack([(Z - centre) / size, *((d - d.mean()) / d.std(ddof=1) for d in dummies)])

    def regress(Zs):
        full = used.with_columns(pl.Series(c, v) for c, v in zip(numbers, Zs.T))
        X, names, _places = design(s, full, r.terms, False)
        y = full[r.outcome].to_numpy().astype(float)
        _ranked(X, y, names)
        n, p = X.shape
        b, *_rest = np.linalg.lstsq(X, y, rcond=None)
        inv = np.linalg.inv(X.T @ X)
        res = y - X @ b
        h = np.einsum("ij,jk,ik->i", X, inv, X)
        if np.any(h >= 1 - 1e-10):
            raise Refusal("An individual row determines a coefficient. HC3 uncertainty is undefined.")
        V = inv @ (X.T * (res / (1 - h)) ** 2) @ X @ inv         # HC3
        return names, b, np.diag(V), n - p
    complete = ~np.isnan(Z).any(1)
    if complete.sum() < 20:
        raise Refusal(f"Only {int(complete.sum())} persons are complete; 20 are needed.")
    names, *_first = regress(np.where(np.isnan(Z), centre, Z))
    fill = BayesGaussMI(W.copy(), rng=np.random.Generator(np.random.PCG64(r.seed)))
    # statsmodels 0.15 codes missing patterns by a sum that can be equal for two different ones; group them exactly instead.
    kinds, which = np.unique(fill.mask, axis=0, return_inverse=True)
    fill.patterns = [np.flatnonzero(which.ravel() == k) for k, row in enumerate(kinds) if row.any()]
    radius = r.outcome_shift
    if radius is not None and (not holes[r.outcome] or not s.columns[r.outcome]["unit"]):
        raise Refusal("Sensitivity requires missing outcomes and a stated outcome unit.")
    shifted = {-1: [], 1: []} if radius is not None else {}
    fits = []
    try:
        for i in range(200 + 20 * r.copies):
            fill.update()
            if i >= 200 and (i - 200) % 20 == 19:
                completed = np.where(np.isnan(Z), fill._data[:, :len(numbers)] * size + centre, Z)
                fits.append(regress(completed)[1:3])
                for sign, draws in shifted.items():
                    scenario = completed.copy()
                    scenario[np.isnan(Z[:, 0]), 0] += sign * radius
                    draws.append(regress(scenario)[1:3])
                tick(len(fits) / r.copies)
    except np.linalg.LinAlgError as error:
        raise Refusal("The columns are almost copies of each other, so nothing can be filled in. Leave one out.") from error
    m, n = r.copies, len(used)
    rows, b, lam = _pooled(fits, names, n)
    sensitivity = []
    if shifted:
        for delta, draws in ((-radius, shifted[-1]), (0., fits), (radius, shifted[1])):
            effects = rows if not delta else _pooled(draws, names, n)[0]
            sensitivity.extend([[delta, *row[:4]] for row in effects[1:]])
    part = used.filter(pl.Series(complete))
    Xc, nc, _places = design(s, part, r.terms, False)
    whole = dict(zip(nc, np.linalg.lstsq(Xc, part[r.outcome].to_numpy().astype(float), rcond=None)[0]))
    cautions = [NOT_CAUSAL, "This is right only if whether a value is missing depends on the columns used here, and not on the missing value itself. The data cannot show that. Try the method for missing outcomes with a stated shift as well.",
                "Numbers are filled in from a bell-shaped model with straight-line links. The filled-in values are never kept as measurements."]
    extra = []
    if sensitivity:
        extra.append(_table(f"Missing outcome shifts in {s.label(r.outcome)}",
                            ["Shift", "Effect", "Estimate", "Low 95%", "High 95%"], sensitivity))
        cautions.insert(0, "Only missing outcomes shift. Imputed predictors stay fixed. Each interval conditions on a stated shift. The data cannot identify that shift.")
    if lam[1:].max() > .5:
        cautions.insert(0, "More than half of the uncertainty of an effect comes from the missing values. Treat it as weakly known.")
    return _done(_effect(s, r.outcome, rows[1]),
                 [_table(f"Effect on {s.label(r.outcome)}", ["Effect", "Estimate", "Low 95%", "High 95%", "p", "Uncertainty from missing values, %"], rows[1:]),
                  _table("Against complete persons only", ["Effect", "Filled in", f"Only the {int(complete.sum())} complete persons"], [[k, float(v), float(whole[k]) if k in whole else None] for k, v in list(zip(names, b))[1:]]),
                  _table("Missing values", ["Column", "Missing", "Share, %"], [[c, holes[c], 100 * holes[c] / n] for c in numbers])] + extra,
                 lost, cautions, [dict(name="Copies and seed", rows=[[m, r.seed]])], persons=n, model_version="gaussian-mi-delta/1" if sensitivity else "gaussian-mi-barnard-rubin/1")


def _gain(Y, base, step, steps):
    """For every series (column) and every moment: how much a change there improves the best AR(1) fit, and its integrated weight."""
    n, gaps, T = len(Y), np.diff(steps), step.shape[1]
    null, best, logs = np.full(Y.shape[1], -np.inf), np.full((T, Y.shape[1]), -np.inf), []
    for rho in RHO[15:-5:5]:                                          # -0.8 to 0.9
        keep, link = np.sqrt(1 - rho ** (2 * gaps))[:, None], (np.sign(rho) ** gaps * np.abs(rho) ** gaps)[:, None]
        white = lambda A: np.vstack([A[:1], (A[1:] - link * A[:-1]) / keep])          # noqa: E731
        q, R = np.linalg.qr(white(base))
        e, z = white(Y), white(step)
        e, z = e - q @ (q.T @ e), z - q @ (q.T @ z)
        rss, zz = (e ** 2).sum(0), (z ** 2).sum(0)
        down = np.maximum(rss - (z.T @ e) ** 2 / zz[:, None], 1e-300)
        jac = -np.log(keep).sum()
        null = np.maximum(null, jac - n / 2 * np.log(rss))
        best = np.maximum(best, jac - n / 2 * np.log(down))
        p = base.shape[1] + 1
        logs.append(jac - np.log(np.abs(np.diag(R))).sum() - .5 * np.log(zz)[:, None] - (n - p) / 2 * np.log(down))
    logs = np.array(logs)
    m = logs.max((0, 1))
    return best.max(0) - null, np.exp(logs - m).sum(0)


def _partitions(t, y, r, tick):
    from math import comb, log
    from scipy.special import logsumexp
    from .analyse import _done

    mu, sigma = r.level_prior_mean, r.known_noise_sd
    if r.steady_trend or not r.iid_noise_reviewed or None in (mu, sigma, r.level_prior_sd):
        raise Refusal("Specify level priors and reviewed independent Gaussian noise without a trend.")
    n, m, k = len(y)-r.held_out_tail, r.minimum_segment, r.maximum_changes
    if n < m*(k+1):
        raise Refusal("Too few training observations for the requested number and length of segments.")
    if not np.isfinite(np.diff(t)).all() or not np.allclose(np.diff(t), t[1]-t[0], rtol=1e-8, atol=0):
        raise Refusal("Use a complete equally spaced series for Bayesian partitions.")
    z = (y-mu)/sigma
    scale = r.level_prior_sd/sigma
    if not 1e-5 <= scale <= 1e5 or not np.isfinite(z).all() or np.max(abs(z)) > 1e4:
        raise Refusal("Check prior and noise scales against the measurements.")
    # Marginal log density of every [i,j), relative to a common zero-mean likelihood.
    length = np.arange(n+1)[None,:] - np.arange(n+1)[:,None]
    sums = np.r_[0., np.cumsum(z[:n])]
    total = sums[None,:] - sums[:,None]
    size = length.clip(min=0)
    variance = 1/(size+scale**-2)
    segment = .5*(total**2*variance-np.log1p(size*scale**2))
    segment[length<m] = -np.inf
    prefix = np.full((k+2,n+1), -np.inf)
    suffix = prefix.copy()
    prefix[0,0] = suffix[0,n] = 0
    for j in range(1,k+2):
        prefix[j] = logsumexp(prefix[j-1,:,None]+segment, axis=0)
        suffix[j] = logsumexp(segment+suffix[j-1,None,:], axis=1)
        tick(.6*j/(k+1))
    prior = np.array([-log(comb(n-(j+1)*m+j, j)) for j in range(k+1)])
    logmass = prefix[1:,n]+prior
    norm = logsumexp(logmass)
    counts = np.exp(logmass-norm)
    boundary = np.zeros(n+1)
    for changes in range(1,k+1):
        for left in range(1,changes+1):
            boundary += np.exp(prefix[left]+suffix[changes+1-left]+prior[changes]-norm)
    if not np.isclose(counts.sum(), 1) or not np.isclose(boundary.sum(), counts @ np.arange(k+1)):
        raise Refusal("Unresolved posterior partition probabilities.")
    # Marginalize over the start of the last segment, without fitting to future values.
    weights = logsumexp(prefix[:k+1]+prior[:,None],axis=0)+segment[:,n]-norm
    mean = total[:,n]*variance[:,n]
    sd = np.sqrt(1+variance[:,n])
    future = []
    for j in range(n,len(y)):
        scores = stats.norm.logpdf(z[j],mean,sd)-log(sigma)
        future.append([float(t[j]), float(logsumexp(weights+scores)), float(scores[0]), float(y[j])])
    tick(1.)
    return _done("Posterior change counts and locations, averaged over all eligible partitions.",
                 [_table("Change count", ["Changes", "Probability"], [[i,float(p)] for i,p in enumerate(counts)]),
                  _table("Boundary before observation", ["Time", "Probability"],
                         [[float(t[i]),float(boundary[i])] for i in range(1,n)]),
                  _table("Held-out log predictive density", ["Time", "Partition average", "No changes", "Observed"], future)],
                 0, ["Equal prior weight per count, uniform eligible locations within count.",
                     "Marginal boundaries are dependent. Independent Gaussian noise and fixed prior scales are assumed.",
                     "Each future score assumes continuation of the final level without updating. No causal interpretation."],
                 model_version="gaussian-partitions/1")


def change_point(s, r, tick=lambda f: None):
    from .analyse import _done

    s.number(r.outcome), s.number(r.time)
    if r.outcome == r.time:
        raise Refusal("Choose different columns for the outcome and time.")
    used, lost = s.complete(r.outcome, r.time, *([s.subject] if s.subject else []))
    if s.subject and used[s.subject].n_unique() > 1:
        raise Refusal("This method follows one person or one group. Filter the sheet to one first.")
    used = used.sort(r.time)
    t, y = (used[c].to_numpy().astype(float) for c in (r.time, r.outcome))
    if not (np.isfinite(t).all() and np.isfinite(y).all()):
        raise Refusal("Time and outcome must be finite.")
    if (np.diff(t) <= 0).any():
        raise Refusal("Every time may appear once.")
    n = len(t)
    if not 30 <= n <= 500:
        raise Refusal(f"Give 30 to 500 values; there are {n}.")
    if r.bayesian_partitions:
        if lost or not s.columns[r.outcome].get("unit") or not s.columns[r.time].get("unit"):
            raise Refusal("Use complete measurements with outcome and clock units.")
        return _partitions(t, y, r, tick)
    if r.iid_noise_reviewed or any(v is not None for v in (r.level_prior_mean,r.level_prior_sd,r.known_noise_sd)):
        raise Refusal("Enable Bayesian partitions to use priors and known noise.")
    steps = (t - t[0]) / np.diff(t).min()
    if np.abs(steps - np.round(steps)).max() > 1e-6:
        raise Refusal("Times must lie on one regular grid. Gaps are fine.")
    steps = np.round(steps)
    base = np.column_stack([np.ones(n), (t - t.mean()) / np.ptp(t)]) if r.steady_trend else np.ones((n, 1))
    edge = max(5, int(np.ceil(.1 * n)))
    at = np.arange(edge, n - edge + 1)                                # index of the first value after the change
    step = (np.arange(n)[:, None] >= at).astype(float)
    if ((y - base @ np.linalg.lstsq(base, y, rcond=None)[0]) ** 2).sum() <= 1e-20 * max(1, (y ** 2).sum()):
        raise Refusal("The values do not vary around the line, so there is no error to judge against.")
    found, weight = _gain(y[:, None], base, step, steps)
    # Series without a change, with a link between neighbours drawn from what this series allows.
    rng, w = np.random.Generator(np.random.PCG64(r.seed)), series_fit(base, y, steps)[0]
    rho, noise, gaps = rng.choice(RHO, r.draws, p=w), rng.normal(size=(n, r.draws)), np.diff(steps)
    for i in range(1, n):
        g = np.sign(rho) ** gaps[i - 1] * np.abs(rho) ** gaps[i - 1]
        noise[i] = g * noise[i - 1] + np.sqrt(1 - g * g) * noise[i]
    chance = []
    for k in range(0, r.draws, 250):
        chance.append(_gain(noise[:, k:k + 250], base, step, steps)[0])
        tick(min(1, (k + 250) / r.draws))
    p = float((1 + (np.concatenate(chance) >= found[0] * (1 - 1e-12)).sum()) / (r.draws + 1))
    weight = weight[:, 0] / weight.sum()
    order = np.argsort(-weight, kind="stable")
    inside = np.sort(order[:int(np.searchsorted(np.cumsum(weight[order]), .95)) + 1])
    best, unit, clock = int(at[order[0]]), s.columns[r.outcome]["unit"] or "units", s.columns[r.time]["unit"] or ""
    X = np.column_stack([base, np.arange(n) >= best])
    wb, beta, _scale = series_fit(X, y, steps)
    b = wb @ beta
    sure = p < .05
    cautions = ["At most one change of level is looked for. A slow drift or two changes can look like one.",
                "A change found here has no known cause."]
    tables = [_table("Is there a change", ["Test over all moments, p", "Moments tried"], [[p, len(at)]])]
    if sure:
        tables += [_table("When", ["First value after the change", "Earliest, 95% set", "Latest, 95% set", "Moments in the set"], [[float(t[best]), float(t[at[inside[0]]]), float(t[at[inside[-1]]]), len(inside)]]),
                   _table(f"Size at that moment ({unit})", ["Change"], [[float(b[-1])]])]
        cautions.append("The size has no range: it was picked where it looked largest, so it tends to be too big. Judge it on new data, with the moment fixed beforehand.")
    tables.append(_table("Series", [r.time, r.outcome, *(["Fitted level", "Weight of a change here"] if sure else [])],
                         [[float(a), float(v), *([float(f), float(weight[i - edge]) if edge <= i <= n - edge else 0.] if sure else [])] for i, (a, v, f) in enumerate(zip(t, y, X @ b))]))
    if (w[RHO > .8]).sum() > .2:
        cautions.insert(0, "Neighbouring values may be strongly linked, so the series can wander this far by itself. A change is then hard to prove.")
    reading = (f"The level changed by about {b[-1]:.3g} {unit} at {t[best]:.6g} {clock}, most likely between {t[at[inside[0]]]:.6g} and {t[at[inside[-1]]]:.6g} (p {p:.3g})." if sure else
               f"No change of level can be shown (p {p:.3g}). That does not prove there was none.")
    return _done(reading, tables, lost, cautions, [dict(name="Draws and seed", rows=[[r.draws, r.seed]])], values=n, model_version="sup-ar1-one-change/1")


def negative_control(s, r, **_):
    import statsmodels.api as sm

    from .analyse import _done, _fair, _fmt, design

    who, terms = s.person(), [r.exposure, *r.equal]
    if not r.control_cannot_be_affected:
        raise Refusal("Confirm that the exposure cannot change the control outcome. Without that this check says nothing.")
    s.number(r.outcome), s.number(r.control_outcome)
    if gone := [c for c in terms if c not in s.columns]:
        raise Refusal(f"There is no column {gone[0]!r}.")
    if len({who, r.outcome, r.control_outcome, *terms}) < 3 + len(terms):
        raise Refusal("Use each column once.")
    used, lost = s.complete(who, r.outcome, r.control_outcome, *terms)
    _once(s, used)
    X, names, places = design(s, used, terms, False)
    if len(places[r.exposure]) != 1:
        raise Refusal("The exposure must be a number or have exactly two levels.")
    y, c = (used[k].to_numpy().astype(float) for k in (r.outcome, r.control_outcome))
    _ranked(X, y, names), _ranked(X, c, names)
    if np.ptp(y) == 0 or np.ptp(c) == 0:
        raise Refusal("Both outcomes must vary.")
    j = places[r.exposure][0]

    def effect(v):
        fit = sm.OLS(v, X).fit(cov_type="HC3", use_t=True)
        return [float(fit.params[j]), *(float(q) for q in fit.conf_int()[j]), float(fit.pvalues[j])]
    main, control = effect(y), effect(c)
    units = [s.columns[k]["unit"] or "" for k in (r.outcome, r.control_outcome)]
    rows = [[f"{r.outcome} ({units[0]})", *main, main[0] / float(y.std(ddof=1))], [f"{r.control_outcome}, control ({units[1]})", *control, control[0] / float(c.std(ddof=1))]]
    tables = [_table(f"Effect of {names[j]}", ["Outcome", "Estimate", "Low 95%", "High 95%", "p", "In SD of the outcome"], rows)]
    seen = control[1] > 0 or control[2] < 0
    cautions = ["A control only finds hidden causes that also act on the control outcome.",
                *_fair(s, used, terms)]
    if r.same_hidden_bias:
        if units[0] != units[1] or not units[0]:
            raise Refusal("A corrected estimate needs both outcomes in the same stated unit.")
        fixed = effect(y - c)
        tables.append(_table(f"Corrected, if hidden causes shift both outcomes equally ({units[0]})", ["Estimate", "Low 95%", "High 95%", "p"], [fixed]))
        cautions.append("The corrected estimate stands on your statement that hidden causes shift both outcomes by the same amount. The data cannot show it.")
    if seen:
        reading = f"The exposure also goes with the control outcome ({_fmt(control[0])} {units[1]}), which it cannot change. Something hidden differs between persons, so do not read the main effect as caused."
    else:
        reading = f"The control outcome shows no clear effect ({_fmt(control[1])} to {_fmt(control[2])} {units[1]}). That is reassuring, but it does not prove that nothing is hidden."
        cautions.insert(0, "No clear effect is not the same as no effect. Look at how wide the control's range is.")
    return _done(reading, tables, lost, cautions, persons=len(used), model_version="negative-control-hc3/1")


REQUESTS = Weighted | Imputed | ChangePoint | NegativeControl
METHODS = dict(weighted=weighted, imputed=imputed, change_point=change_point, negative_control=negative_control)
TITLES = dict(weighted="Regression with known errors", imputed="Regression with missing values", change_point="Find an unknown moment of change", negative_control="Check for hidden causes with a control outcome")
