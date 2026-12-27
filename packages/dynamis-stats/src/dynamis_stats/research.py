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
    Method("research.crossover", 47, "B minus A paired effect", "same",
           "Balanced randomized AB/BA, known contrast SE, no period or carryover effect",
           "research.crossover", "normal-hierarchy/v1"),
    Method("research.synthesis", 45, "Mean true effect", "same",
           "Independent normal estimates, known SE and fixed tau", "research.synthesis", "known-tau/v1"),
    Method("research.paired_agreement", 48, "Single paired difference for a new person", "same",
           "Balanced repeated pairs, independent people, exchangeable normal differences",
           "research.paired_agreement", "balanced-pairs/v1", runtime="inference"),
    Method("research.logscore", 46, "Gaussian negative log predictive density", "same",
           "Held-out observation, predictive variance in squared units", "research.normal_score", "normal/v1"),
))


def provider(identity, policy, unit):
    request = dict(schema_version=SCHEMA_VERSION, method=identity, method_version="1.0.0",
                   policy=policy, units=[unit])
    return RESEARCH.bind(request)


def crossover(rows, *, tau, prior_sd):
    """Normal paired contrasts with known SE and random-effect SD, common N(0,s²) prior.
    Rows contain person, assigned order, actual order, period outcomes and contrast SE.
    Requires full adherence, washout, no interference and no period effects.
    """
    if not finite(prior_sd) or prior_sd <= 1e-9 or not finite(tau) or tau <= 1e-9:
        raise ValueError("Specify positive prior and heterogeneity scales.")
    if not 4 <= len(rows) <= 4096:
        raise ValueError("At least four people are required.")
    contrasts = []
    for person, plan, actual, first, second, se in rows:
        if plan not in ("AB", "BA") or actual != plan or not all(map(finite, (first, second))):
            raise ValueError("Require complete outcomes and adherence to randomized order.")
        contrasts.append((person, (second-first) if plan == "AB" else (first-second), se))
    if sum(row[1] == "AB" for row in rows)*2 != len(rows):
        raise ValueError("Require balanced AB and BA sequences.")
    result = synthesis(contrasts, heterogeneity=tau)
    v = result["se"]**2
    post = 1/(1/v + 1/prior_sd**2)
    mu = post/v * result["estimate"]
    individuals = {}
    for person, y, se in contrasts:
        weight = tau**2/(tau**2 + se**2)
        individuals[person] = dict(observed=y, mean=weight*y + (1-weight)*mu,
                                   sd=(weight*se**2 + (1-weight)**2*post)**.5)
    return dict(marginal=result, posterior_mean=mu, posterior_sd=post**.5, people=individuals)


def paired_agreement(rows):
    """Bland & Altman (1999), section 5.3, balanced replicated pairs."""
    from scipy.stats import t
    if not 16 <= len(rows) <= 50000:
        raise ValueError("Require 16 to 50000 paired observations.")
    people = {}
    for who, visit, first, second in rows:
        if not all(isinstance(k, str) and k.strip() for k in (who, visit)) or not all(map(finite, (first, second))):
            raise ValueError("Identify every person and visit and supply two finite measures.")
        pairs = people.setdefault(who.strip(), {})
        if visit.strip() in pairs:
            raise ValueError("Duplicate pair for a person and visit.")
        pairs[visit.strip()] = second-first
    n = len(people)
    first = next(iter(people.values()))
    k = len(first)
    if n < 8 or k < 2 or any(group.keys() != first.keys() for group in people.values()):
        raise ValueError("Require at least eight people with the same two or more visits.")
    groups = [list(group.values()) for group in people.values()]
    means = [fsum(group)/k for group in groups]
    bias = fsum(means)/n
    within = fsum((d-m)**2 for group, m in zip(groups, means) for d in group)/(n*(k-1))
    mean_var = fsum((m-bias)**2 for m in means)/(n-1)
    between = mean_var - within/k
    if within <= 0 or between <= 0:
        raise ValueError("Variance components at or below zero. Limits withheld.")
    radius = NormalDist().inv_cdf(.975)*(within+between)**.5
    error = float(t.ppf(.975, n-1))*(mean_var/n)**.5
    return dict(people=n, visits=k, bias=bias, bias_ci=[bias-error, bias+error],
                limits=[bias-radius, bias+radius], within=within, between=between)
