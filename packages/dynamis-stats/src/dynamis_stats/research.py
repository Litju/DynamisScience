"""Exploratory providers. Explicit opt-in catalogue preserves V1 method references."""
from math import fsum, isfinite, log, pi
from statistics import NormalDist

from ._checks import Refusal, kernel
from .registry import REGISTRY, Method, Registry, SCHEMA_VERSION


def finite(x):
    return type(x) in (int, float) and -1e12 <= x <= 1e12 and isfinite(x)


@kernel
def synthesis(studies, *, heterogeneity=0.0):
    """Independent Gaussian estimates, known sampling variances and fixed tau.
    The interval for a new true effect excludes future measurement error.
    """
    if not 2 <= len(studies) <= 4096 or not finite(heterogeneity) or heterogeneity < 0:
        raise Refusal("INVALID_INPUT", "Supply independent estimates and a nonnegative prespecified tau.")
    seen, values, weights = set(), [], []
    for group, y, se in studies:
        if not isinstance(group, str) or not group.strip() or group.strip() in seen:
            raise Refusal("INVALID_INPUT", "One estimate per independent study is required.")
        if not finite(y) or not finite(se) or se < 1e-12:
            raise Refusal("INVALID_INPUT", "Finite estimates and positive standard errors are required.")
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


@kernel
def normal_score(y, mean, variance):
    """Negative log predictive density, in nats for the declared outcome unit."""
    if not all(map(finite, (y, mean, variance))) or variance < 1e-12:
        raise Refusal("INVALID_INPUT", "Supply a measured outcome and a nonsingular Gaussian prediction.")
    return .5 * (log(2*pi*variance) + (y-mean)**2 / variance)


RESEARCH = Registry((*REGISTRY.methods.values(),
    Method("research.paired_curve", 52, "Paired mean difference at registered physical times", "time-and-outcome",
           "Independent people, common grid, marginally Gaussian paired differences",
           "research.paired_curve", "bonferroni-t/v1", runtime="inference", evidence="experimental"),
    Method("research.fpca", 50, "Leading mode of variation on a common physical time grid", "time-and-outcome",
           "One complete prespecified trace per independent person, trapezoidal inner product",
           "research.fpca", "trapezoid/v1", runtime="inference", evidence="experimental"),
    Method("research.standardize", 49, "Standardized mean difference at fixed stratum weights", "same",
           "One complete observation per independent person and common support in each baseline stratum",
           "research.standardize", "fixed-strata/v1", runtime="inference", evidence="experimental"),
    Method("research.aipw", 51, "Population mean contrast under baseline adjustment", "same",
           "Independent complete people, two held-out folds and overlapping baseline strata",
           "research.aipw", "two-fold-strata/v1", runtime="inference", evidence="experimental"),
    Method("research.crossover", 47, "B minus A paired effect", "same",
           "Balanced randomized AB/BA, known contrast SE, no period or carryover effect",
           "research.crossover", "normal-hierarchy/v1", evidence="experimental"),
    Method("research.synthesis", 45, "Mean true effect", "same",
           "Independent normal estimates, known SE and fixed tau", "research.synthesis", "known-tau/v1", evidence="experimental"),
    Method("research.paired_agreement", 48, "Single paired difference for a new person", "same",
           "Balanced repeated pairs, independent people, exchangeable normal differences",
           "research.paired_agreement", "balanced-pairs/v1", runtime="inference", evidence="experimental"),
    Method("research.logscore", 46, "Gaussian negative log predictive density", "same",
           "Held-out observation, predictive variance in squared units", "research.normal_score", "normal/v1", evidence="experimental"),
))


def provider(identity, policy, unit, *additional_units):
    request = dict(schema_version=SCHEMA_VERSION, method=identity, method_version="1.0.0",
                   policy=policy, units=[unit, *additional_units])
    return RESEARCH.bind(request)


