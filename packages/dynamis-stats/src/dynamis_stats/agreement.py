"""Ordered paired measurement errors and method comparison.

Differences are candidate minus reference. Limits describe differences under
stable, approximately normal error. They do not establish interchangeability.
"""
from __future__ import annotations

from math import fsum, hypot, isfinite, sqrt
from statistics import NormalDist, mean, median, stdev

from .descriptive import paired_correlation
from ._checks import (
    MAX_VALUES, Refusal, exponent, kernel, numbers as _numbers, ordered, probability, real, resolution, restore, scaled, squarable,
)

VERSION = "1.0.0"


def _identities(values, limit):
    ordered(values, "Pair identities")
    try:
        result = []
        for value in values:
            if len(result) >= limit:
                raise Refusal("LIMIT_EXCEEDED", "Pair limit exceeded.")
            hash(value)
            if isinstance(value, bool):  # True would silently match the identity 1.
                raise Refusal("INVALID_INPUT", "Pair identities must not be true or false.")
            result.append(value)
        return tuple(result)
    except TypeError as exc:
        raise Refusal("INVALID_INPUT", "Pair identifiers must be hashable.") from exc


def _pairs(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, same_unit=True, limit=MAX_VALUES):
    a, b = _numbers(reference, limit=limit), _numbers(candidate, limit=limit)
    left, right = _identities(pair_ids, limit), _identities(candidate_ids, limit)
    if len(a) < 3:
        raise Refusal("INSUFFICIENT_DATA", "At least three pairs are required.")
    if len(a) != len(b) or len(left) != len(a) or left != right or len(set(left)) != len(left) or any(x is None or x == "" for x in left):
        raise Refusal("PAIRING_MISMATCH", "Uniquely identified, identically ordered pairs are required.")
    if not reference_unit or not candidate_unit or (same_unit and reference_unit != candidate_unit):
        raise Refusal("UNIT_MISMATCH", "Declare compatible measurement units.")
    return a, b


def _varies(a, b):
    if any(max(v) - min(v) <= resolution(v) for v in (a, b)):
        raise Refusal("DEGENERATE_DATA", "Method comparison requires variation beyond rounding in both methods.")


@kernel
def ordered_errors(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit):
    """Return signed errors, mean absolute error and root mean squared error."""
    a, b = _pairs(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                  reference_unit=reference_unit, candidate_unit=candidate_unit)
    delta = tuple(y - x for x, y in zip(a, b))
    if not all(map(isfinite, delta)):
        raise Refusal("NUMERIC_RANGE", "A paired difference exceeds the supported numeric range.")
    power = exponent(delta)
    return dict(version=VERSION, errors=delta, bias=mean(delta), mae=mean(map(abs, delta)),
                rmse=restore(sqrt(mean(d*d for d in scaled(delta, power))), power), unit=reference_unit)


@kernel
def prescription_errors(target, performed, *, pair_ids, candidate_ids, reference_unit, candidate_unit):
    """Summarize linked session errors with descriptive limits for this window."""
    result = ordered_errors(target, performed, pair_ids=pair_ids, candidate_ids=candidate_ids,
                            reference_unit=reference_unit, candidate_unit=candidate_unit)
    errors = result["errors"]
    if len(errors) < 5:
        raise Refusal("INSUFFICIENT_DATA", "At least five eligible linked sessions are required.")
    margin = 1.96 * stdev(errors)
    return result | dict(n=len(errors), descriptive_limits=(result["bias"] - margin, result["bias"] + margin))


@kernel
def window_statistics(times, values, *, maximum_gap):
    """Return sample and piecewise-linear time summaries of an aligned window."""
    t, y, maximum_gap = _numbers(times), _numbers(values), real(maximum_gap, "Maximum gap")
    if len(t) != len(y) or len(t) < 2 or maximum_gap <= 0:
        raise Refusal("INVALID_INPUT", "Supply an aligned window and an explicit positive maximum gap.")
    steps = [right - left for left, right in zip(t, t[1:])]
    if any(step <= 0 or step > maximum_gap for step in steps):
        raise Refusal("INVALID_INPUT", "Window timestamps must be increasing without a gap beyond the declared maximum.")
    interval = t[-1] - t[0]
    normalizer = max(map(abs, y))
    scaled = [item / normalizer if normalizer else 0 for item in y]
    time_mean = normalizer * fsum(step / interval * (a + b) / 2 for step, a, b in zip(steps, scaled, scaled[1:]))
    time_rms = normalizer * sqrt(fsum(step / interval * (a*a + a*b + b*b) / 3 for step, a, b in zip(steps, scaled, scaled[1:])))
    integral = time_mean * interval
    if not all(isfinite(v) for v in (interval, integral, time_mean, time_rms)):
        raise Refusal("NUMERIC_RANGE", "Window statistics exceed the supported numeric range.")
    return dict(n=len(y), duration=interval, minimum=min(y), maximum=max(y), sample_mean=mean(y),
                sample_rms=normalizer * sqrt(mean(v*v for v in scaled)), time_mean=time_mean,
                time_rms=time_rms, time_integral=integral)


