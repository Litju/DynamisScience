"""Scientific methods that run in Julia or R: what each may be given, what it must return, and its limits.

Everything outside this file asks for a method by name. A method that is not listed here cannot be run.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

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
    estimand: str
    units: str
    eligibility: str
    numbers: tuple[str, ...]
    arrays: tuple[str, ...]
    optional_arrays: tuple[str, ...] = ()


@dataclass(frozen=True)
class WorkerEnvelope:
    """Versioned description of the job actually sent through the existing transport."""
    schema: str
    method: str
    revision: str
    engine: str
    seed: int
    budget: Budget
    inputs: str
    script: str
    runtime_version: str


METHODS = {
    "state_space": Method("julia", "1.0.0", ("level_mean", "level_sd", "effect_mean", "effect_sd", "forecast_mean", "forecast_latent", "forecast_test", "test_sd", "drift_ratio",
                                             "no_drift", "grid", "log_posterior", "residual", "residual_lag1"), Budget(60, 1536), 5_000,
                          "Dense multivariate normal in Python; exact mixture quantiles in SciPy",
                          "Local level, covariate effects and future latent or observed outcomes",
                          "Outcome units, covariate coefficient units and supplied time units",
                          "At least 8 + 2 per covariate observations at increasing times, varying outcome and independent covariates",
                          (), ("time", "outcome", "ahead"), ("covariates", "covariates_ahead")),
    "panel": Method("julia", "1.0.0", ("theta", "log_posterior", "beta", "sigma", "own", "noise", "rhat", "effective"), Budget(240, 1536), 20_000,
                    "Dense multivariate normal in Python; known simulated truth",
                    "Shared and person-specific effects of recorded exposures and trends",
                    "Standardized outcome and scaled exposure units; supplied time units",
                    "Repeated tests grouped by person and time, with ordered exposure events and defined fading ranges",
                    ("draws", "warm", "thin", "span", "own_trend", "drift"),
                    ("outcome", "time", "person", "shared", "trend", "event_person", "event_term", "event_time", "event_amount", "usual", "begins", "fade_low", "fade_high", "scale", "own_response", "prior")),
    "joint": Method("julia", "1.0.0", ("tau", "walk", "pull", "own_cov", "scatter_cov", "beta", "own", "log_posterior", "rhat", "effective"), Budget(900, 1536), 3_000,
                    "Dense multivariate normal in Python; known simulated truth",
                    "Joint shared and person-specific exposure responses across outcomes",
                    "Standardized outcome and scaled exposure units; supplied time units",
                    "Repeated tests ordered by person, outcome and time, with aligned outcome days and exposure events",
                    ("draws", "warm", "thin", "span", "drift", "outcomes"),
                    ("outcome", "time", "person", "which", "day", "shared", "moderators", "pool", "event_person", "event_term", "event_time", "event_amount", "usual", "begins", "fade_low", "fade_high", "scale", "prior")),
    "growth_posterior": Method("r", "1.0.0", ("curve", "diagnostics", "mgcv", "design", "penalty", "train",
                              "projection", "accepted", "conditional", "paths", "prediction", "ppc"), Budget(90, 1536), 600,
                              "Conditional Gaussian precision and masked interpolation",
                              "Common time smooth conditional on REML scales", "Days and outcome units",
                              "8 to 30 participants, six visits and ten unmasked days",
                              (), ("outcome","time","group")),
    "growth": Method("r", "1.0.0", ("curve", "diagnostics", "mgcv"), Budget(90, 1536), 10000,
                     "Balanced synthetic polynomial trajectory with known mean",
                     "Shared smooth of time with participant random intercepts",
                     "Time in days and measurements in declared outcome units",
                     "8 to 100 participants, five visits each, ten distinct times with overlapping support",
                     (), ("outcome","time","group")),
    "mixed_model": Method("r", "1.0.1", ("estimate", "se", "df", "p", "low", "high", "group_cov", "residual_sd", "serial_phi", "group_effect", "fitted", "residual", "loglik",
                                         "r2_marginal", "singular"), Budget(120, 2048), 50_000,
                          "Closed-form balanced analysis of variance; statsmodels MixedLM",
                          "Fixed effects and group variation in a linear mixed model",
                          "Outcome units per design-column unit for coefficients; covariance in squared outcome units",
                          "At least 5 repeatedly measured groups, sufficient rows and full-rank design; unique group times for serial correlation",
                          ("random_slope", "serial"), ("outcome", "design", "group"), ("time",)),
}


def _inputs(name: str, m: Method, numbers: dict, arrays: dict) -> int:
    """Reject malformed control fields before a process can be launched."""
    if not isinstance(numbers, dict) or not isinstance(arrays, dict):
        raise Refusal("Method numbers and arrays must be named fields.")
    if any(not isinstance(key, str) for key in arrays):
        raise Refusal("Array field names must be text.")
    if set(numbers) != set(m.numbers):
        raise Refusal(f"{name} requires exactly these numbers: {', '.join(m.numbers) or 'none'}.")
    missing = set(m.arrays) - set(arrays)
    extra = set(arrays) - set(m.arrays) - set(m.optional_arrays)
    if missing or extra:
        raise Refusal(f"{name} has missing or unknown arrays: {', '.join(sorted(missing | extra))}.")
    for key, value in numbers.items():
        if not isinstance(value, (int, float, np.integer, np.floating)) or not np.isfinite(value):
            raise Refusal(f"{key} must be a finite number.")
    for key, value in arrays.items():
        try:
            a = np.asarray(value)
            dimensions = 2 if key in {"covariates", "covariates_ahead", "design", "shared", "moderators", "usual", "begins"} else 1
            valid = a.ndim == dimensions and np.issubdtype(a.dtype, np.number) and not np.iscomplexobj(a) and np.all(np.isfinite(a))
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise Refusal(f"{key} must have the expected numeric shape and no missing or infinite values.")
    if name == "state_space" and ("covariates" in arrays) != ("covariates_ahead" in arrays):
        raise Refusal("Supply both observed and forecast covariates.")
    if name == "state_space" and "covariates" in arrays:
        observed, forecast = np.shape(arrays["covariates"]), np.shape(arrays["covariates_ahead"])
        if observed[0] != len(arrays["outcome"]) or forecast != (len(arrays["ahead"]), observed[1]):
            raise Refusal("Covariates must match the observation and forecast times and have the same columns.")
    if name == "mixed_model" and any(numbers[k] not in (0, 1) for k in ("random_slope", "serial")):
        raise Refusal("Random slope and serial correlation must be true or false.")
    if name == "mixed_model" and numbers["random_slope"] and np.shape(arrays["design"])[1] < 2:
        raise Refusal("A random slope needs a second design column.")
    if name == "mixed_model" and bool(numbers["serial"]) != ("time" in arrays):
        raise Refusal("Supply time exactly when serial correlation is requested.")
    return len(arrays["outcome"])


def call(name: str, numbers: dict, arrays: dict, seed: int = 1, tick=lambda fraction: None, folder=None) -> tuple[dict, dict]:
    if not isinstance(name, str) or name not in METHODS:
        raise Refusal(f"There is no scientific worker method called {name!r}.")
    m = METHODS[name]
    rows = _inputs(name, m, numbers, arrays)
    if not isinstance(seed, (int, np.integer)) or isinstance(seed, bool) or not 0 <= seed <= 2**31:
        raise Refusal("The seed must be an integer between 0 and 2^31.")
    if m.engine == "r" and seed == 2**31:
        raise Refusal("R requires a seed smaller than 2^31.")
    if rows > m.rows:
        raise Refusal(f"This method takes at most {m.rows:,} observations; {rows:,} given.")
    if any(len(np.atleast_1d(arrays[k])) != rows for k in ("time", "design", "group", "covariates", "person", "shared", "which", "day", "moderators") if k in arrays):
        raise Refusal("Every column must have one value for each observation.")
    out, proof = engines.run(m.engine, name, numbers, arrays, outputs=m.outputs, seed=seed, budget=m.budget, tick=tick, folder=folder)
    envelope = WorkerEnvelope("scientific-worker@1", name, m.version, m.engine, int(seed), m.budget, proof["inputs"], proof["script"], proof["engine_version"])
    return out, proof | dict(version=m.version, envelope=asdict(envelope))


def state_space(time, outcome, ahead=(), covariates=None, covariates_ahead=None, **k) -> tuple[dict, dict]:
    arrays = dict(time=time, outcome=outcome, ahead=ahead)
    if covariates is not None:
        arrays |= dict(covariates=covariates, covariates_ahead=np.zeros((0, np.shape(covariates)[1])) if covariates_ahead is None else covariates_ahead)
    return call("state_space", {}, {n: np.asarray(v, float) for n, v in arrays.items()}, **k)


def mixed_model(outcome, design, group, time=None, random_slope=False, serial=False, **k) -> tuple[dict, dict]:
    arrays = dict(outcome=outcome, design=design, group=group) | (dict(time=time) if serial else {})
    return call("mixed_model", dict(random_slope=random_slope, serial=serial), {n: np.asarray(v, float) for n, v in arrays.items()}, **k)