@kernel
def crossover(rows, *, tau, prior_sd):
    """Normal paired contrasts with known SE and random-effect SD, common N(0,s²) prior.
    Rows contain person, assigned order, actual order, period outcomes and contrast SE.
    Requires full adherence, washout, no interference and no period effects.
    """
    if not finite(prior_sd) or prior_sd <= 1e-9 or not finite(tau) or tau <= 1e-9:
        raise Refusal("INVALID_INPUT", "Specify positive prior and heterogeneity scales.")
    if not 4 <= len(rows) <= 4096:
        raise Refusal("INSUFFICIENT_DATA", "At least four people are required.")
    contrasts = []
    for person, plan, actual, first, second, se in rows:
        if plan not in ("AB", "BA") or actual != plan or not all(map(finite, (first, second))):
            raise Refusal("INVALID_INPUT", "Require complete outcomes and adherence to randomized order.")
        contrasts.append((person, (second-first) if plan == "AB" else (first-second), se))
    if sum(row[1] == "AB" for row in rows)*2 != len(rows):
        raise Refusal("INVALID_INPUT", "Require balanced AB and BA sequences.")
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


@kernel
def paired_agreement(rows):
    """Bland & Altman (1999), section 5.3, balanced replicated pairs."""
    from scipy.stats import t
    if not 16 <= len(rows) <= 50000:
        raise Refusal("INVALID_INPUT", "Require 16 to 50000 paired observations.")
    people = {}
    for who, visit, first, second in rows:
        if not all(isinstance(k, str) and k.strip() for k in (who, visit)) or not all(map(finite, (first, second))):
            raise Refusal("INVALID_INPUT", "Identify every person and visit and supply two finite measures.")
        pairs = people.setdefault(who.strip(), {})
        if visit.strip() in pairs:
            raise Refusal("INVALID_INPUT", "Duplicate pair for a person and visit.")
        pairs[visit.strip()] = second-first
    n = len(people)
    first = next(iter(people.values()))
    k = len(first)
    if n < 8 or k < 2 or any(group.keys() != first.keys() for group in people.values()):
        raise Refusal("INSUFFICIENT_DATA", "Require at least eight people with the same two or more visits.")
    groups = [list(group.values()) for group in people.values()]
    means = [fsum(group)/k for group in groups]
    bias = fsum(means)/n
    within = fsum((d-m)**2 for group, m in zip(groups, means) for d in group)/(n*(k-1))
    mean_var = fsum((m-bias)**2 for m in means)/(n-1)
    between = mean_var - within/k
    if within <= 0 or between <= 0:
        raise Refusal("DEGENERATE_DATA", "Variance components at or below zero. Limits withheld.")
    radius = NormalDist().inv_cdf(.975)*(within+between)**.5
    error = float(t.ppf(.975, n-1))*(mean_var/n)**.5
    return dict(people=n, visits=k, bias=bias, bias_ci=[bias-error, bias+error],
                limits=[bias-radius, bias+radius], within=within, between=between)


@kernel
def aipw(rows, *, bias_bound, seed):
    """Two-fold ATE score, Chernozhukov et al. (2018) (arXiv:1608.00060)."""
    from random import Random
    from statistics import fmean, stdev
    if type(seed) is not int or not 1 <= seed <= 1000000:
        raise Refusal("INVALID_INPUT", "Require a prespecified allocation seed.")
    # Reuse the complete person, binary coding, variance and overlap checks.
    standardize(rows, bias_bound=bias_bound)
    ordered = sorted(rows)
    Random(seed).shuffle(ordered)
    scores, weights, overlap = [], [[], []], []
    groups = sorted({g.strip() for _,g,_,_ in rows})
    for fold in range(2):
        cells = {g: [[], []] for g in groups}
        for _, group, arm, value in ordered[1-fold::2]:
            cells[group.strip()][arm].append(value)
        nuisance = {}
        for group, (control, treated) in cells.items():
            n0, n1 = len(control), len(treated)
            p = n1/(n0+n1) if n0+n1 else 0.
            if min(n0, n1) < 10 or not .1 <= p <= .9:
                raise Refusal("INSUFFICIENT_DATA", "Insufficient training overlap in a fold. Require ten per arm and 10–90% treated.")
            nuisance[group] = p, fmean(control), fmean(treated)
            overlap.append([fold, group, n0, n1, p])
        for _, group, arm, value in ordered[fold::2]:
            p, m0, m1 = nuisance[group.strip()]
            weight = 1/(p if arm else 1-p)
            weights[arm].append(weight)
            scores.append(m1-m0 + (weight*(value-m1) if arm else -weight*(value-m0)))
    estimate, se = fmean(scores), stdev(scores)/len(scores)**.5
    if se < 1e-12:
        raise Refusal("DEGENERATE_DATA", "Degenerate score variance.")
    radius = NormalDist().inv_cdf(.975)*se
    return dict(estimate=estimate, se=se, interval=[estimate-radius,estimate+radius],
                sensitivity=[estimate-radius-bias_bound,estimate+radius+bias_bound],
                ess=[fsum(w)**2/fsum(x*x for x in w) for w in weights], overlap=overlap)


