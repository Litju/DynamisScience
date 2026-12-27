"""Exploratory providers. Explicit opt-in catalogue preserves V1 method references."""
from math import fsum, isfinite, log, pi
from statistics import NormalDist

from .registry import REGISTRY, Method, Registry, SCHEMA_VERSION


def finite(x):
    return type(x) in (int, float) and -1e12 <= x <= 1e12 and isfinite(x)


def synthesis(studies, *, heterogeneity=0.0):
    """Independent Gaussian estimates, known sampling variances and fixed tau.
    The interval for a new true effect excludes future measurement error.
    """
    if not 2 <= len(studies) <= 4096 or not finite(heterogeneity) or heterogeneity < 0:
        raise ValueError("Supply independent estimates and a nonnegative prespecified tau.")
    seen, values, weights = set(), [], []
    for group, y, se in studies:
        if not isinstance(group, str) or not group.strip() or group.strip() in seen:
            raise ValueError("One estimate per independent study is required.")
        if not finite(y) or not finite(se) or se < 1e-12:
            raise ValueError("Finite estimates and positive standard errors are required.")
        seen.add(group.strip())
        values.append(y)
        weights.append(1 / (se**2 + heterogeneity**2))
    total = fsum(weights)
    mean = fsum(w * y for w, y in zip(weights, values)) / total
    z = NormalDist().inv_cdf(.975)
    radius = z / total**.5
    prediction = z * (1 / total + heterogeneity**2)**.5
    return dict(estimate=mean, se=total**-.5, interval=[mean-radius, mean+radius],
                true_effect95=[mean-prediction, mean+prediction], tau=heterogeneity,
                residual_q=fsum(w * (y-mean)**2 for w, y in zip(weights, values)), df=len(seen)-1)


def normal_score(y, mean, variance):
    """Negative log predictive density, in nats for the declared outcome unit."""
    if not all(map(finite, (y, mean, variance))) or variance < 1e-12:
        raise ValueError("Supply a measured outcome and a nonsingular Gaussian prediction.")
    return .5 * (log(2*pi*variance) + (y-mean)**2 / variance)


RESEARCH = Registry((*REGISTRY.methods.values(),
    Method("research.synthesis", 45, "Mean true effect", "same",
           "Independent normal estimates, known SE and fixed tau", "research.synthesis", "known-tau/v1"),
    Method("research.logscore", 46, "Gaussian negative log predictive density", "same",
           "Held-out observation, predictive variance in squared units", "research.normal_score", "normal/v1"),
))


def provider(identity, policy, unit):
    request = dict(schema_version=SCHEMA_VERSION, method=identity, method_version="1.0.0",
                   policy=policy, units=[unit])
    return RESEARCH.bind(request)
