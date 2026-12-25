"""Squad model: athletes borrow strength from each other without becoming the same athlete.

    (a_i, g_i) / level_i  ~  N(m, diag(omega^2)),   m ~ N(0, 0.6^2),   omega ~ half-normal(0.3)

Every athlete was already fitted alone under a wide prior. Given that fit's time constants, drift and noise,
the two effects are Gaussian, so swapping the wide prior for the squad prior is a closed-form integral. Time
constants, drift and noise are averaged over nodes sampled from the single fit; the squad mean and spread are
integrated by adaptive importance sampling. Athletes are exchangeable: position and role are not inputs.
"""
from __future__ import annotations

import numpy as np

from . import simulate
from .response import Posterior, Refusal

VERSION = "pool@1.0.0"
MIN_ATHLETES, MIN_EFFECTIVE = 5, 300
MEAN_SD, SPREAD_SD, DF = 0.6, 0.3, 5


def gate(gains: list[float], errors: list[float]) -> dict:
    """Do unseen tests favour training across the squad? The same rule as for one athlete, summed over athletes."""
    total, error = float(np.sum(gains)), float(np.sqrt(np.sum(np.square(errors))))
    return dict(gain=total, gain_se=error, athletes=len(gains), supported=bool(total > 4 and total > 2 * error))


class Evidence:
    """What each athlete's tests say about their two effects, as Gaussian information per sampled node.

    ``Q`` (athlete, node, 3) holds the precision (11, 12, 22) and ``h`` (athlete, node, 2) the precision-weighted
    mean, both with the wide prior removed; ``base`` is the log normaliser under that wide prior.
    """
    def __init__(self, mean, cov, prior_sd):
        inverse = np.linalg.inv(cov)
        self.h = np.einsum("...jk,...k->...j", inverse, mean)
        self.Q = np.stack([inverse[..., 0, 0] - prior_sd**-2, inverse[..., 0, 1], inverse[..., 1, 1] - prior_sd**-2], axis=-1)
        self.base = -2 * np.log(prior_sd) + 0.5 * np.linalg.slogdet(cov)[1] + 0.5 * np.einsum("...j,...j->...", self.h, mean)

    def update(self, m, omega):
        """(athlete, node, point) log ratio of marginal likelihoods, and the effects' posterior mean and precision."""
        p = omega**-2.0
        a, b, c = self.Q[..., 0, None] + p[:, 0], self.Q[..., 1, None], self.Q[..., 2, None] + p[:, 1]
        r0, r1 = self.h[..., 0, None] + p[:, 0] * m[:, 0], self.h[..., 1, None] + p[:, 1] * m[:, 1]
        det = a * c - b * b
        mean0, mean1 = (c * r0 - b * r1) / det, (a * r1 - b * r0) / det
        log = np.sum(-np.log(omega) - 0.5 * m**2 * p, axis=1) - 0.5 * np.log(det) + 0.5 * (r0 * mean0 + r1 * mean1) - self.base[..., None]
        return log, mean0, mean1, a, b, c, det


