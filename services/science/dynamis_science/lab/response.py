"""Bayesian training-response model for one athlete and one outcome.

    y_i = mu + a F(t_i) + g G(t_i) + D(t_i) + e_i

F and G are exponentially weighted averages (time constants tau1 > tau2, days) of the *relative
departure of daily dose from the athlete's habitual dose*. D is a Brownian level drift with
variance ``lam * sigma^2`` per day and e_i is session-to-session noise with variance sigma^2.
``g`` is expected to be negative (fatigue) but is not forced to be.

Given (tau1, tau2, lam) the model is linear with a normal-inverse-gamma prior, so coefficients and
noise integrate out in closed form. The remaining three parameters are integrated on a fixed grid.
There is no MCMC: the posterior is deterministic, and its only approximation is the grid spacing.

A dose given on day s affects days t > s; same-day training never explains a same-day test.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np
from scipy.special import gammaln, logsumexp, stdtr
from scipy.linalg import cholesky, solve_triangular

VERSION = "response@1.0.0"
MIN_OBSERVATIONS = 12
MIN_TRAINING = 8  # observations before the first held-out forecast

FAMILIES = {
    "fitness_fatigue": "Two-component training response",
    "fitness_only": "One-component training response",
    "level": "Drifting level, no training input",
    "trend": "Drifting level with linear trend, no training input",
}
LOAD_FREE = ("level", "trend")
TREND_DAYS = 90.0  # the trend coefficient is the change over this many days


class Refusal(ValueError):
    """The requested computation has no defensible answer with these inputs."""


class Limit(Refusal):
    """Outside what the record supports; the person may still ask to see it, marked exploratory."""


@dataclass(frozen=True)
class Priors:
    tau1_median: float = 40.0   # days
    tau2_median: float = 9.0
    tau_log_sd: float = 0.5
    # Prior SD of a and g as a fraction of the outcome level. Deliberately wide: 0.15 pulled the slow effect to zero
    # and left 95% contrast intervals covering the truth in as few as 45% of simulated athletes (docs/lab/qualification).
    effect_fraction: float = 0.60
    level_fraction: float = 0.30
    noise_cv: float = 0.05           # prior guess of session-to-session CV
    noise_df: float = 4.0
    lambdas: tuple[float, ...] = (0.0, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1)
    n_tau1: int = 17
    n_tau2: int = 13


def component(dose: np.ndarray, tau: np.ndarray, state: np.ndarray | float = 0.0) -> np.ndarray:
    """Exponentially weighted mean of past dose. ``out[t]`` uses dose[0..t-1]; shape (len+1, *tau).

    ``dose`` may carry trailing axes that broadcast with tau (one dose path per draw).
    The weights sum to one, so a constant dose c converges to c.
    """
    decay = np.exp(-1.0 / np.asarray(tau, float))
    gain = 1.0 - decay
    current = np.broadcast_to(np.asarray(state, float), np.broadcast_shapes(np.shape(state), decay.shape)).copy()
    out = np.empty((len(dose) + 1, *np.broadcast_shapes(current.shape, np.shape(dose)[1:])))
    out[0] = current
    for day, value in enumerate(dose):
        current = decay * current + gain * value
        out[day + 1] = current
    return out


@dataclass(frozen=True)
class Series:
    """Daily relative dose from day 0, and observations at whole days >= 0."""
    dose: np.ndarray
    day: np.ndarray
    y: np.ndarray

    def __post_init__(self):
        if not (np.all(np.isfinite(self.dose)) and np.all(np.isfinite(self.y))):
            raise Refusal("Dose and outcome must be finite; resolve missing exposures first.")
        if len(self.day) != len(self.y) or np.any(np.diff(self.day) <= 0):
            raise Refusal("Observations must be one value per test day, in date order.")
        if len(self.day) and (self.day[0] < 0 or self.day[-1] > len(self.dose)):
            raise Refusal("A test lies outside the recorded exposure window.")

    def head(self, n: int) -> "Series":
        return Series(self.dose, self.day[:n], self.y[:n])


def _grid(family: str, p: Priors):
    def axis(median, count):
        z = np.linspace(-2.5, 2.5, count)
        return median * np.exp(p.tau_log_sd * z), -0.5 * z**2
    lam = np.asarray(p.lambdas)
    if family in LOAD_FREE:
        return np.full(len(lam), np.nan), np.full(len(lam), np.nan), lam, np.full(len(lam), -np.log(len(lam)))
    t1, w1 = axis(p.tau1_median, p.n_tau1)
    t2, w2 = axis(p.tau2_median, p.n_tau2)
    if family == "fitness_only":
        a, l = np.meshgrid(np.arange(len(t1)), np.arange(len(lam)), indexing="ij")
        tau1, tau2, logw = t1[a], np.full(a.shape, np.nan), w1[a]
    else:
        a, b, l = np.meshgrid(np.arange(len(t1)), np.arange(len(t2)), np.arange(len(lam)), indexing="ij")
        tau1, tau2, logw = t1[a], t2[b], w1[a] + w2[b]
    tau1, tau2, lam, logw = (x.ravel() for x in (tau1, tau2, lam[l], logw))
    if family == "fitness_fatigue":
        keep = tau2 < 0.7 * tau1  # nearly equal time constants make the two components one component
        tau1, tau2, lam, logw = tau1[keep], tau2[keep], lam[keep], logw[keep]
    return tau1, tau2, lam, logw - logsumexp(logw)


@dataclass(frozen=True)
class Posterior:
    family: str
    priors: Priors
    series: Series
    tau1: np.ndarray
    tau2: np.ndarray
    lam: np.ndarray
    log_prior: np.ndarray
    log_ml: np.ndarray        # per node
    mean: np.ndarray          # (node, p)
    prec: np.ndarray          # (node, p, p)
    shape: float
    rate: np.ndarray

    @cached_property
    def weight(self) -> np.ndarray:
        joint = self.log_prior + self.log_ml
        return np.exp(joint - logsumexp(joint))

    @property
    def log_evidence(self) -> float:
        return float(logsumexp(self.log_prior + self.log_ml))

    def design(self, days: np.ndarray, dose: np.ndarray | None = None) -> np.ndarray:
        """(node, day, p) design; ``dose`` extends or replaces the recorded dose."""
        return _design(self.family, self.series.dose if dose is None else dose, days, self.tau1, self.tau2)

    def predict(self, days, dose=None) -> "Mixture":
        """Marginal posterior-predictive distribution of a new observation on each day."""
        days = np.atleast_1d(np.asarray(days, int))
        s, base = self.series, self.series.day[0]
        t, new = (s.day - base).astype(float), (days - base).astype(float)
        X, Xn = self.design(s.day), self.design(days, dose)
        loc, scale = np.empty((len(days), len(self.lam))), np.empty((len(days), len(self.lam)))
        for value in np.unique(self.lam):
            at = np.flatnonzero(self.lam == value)
            chol = _noise_cholesky(t, value)
            cross = value * np.minimum(t[:, None], new[None, :])          # (n, m)
            solved = solve_triangular(chol, cross, lower=True)
            back = solve_triangular(chol.T, solved, lower=False)           # V^-1 k
            residual = s.y[None] - np.einsum("knp,kp->kn", X[at], self.mean[at])
            q = Xn[at] - np.einsum("knp,nm->kmp", X[at], back)
            spread = np.einsum("kmp,kpm->km", q, np.linalg.solve(self.prec[at], q.transpose(0, 2, 1)))
            loc[:, at] = (np.einsum("kmp,kp->km", Xn[at], self.mean[at]) + residual @ back).T
            variance = 1 + value * new - np.sum(solved**2, axis=0) + spread
            scale[:, at] = np.sqrt(self.rate[at, None] / self.shape * variance).T
        keep = self.weight > 1e-9 * self.weight.max()  # discards < 1e-5 of the total mass
        return Mixture(self.weight[keep] / self.weight[keep].sum(), loc[:, keep], scale[:, keep], 2 * self.shape)


@dataclass(frozen=True)
class Mixture:
    """Finite mixture of Student-t distributions, one row per predicted day."""
    weight: np.ndarray
    loc: np.ndarray
    scale: np.ndarray
    df: float

    @property
    def mean(self) -> np.ndarray:
        return self.loc @ self.weight

    def cdf(self, y) -> np.ndarray:
        y = np.asarray(y, float).reshape(-1, 1)
        return stdtr(self.df, (y - self.loc) / self.scale) @ self.weight

    def logpdf(self, y) -> np.ndarray:
        z = (np.asarray(y, float).reshape(-1, 1) - self.loc) / self.scale
        v = self.df
        log_t = (gammaln((v + 1) / 2) - gammaln(v / 2) - 0.5 * np.log(v * np.pi) - np.log(self.scale)
                 - (v + 1) / 2 * np.log1p(z**2 / v))
        return logsumexp(log_t, b=self.weight, axis=1)

    def quantile(self, q: float) -> np.ndarray:
        """Bisection on the mixture CDF; monotone, so it cannot miss."""
        low = (self.loc - 60 * self.scale).min(axis=1)
        high = (self.loc + 60 * self.scale).max(axis=1)
        for _ in range(80):
            mid = (low + high) / 2
            below = self.cdf(mid) < q
            low, high = np.where(below, mid, low), np.where(below, high, mid)
        return (low + high) / 2


def _noise_cholesky(t: np.ndarray, lam: float) -> np.ndarray:
    return cholesky(np.eye(len(t)) + lam * np.minimum(t[:, None], t[None, :]), lower=True)


def _design(family, dose, days, tau1, tau2) -> np.ndarray:
    ones = np.ones((len(tau1), len(days)))
    if family == "level":
        return ones[..., None]
    if family == "trend":
        return np.stack([ones, ones * (np.asarray(days, float) / TREND_DAYS)], axis=-1)
    def pick(tau):
        unique, inverse = np.unique(tau, return_inverse=True)
        return component(dose, unique)[days].T[inverse]
    columns = [ones, pick(tau1)]
    if family == "fitness_fatigue":
        columns.append(pick(tau2))
    return np.stack(columns, axis=-1)


def fit(series: Series, family: str = "fitness_fatigue", priors: Priors = Priors()) -> Posterior:
    if family not in FAMILIES:
        raise Refusal(f"Unknown model family {family!r}.")
    if len(series.y) < 3:
        raise Refusal("At least three observations are needed to fit any model.")
    tau1, tau2, lam, log_prior = _grid(family, priors)
    X = _design(family, series.dose, series.day, tau1, tau2)
    level = float(np.mean(series.y))
    if level <= 0:
        raise Refusal("Priors are scaled to the outcome level, which must be positive.")
    noise = priors.noise_cv * level
    p = X.shape[-1]
    sd = np.array([priors.level_fraction] + [priors.effect_fraction] * (p - 1)) * level
    prior_prec = np.diag((noise / sd) ** 2)
    prior_mean = np.zeros(p)
    prior_mean[0] = level
    a0, b0 = priors.noise_df / 2, priors.noise_df / 2 * noise**2
    n, y, t = len(series.y), series.y, (series.day - series.day[0]).astype(float)
    shape = a0 + n / 2
    k = len(tau1)
    mean, prec, rate, log_ml = np.empty((k, p)), np.empty((k, p, p)), np.empty(k), np.empty(k)
    for value in np.unique(lam):
        at = np.flatnonzero(lam == value)
        chol = _noise_cholesky(t, value)
        yw = solve_triangular(chol, y, lower=True)
        inverse = solve_triangular(chol, np.eye(n), lower=True)
        Xw = inverse @ X[at]
        L = prior_prec + Xw.transpose(0, 2, 1) @ Xw
        rhs = prior_prec @ prior_mean + Xw.transpose(0, 2, 1) @ yw
        m = np.linalg.solve(L, rhs[..., None])[..., 0]
        quad = yw @ yw + prior_mean @ prior_prec @ prior_mean - np.einsum("kp,kp->k", m, rhs)
        r = b0 + 0.5 * quad
        log_ml[at] = (-n / 2 * np.log(2 * np.pi) - np.log(np.diag(chol)).sum()
                      + 0.5 * (np.linalg.slogdet(prior_prec)[1] - np.linalg.slogdet(L)[1])
                      + a0 * np.log(b0) - shape * np.log(r) + gammaln(shape) - gammaln(a0))
        mean[at], prec[at], rate[at] = m, L, r
    return Posterior(family, priors, series, tau1, tau2, lam, log_prior, log_ml, mean, prec, shape, rate)


def validate(series: Series, families=tuple(FAMILIES), priors: Priors = Priors(), start: int = MIN_TRAINING,
             steps: int | None = None, tick=lambda fraction: None) -> dict:
    """Rolling-origin forecasts: refit on every prefix, then score only later observations.

    Forecasts condition on the dose actually performed up to the forecast day. ``steps`` limits how
    many tests ahead are scored; ``tick`` reports progress and may raise to cancel.
    """
    n = len(series.y)
    if n < start + 2:
        raise Refusal(f"Held-out validation needs at least {start + 2} test days; {n} recorded.")
    out = {}
    for index, family in enumerate(families):
        rows = []
        for origin in range(start, n):
            tick((index + (origin - start) / (n - start)) / len(families))
            model = fit(series.head(origin), family, priors)
            ahead = series.day[origin:][:steps]
            forecast = model.predict(ahead)
            later = series.y[origin:][:steps]
            score, pit, mean = forecast.logpdf(later), forecast.cdf(later), forecast.mean
            rows += [dict(origin_day=int(series.day[origin - 1]), day=int(d), lead_days=int(d - series.day[origin - 1]),
                          step=j + 1, observed=float(later[j]), mean=float(mean[j]), log_score=float(score[j]), pit=float(pit[j]))
                     for j, d in enumerate(ahead)]
        first = [r for r in rows if r["step"] == 1]
        out[family] = dict(
            forecasts=rows,
            elpd=float(sum(r["log_score"] for r in first)),
            mae=float(np.mean([abs(r["observed"] - r["mean"]) for r in first])),
            coverage80=float(np.mean([0.1 <= r["pit"] <= 0.9 for r in first])),
            count=len(first))
    last = series.y[start - 1:-1]
    out["last_value"] = dict(mae=float(np.mean(np.abs(series.y[start:] - last))), count=n - start)
    return out


MIN_ORIGINS = 5
LEAD_BINS = ((1, 7), (8, 14), (15, 28), (29, 42), (43, 56), (57, 84))


def lead_table(validation: dict, family: str) -> list[dict]:
    """Forecast error and 80% interval coverage by days ahead. Forecasts in a row share origins, so they are not independent."""
    out = []
    for low, high in LEAD_BINS:
        rows = [r for r in validation[family]["forecasts"] if low <= r["lead_days"] <= high]
        if rows:
            furthest = {}
            for r in rows:
                furthest[r["origin_day"]] = max(furthest.get(r["origin_day"], 0), r["lead_days"])
            out.append(dict(from_day=low, to_day=high, forecasts=len(rows), origins=len(furthest),
                            longest=sorted(furthest.values())[-min(MIN_ORIGINS, len(furthest))],
                            mae=float(np.mean([abs(r["observed"] - r["mean"]) for r in rows])),
                            coverage80=float(np.mean([0.1 <= r["pit"] <= 0.9 for r in rows]))))
    return out


def validated_horizon(leads: list[dict]) -> int:
    """Longest lead reached by five origins, in an unbroken run of bins whose 80% intervals cover at least 60%."""
    horizon, last = 0, None
    for row in leads:
        if (last and row["from_day"] != last + 1) or row["origins"] < MIN_ORIGINS or row["coverage80"] < 0.6:
            break
        horizon, last = row["longest"], row["to_day"]
    return horizon


def support(validation: dict, family: str) -> dict:
    """Does held-out evidence favour the training input over the best model without it?

    Threshold: summed log-score gain > 4 and > 2 standard errors. ``qualification`` records how
    often this rule is wrong on simulated athletes.
    """
    baseline = max(LOAD_FREE, key=lambda f: validation[f]["elpd"])
    def scores(name):
        return np.array([r["log_score"] for r in validation[name]["forecasts"] if r["step"] == 1])
    gain = scores(family) - scores(baseline)
    total, error = float(gain.sum()), float(np.sqrt(len(gain)) * gain.std(ddof=1))
    supported = total > 4 and total > 2 * error
    return dict(baseline=baseline, gain=total, gain_se=error, forecasts=len(gain), supported=bool(supported),
                mae=validation[family]["mae"], baseline_mae=validation[baseline]["mae"],
                last_value_mae=validation["last_value"]["mae"], coverage80=validation[family]["coverage80"])
