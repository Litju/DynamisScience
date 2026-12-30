"""Analytic Gaussian conditioning with calibrated random slopes and irregular residuals."""
from math import log, pi, sqrt
from statistics import NormalDist

import numpy as np
from scipy.linalg import cholesky, solve_triangular
from scipy.special import gammaincc

from .response import Refusal

Z = NormalDist().inv_cdf(.975)


def fit(train, test, centre, spread, deviations, correlation, noise, decay):
    """Rows are (identity, day, reading, measurement SD). Test readings are for scoring only."""
    n = len(train)
    people, day, y, sd = map(np.asarray, zip(*(train+test)))
    x = np.column_stack((np.ones(len(day)), day))
    groups = people[:, None] == people[None, :]
    population = np.diag(np.square(spread))
    a, b = deviations
    individual = np.array([[a*a, correlation*a*b], [correlation*a*b, b*b]])
    residual = noise**2*np.exp(-abs(day[:, None]-day[None, :])/decay)*groups + np.diag(sd**2)
    shared = x @ population @ x.T
    prior = x @ centre
    innovation = y[:n]-prior[:n]
    predictions = []
    estimates = []
    tails = []
    for full in (True, False):
        error = residual + (x @ individual @ x.T)*groups if full else residual
        joint = error+shared
        try:
            root = cholesky(joint[:n, :n], lower=True)
            if np.linalg.cond(root) > 1e6:
                raise Refusal("Unstable covariance. Check the time origin, scales and calibration.")
            whitened = solve_triangular(root, innovation, lower=True)
            cross = solve_triangular(root, joint[:n, n:], lower=True)
            mean = prior[n:] + cross.T @ whitened
            variance = joint.diagonal()[n:] - np.sum(cross**2, axis=0)
            if np.any(variance <= 0):
                raise Refusal("Predictive variance is unresolved.")
            predictions.append((mean, variance))
            if not full:
                continue
            l = cholesky(error[:n, :n], lower=True)
            design = solve_triangular(l, x[:n], lower=True)
            observed = solve_triangular(l, innovation, lower=True)
            if np.linalg.cond(design) > 1e6:
                raise Refusal("Population slope is weakly identified.")
            q, _ = np.linalg.qr(design, mode="reduced")
            remainder = observed-q @ (q.T @ observed)
            tails = [float(gammaincc(n/2, whitened @ whitened/2)),
                     float(gammaincc((n-2)/2, remainder @ remainder/2))]
            for who in [None, *sorted(set(people[:n]))]:
                cov = population @ x[:n].T
                if who is not None:
                    cov += (individual @ x[:n].T)*(people[:n] == who)
                gain = solve_triangular(root, cov.T, lower=True)
                post = centre + gain.T @ whitened
                prior_var = population if who is None else population+individual
                post_var = prior_var-gain.T @ gain
                if min(post_var.diagonal()) <= 0:
                    raise Refusal("Coefficient uncertainty is unresolved.")
                width = Z*sqrt(post_var[1, 1])
                estimates.append(["Population" if who is None else "Person", "" if who is None else str(who),
                                  *map(float, post), sqrt(post_var[1, 1]), float(post[1]-width),
                                  float(post[1]+width), float(1-post_var[1, 1]/prior_var[1, 1])])
        except (ValueError, np.linalg.LinAlgError) as exc:
            raise Refusal("Check covariance and units. Gaussian conditioning failed.") from exc
    scores = []
    for i, (who, t, actual, _) in enumerate(test):
        row = ["returning" if who in people[:n] else "unseen", who, t, actual]
        for mean, variance in predictions:
            mu, v = float(mean[i]), float(variance[i])
            width = Z*sqrt(v)
            row.extend([mu, mu-width, mu+width, -.5*(log(2*pi*v)+(actual-mu)**2/v)])
        scores.append(row)
    if not all(np.isfinite(row[2:]).all() for row in estimates+scores) or not np.isfinite(tails).all():
        raise Refusal("Numerical range exceeded.")
    return estimates, scores, tails