@kernel
def limits_of_agreement(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, confidence=0.95):
    """Single-pair normal limits and two distinct approximate SE conventions.

    SEs describe uncertainty of each limit, not the bias SE.
    """
    confidence = probability(confidence)
    result = ordered_errors(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                            reference_unit=reference_unit, candidate_unit=candidate_unit)
    delta, bias = result["errors"], result["bias"]
    n, sd = len(delta), stdev(delta)
    z = NormalDist().inv_cdf((1 + confidence) / 2)
    return result | dict(n=n, difference_sd=sd, confidence=confidence, limits=(bias-z*sd, bias+z*sd),
                         bias_se=sd/sqrt(n), limit_se_core=sd*sqrt(3/n),
                         limit_se_normal=sd*sqrt(1/n + z*z/(2*(n-1))))


@kernel
def heteroscedasticity(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit):
    """Describe how signed difference and residual size change with the pair mean.

    The slope is the least-squares line of difference on pair mean. The rank
    association relates pair mean to absolute residual from that line. Both are
    descriptive and share the pairs, so they are not independent tests.
    """
    base = ordered_errors(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                          reference_unit=reference_unit, candidate_unit=candidate_unit)
    delta = base["errors"]
    centre = [x + (y - x) / 2 for x, y in zip(_numbers(reference), _numbers(candidate))]
    if len(delta) < 4:
        raise Refusal("INSUFFICIENT_DATA", "At least four pairs are required.")
    noise = resolution([*centre, *delta])
    if max(centre) - min(centre) <= noise:
        raise Refusal("DEGENERATE_DATA", "Pair means must vary.")
    line = paired_correlation(centre, delta) if max(delta) - min(delta) > noise else dict(slope=0.0, intercept=base["bias"])
    size = [abs(d - line["intercept"] - line["slope"] * m) for m, d in zip(centre, delta)]
    varies = max(size) - min(size) > noise
    return dict(n=len(delta), slope=line["slope"], intercept=line["intercept"],
                rank_association=paired_correlation(centre, size)["spearman"] if varies else None, unit=reference_unit)


@kernel
def repeated_limits(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, subjects, weighting="pair", confidence=0.95):
    """Random-intercept ANOVA of repeated differences with varying true values.

    Report the raw between-person component and truncate it at zero only for
    the predictive variance. Weighting controls the bias, not the ANOVA fit.
    """
    base = ordered_errors(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                          reference_unit=reference_unit, candidate_unit=candidate_unit)
    delta, people, confidence = base["errors"], tuple(ordered(subjects, "Subjects")), probability(confidence)
    squarable(delta)
    if len(people) != len(delta) or any(p is None or p == "" or isinstance(p, bool) for p in people) or weighting not in {"pair", "subject"}:
        raise Refusal("INVALID_INPUT", "Declare aligned subjects and a supported weighting.")
    groups = {}
    for person, d in zip(people, delta):
        groups.setdefault(person, []).append(d)
    g, n = len(groups), len(delta)
    if n > 1000:
        raise Refusal("LIMIT_EXCEEDED", "Repeated limits accept at most 1000 pairs.")
    if g < 3 or n <= g:
        raise Refusal("INSUFFICIENT_DATA", "Repeated limits need at least three subjects and repeated pairs.")
    grand = mean(delta)
    within = sum(sum((d-mean(v))**2 for d in v) for v in groups.values()) / (n-g)
    between = sum(len(v)*(mean(v)-grand)**2 for v in groups.values()) / (g-1)
    k0 = (n - sum(len(v)**2 for v in groups.values())/n)/(g-1)
    raw = (between-within)/k0
    variance = max(0, raw) + within
    bias = grand if weighting == "pair" else mean(mean(v) for v in groups.values())
    z = NormalDist().inv_cdf((1+confidence)/2)
    return dict(version=VERSION, n=n, subjects=g, weighting=weighting, bias=bias, within_variance=within,
                between_variance_raw=raw, negative_component=raw < 0, difference_sd=sqrt(variance),
                confidence=confidence, limits=(bias-z*sqrt(variance), bias+z*sqrt(variance)), unit=reference_unit)