def fit(evidence: Evidence, count: int, seed: int, points: int = 2000, tick=lambda f: None) -> dict:
    """Joint draws of the squad mean and spread, and of each athlete's node and effects."""
    athletes = len(evidence.h)
    if athletes < MIN_ATHLETES:
        raise Refusal(f"A squad model needs at least {MIN_ATHLETES} athletes with a model of the same outcome; {athletes} given.")
    rng = np.random.default_rng([seed, 7])

    def target(at):
        m, omega = at[:, :2], np.exp(at[:, 2:])
        out = -0.5 * np.sum((m / MEAN_SD) ** 2 + (omega / SPREAD_SD) ** 2, axis=1) + at[:, 2:].sum(axis=1)
        for k in range(0, len(at), 50):
            log = evidence.update(m[k:k + 50], omega[k:k + 50])[0]
            top = log.max(axis=1, keepdims=True)
            out[k:k + 50] += (top[:, 0] + np.log(np.mean(np.exp(log - top), axis=1))).sum(axis=0)
        return out

    # adaptive importance sampling: rounds move a Student-t proposal onto the posterior; the last one is kept
    centre, spread, effective = np.array([0.0, 0.0, np.log(0.1), np.log(0.1)]), np.diag([0.2, 0.2, 0.7, 0.7]) ** 2, 0.0
    for step, size in enumerate((points // 4, points // 4, points // 2, points, points, points)):
        if step > 3 and effective > points / 4:
            break
        tick(step / 8)
        z = rng.standard_normal((size, 4)) / np.sqrt(rng.chisquare(DF, size) / DF)[:, None]
        at = centre + z @ np.linalg.cholesky(spread).T
        logw = target(at) + 0.5 * (DF + 4) * np.log1p(np.sum(z**2, axis=1) / DF)
        weight = np.exp(logw - logw.max())
        weight /= weight.sum()
        effective = 1 / np.sum(weight**2)
        flat = weight if effective > 50 else weight**0.3 / np.sum(weight**0.3)      # a poor early round adapts cautiously
        centre = flat @ at
        spread = (flat[:, None] * (at - centre)).T @ (at - centre) * 1.3 + 1e-6 * np.eye(4)
    pick = rng.permutation(np.searchsorted(np.cumsum(weight), (np.arange(count) + rng.random()) / count).clip(max=points - 1))  # systematic resampling
    m, omega = at[pick, :2], np.exp(at[pick, 2:])
    node, theta, who = np.empty((athletes, count), int), np.empty((athletes, count, 2)), np.arange(athletes)[:, None]
    for k in range(0, count, 50):
        log, mean0, mean1, a, b, c, det = evidence.update(m[k:k + 50], omega[k:k + 50])
        total = np.cumsum(np.exp(log - log.max(axis=1, keepdims=True)), axis=1)
        chosen = (total < rng.random((athletes, 1, total.shape[2])) * total[:, -1:]).sum(axis=1)
        here = who, chosen, np.arange(total.shape[2])[None]
        z0, z1 = rng.standard_normal((2, *chosen.shape))
        first = np.sqrt(c / det)[here] * z0                                            # sd of effect 1, then effect 2 given effect 1
        theta[:, k:k + 50, 0] = mean0[here] + first
        theta[:, k:k + 50, 1] = mean1[here] - (np.broadcast_to(b, det.shape) / c)[here] * first + z1 / np.sqrt(np.broadcast_to(c, det.shape)[here])
        node[:, k:k + 50] = chosen
    return dict(mean=m, omega=omega, node=node, theta=theta, effective=float(effective))


def join(posteriors: list[Posterior], levels: np.ndarray, count: int, seed: int, nodes: int = 400, tick=lambda f: None) -> tuple[dict, list[simulate.Draws]]:
    """Squad model from single-athlete posteriors; returns the squad draws and complete draws for each athlete."""
    picked, sigma, mean, cov, prior = [], [], [], [], []
    for i, (p, level) in enumerate(zip(posteriors, levels)):
        rng = np.random.default_rng([seed, 8, i])
        k = np.searchsorted(np.cumsum(p.weight), (np.arange(nodes) + rng.random()) / nodes).clip(max=len(p.weight) - 1)
        s = np.sqrt(p.rate[k] / rng.gamma(p.shape, size=nodes))
        picked.append(k)
        sigma.append(s)
        mean.append(p.mean[k][:, 1:] / level)
        cov.append(np.linalg.inv(p.prec[k])[:, 1:, 1:] * (s / level)[:, None, None] ** 2)
        prior.append(p.priors.effect_fraction * s / (p.priors.noise_cv * float(np.mean(p.series.y))))
    found = fit(Evidence(np.array(mean), np.array(cov), np.array(prior)), count, seed, tick=tick)
    out = []
    for i, p in enumerate(posteriors):
        k, s = picked[i][found["node"][i]], sigma[i][found["node"][i]]
        out.append(simulate.draw(p, count, seed + 7919 * (i + 1), known=(k, s, found["theta"][i] * levels[i])))
        tick(0.9 + 0.1 * i / len(posteriors))
    return found, out