@kernel
def standardize(rows, *, bias_bound):
    """Conditional on the empirical stratum counts. Welch approximation across independent cells."""
    from statistics import variance
    from scipy.stats import t
    if not 20 <= len(rows) <= 50000 or not finite(bias_bound) or bias_bound < 0:
        raise Refusal("INVALID_INPUT", "Use 20 to 50000 people and a nonnegative bias bound.")
    cells, seen = {}, set()
    for person, group, arm, value in rows:
        if not all(isinstance(k, str) and k.strip() for k in (person, group)) or person.strip() in seen:
            raise Refusal("INVALID_INPUT", "Require one complete row per distinct person and a baseline stratum.")
        if type(arm) is not int or arm not in (0, 1) or not finite(value):
            raise Refusal("INVALID_INPUT", "Require treatment coded 0 or 1 and a finite outcome.")
        seen.add(person.strip())
        cells.setdefault(group.strip(), [[], []])[arm].append(value)
    if not 2 <= len(cells) <= 50:
        raise Refusal("INVALID_INPUT", "Use two to fifty prespecified baseline strata.")
    components, terms, diagnostics = [], [], []
    for group, pair in sorted(cells.items()):
        n0, n1 = map(len, pair)
        propensity = n1/(n0+n1)
        if min(n0,n1) < 5 or not .1 <= propensity <= .9:
            raise Refusal("INSUFFICIENT_DATA", "Insufficient overlap. Need five per arm and treated fraction from 0.1 to 0.9 in every stratum.")
        weight = (n0+n1)/len(rows)
        difference = fsum(pair[1])/n1 - fsum(pair[0])/n0
        diagnostics.append([group,n0,n1,propensity,weight,difference])
        terms.append(weight*difference)
        for values in pair:
            v = variance(values)
            if v <= 0:
                raise Refusal("DEGENERATE_DATA", "Within-cell variance is unidentified or zero.")
            components.append((weight**2*v/len(values),len(values)-1))
    estimate = fsum(terms)
    total = fsum(c for c,_ in components)
    if total < 1e-24:
        raise Refusal("DEGENERATE_DATA", "Contrast variance too small for stable inference.")
    df = total**2/fsum(c*c/d for c,d in components)
    radius = float(t.ppf(.975,df))*total**.5
    return dict(estimate=estimate, se=total**.5, df=df, interval=[estimate-radius,estimate+radius],
                sensitivity=[estimate-radius-bias_bound,estimate+radius+bias_bound], strata=diagnostics)


