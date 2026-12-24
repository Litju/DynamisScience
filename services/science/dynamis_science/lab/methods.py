"""Scientific methods that run in Julia or R: what each may be given, what it must return, and its limits.

Everything outside this file asks for a method by name. A method that is not listed here cannot be run.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import engines
from .engines import Budget
from .response import Refusal


@dataclass(frozen=True)
class Method:
    engine: str
    version: str
    outputs: tuple[str, ...]
    budget: Budget
    rows: int           # most observations accepted
    reference: str      # what it was checked against


METHODS = {
    "state_space": Method("julia", "1.0.0", ("level_mean", "level_sd", "effect_mean", "effect_sd", "forecast_mean", "forecast_latent", "forecast_test", "test_sd", "drift_ratio",
                                             "no_drift", "grid", "log_posterior", "residual", "residual_lag1"), Budget(60, 1536), 5_000,
                          "Dense multivariate normal in Python; exact mixture quantiles in SciPy"),
    "panel": Method("julia", "1.0.0", ("theta", "log_posterior", "beta", "sigma", "own", "noise", "rhat", "effective"), Budget(240, 1536), 20_000,
                    "Dense multivariate normal in Python; known simulated truth"),
    "joint": Method("julia", "1.0.0", ("tau", "walk", "pull", "own_cov", "scatter_cov", "beta", "own", "log_posterior", "rhat", "effective"), Budget(900, 1536), 3_000,
                    "Dense multivariate normal in Python; known simulated truth"),
    "mixed_model": Method("r", "1.0.0", ("estimate", "se", "df", "p", "low", "high", "group_cov", "residual_sd", "serial_phi", "group_effect", "fitted", "residual", "loglik",
                                         "r2_marginal", "singular", "normality_p"), Budget(120, 2048), 50_000,
                          "Closed-form balanced analysis of variance; statsmodels MixedLM"),
}


def call(name: str, numbers: dict, arrays: dict, seed: int = 1, tick=lambda fraction: None, folder=None) -> tuple[dict, dict]:
    m = METHODS[name]
    rows = len(arrays["outcome"])
    if rows > m.rows:
        raise Refusal(f"This method takes at most {m.rows:,} observations; {rows:,} given.")
    if any(len(np.atleast_1d(arrays[k])) != rows for k in ("time", "design", "group", "covariates", "person", "shared", "which", "day", "moderators") if k in arrays):
        raise Refusal("Every column must have one value for each observation.")
    out, proof = engines.run(m.engine, name, numbers, arrays, outputs=m.outputs, seed=seed, budget=m.budget, tick=tick, folder=folder)
    return out, proof | dict(version=m.version)


def state_space(time, outcome, ahead=(), covariates=None, covariates_ahead=None, **k) -> tuple[dict, dict]:
    arrays = dict(time=time, outcome=outcome, ahead=ahead)
    if covariates is not None:
        arrays |= dict(covariates=covariates, covariates_ahead=np.zeros((0, np.shape(covariates)[1])) if covariates_ahead is None else covariates_ahead)
    return call("state_space", {}, {n: np.asarray(v, float) for n, v in arrays.items()}, **k)


def mixed_model(outcome, design, group, time=None, random_slope=False, serial=False, **k) -> tuple[dict, dict]:
    arrays = dict(outcome=outcome, design=design, group=group) | (dict(time=time) if serial else {})
    return call("mixed_model", dict(random_slope=random_slope, serial=serial), {n: np.asarray(v, float) for n, v in arrays.items()}, **k)