@kernel
def deming(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, variance_ratio):
    """Deming regression of candidate B on reference A, λ = error variance B/A."""
    a, b = _pairs(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                  reference_unit=reference_unit, candidate_unit=candidate_unit, same_unit=False)
    variance_ratio = real(variance_ratio, "Error variance ratio")
    if variance_ratio <= 0:
        raise Refusal("INVALID_INPUT", "Declare a positive error variance ratio B/A.")
    _varies(a, b)
    declared = variance_ratio
    pa, pb = exponent(a), exponent(b)
    a, b, variance_ratio = scaled(a, pa), scaled(b, pb), restore(variance_ratio, 2*(pa-pb))
    x, y = mean(a), mean(b)
    xx, yy = sum((v-x)**2 for v in a), sum((v-y)**2 for v in b)
    xy = sum((u-x)*(v-y) for u, v in zip(a, b))
    if xx == 0 or yy == 0 or abs(xy) <= 1e-14*sqrt(xx*yy):
        raise Refusal("DEGENERATE_DATA", "Deming slope is unstable for zero or negligible covariance.")
    d = yy - variance_ratio*xx
    root = hypot(d, 2*sqrt(variance_ratio)*xy)
    slope = (d+root)/(2*xy) if d >= 0 else 2*variance_ratio*xy/(root-d)
    return dict(version=VERSION, slope=restore(slope, pb-pa), intercept=restore(y-slope*x, pb), variance_ratio=declared,
                reference_unit=reference_unit, candidate_unit=candidate_unit)


@kernel
def passing_bablok(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, confidence=0.95):
    """Shifted-median Passing–Bablok slope, excluding vertical and −1 slopes.

    Rank confidence bounds use the normal approximation and are withheld for
    ties or ranks outside the observed slopes. No bootstrap is performed.
    """
    a, b = _pairs(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                  reference_unit=reference_unit, candidate_unit=candidate_unit, same_unit=False, limit=1000)
    n, confidence = len(a), probability(confidence)
    _varies(a, b)
    slopes, concordant, discordant, ties = [], 0, 0, False
    for i in range(n):
        for j in range(i):
            dx, dy = a[i]-a[j], b[i]-b[j]
            dx = 0 if abs(dx) <= resolution((a[i], a[j])) else dx
            dy = 0 if abs(dy) <= resolution((b[i], b[j])) else dy
            if dx == 0 or dy == 0:
                ties = True
            if dx == 0:
                continue
            slope = dy/dx
            if not isfinite(slope) or (dy and not slope):
                raise Refusal("NUMERIC_RANGE", "A pairwise slope cannot be represented.")
            if slope > 0:
                concordant += 1
            elif slope < 0:
                discordant += 1
            if slope != -1:
                slopes.append(slope)
    slopes.sort()
    if not slopes or concordant <= discordant:
        raise Refusal("DEGENERATE_DATA", "Passing–Bablok requires positive association and identifiable slopes.")
    shift, count = sum(s < -1 for s in slopes), len(slopes)
    def at(rank):
        if not 1 <= rank <= count:
            raise Refusal("INTERVAL_UNDEFINED", "Shifted slope rank is outside the observed slopes.")
        lo = int(rank)
        return slopes[lo-1] if rank == lo else (slopes[lo-1]+slopes[lo])/2
    slope = at((count+1)/2 + shift)
    intercept = median(y-slope*x for x, y in zip(a, b))
    bounds = None
    if not ties:
        c = NormalDist().inv_cdf((1+confidence)/2)*sqrt(n*(n-1)*(2*n+5)/18)
        lower, upper = round((count-c)/2)+shift, round((count+c)/2)+shift+1
        if 1 <= lower <= upper <= count:
            bounds = (slopes[lower-1], slopes[upper-1])
    return dict(version=VERSION, slope=slope, intercept=intercept, slope_interval=bounds, confidence=confidence,
                slope_count=count, shift=shift, ties=ties, reference_unit=reference_unit, candidate_unit=candidate_unit)