@kernel
def paired_curve(rows, *, maximum_gap):
    """Simultaneous paired Student intervals over a fixed finite grid (NIST 7.4.7.3)."""
    from scipy.stats import t
    from statistics import fmean, stdev
    if not finite(maximum_gap) or maximum_gap <= 0 or not 20 <= len(rows) <= 100000:
        raise Refusal("LIMIT_EXCEEDED", "Check sample budget and time gap.")
    curves = {}
    for person, time, before, after in rows:
        if not isinstance(person, str) or not person.strip() or not all(map(finite, (time,before,after))):
            raise Refusal("INVALID_INPUT", "Require complete paired readings and person IDs.")
        trace = curves.setdefault(person.strip(), {})
        if time in trace:
            raise Refusal("INVALID_INPUT", "Duplicate time within person.")
        trace[time] = after-before
    n = len(curves)
    grid = sorted(next(iter(curves.values())))
    if n < 10 or not 2 <= len(grid) <= 2000 or any(sorted(c) != grid for c in curves.values()):
        raise Refusal("INVALID_INPUT", "Require ten independent people and the same 2–2000 registered times.")
    if any(b-a > maximum_gap for a,b in zip(grid,grid[1:])):
        raise Refusal("INVALID_INPUT", "Gap exceeds registered limit.")
    critical = float(t.isf(.025/len(grid), n-1))
    band = []
    for time in grid:
        differences = [curve[time] for curve in curves.values()]
        mean, se = fmean(differences), stdev(differences)/n**.5
        if se < 1e-12:
            raise Refusal("DEGENERATE_DATA", "Degenerate paired differences on the registered grid.")
        band.append([time,mean,se,mean-critical*se,mean+critical*se])
    return dict(people=n, band=band, critical=critical)


@kernel
def fpca(rows, *, maximum_gap):
    """Leading eigenfunction in the piecewise quadrature metric, without warping."""
    import numpy as np
    if not finite(maximum_gap) or maximum_gap <= 0 or not 32 <= len(rows) <= 100000:
        raise Refusal("INVALID_INPUT", "Require a positive gap bound and 32 to 100000 samples.")
    traces = {}
    for person, time, value in rows:
        if not isinstance(person, str) or not person.strip() or not finite(time) or not finite(value):
            raise Refusal("INVALID_INPUT", "Missing person, time or reading.")
        samples = traces.setdefault(person.strip(), {})
        if time in samples:
            raise Refusal("INVALID_INPUT", "Duplicate trace time. Select one trial per person.")
        samples[time] = value
    people = sorted(traces)
    grid = sorted(traces[people[0]])
    if not 8 <= len(people) <= 128 or not 4 <= len(grid) <= 2048:
        raise Refusal("INVALID_INPUT", "Require 8 to 128 people and 4 to 2048 samples per trace.")
    if any(sorted(trace) != grid for trace in traces.values()):
        raise Refusal("INVALID_INPUT", "Use a common physical grid. Missing or shifted samples cannot be filled.")
    steps = np.diff(np.array(grid, dtype=float))
    if min(steps) <= 1e-12 or max(steps) > maximum_gap*(1+1e-12):
        raise Refusal("INVALID_INPUT", "Trace contains an unsupported sampling gap.")
    weights = (np.r_[0, steps] + np.r_[steps, 0])/2
    y = np.array([[traces[p][x] for x in grid] for p in people], dtype=float)
    mean = y.mean(axis=0)
    centered = (y-mean)*np.sqrt(weights)
    try:
        _, singular, basis = np.linalg.svd(centered, full_matrices=False)
    except np.linalg.LinAlgError as error:
        raise Refusal("INVALID_INPUT", "Trace decomposition failed to converge.") from error
    if singular[0] <= 1e-10*max(1.,np.linalg.norm(y*np.sqrt(weights))) or singular[1] >= .999999*singular[0]:
        raise Refusal("DEGENERATE_DATA", "Leading mode is constant or not separately identifiable.")
    direction = basis[0]
    if direction[np.argmax(abs(direction))] < 0:
        direction = -direction
    scores = centered @ direction
    return dict(grid=grid, mean=mean.tolist(), mode=(direction/np.sqrt(weights)).tolist(),
                fraction=float(singular[0]**2/(singular@singular)), people=people, scores=scores.tolist(),
                residual_energy=float(np.sum(singular[1:]**2)/(len(people)-1)))
