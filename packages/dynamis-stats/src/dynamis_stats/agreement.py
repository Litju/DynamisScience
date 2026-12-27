"""Ordered paired measurement errors and method comparison.

Differences are candidate minus reference. Limits describe differences under
stable, approximately normal error. They do not establish interchangeability.
"""
from __future__ import annotations

from math import fsum, hypot, isfinite, sqrt
from numbers import Real
from statistics import NormalDist, mean, median, stdev

VERSION = "1.0.0"
MAX_VALUES = 200_000


def _numbers(values, *, limit=MAX_VALUES):
    if isinstance(values, (str, bytes)):
        raise ValueError("Measurements must be real numbers.")
    try:
        result = []
        for value in values:
            if len(result) >= limit:
                raise ValueError("Measurement limit exceeded.")
            if isinstance(value, bool) or not isinstance(value, Real):
                raise ValueError("Measurements must be real numbers.")
            value = float(value)
            if not isfinite(value):
                raise ValueError("Measurements must be finite.")
            result.append(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Expected bounded, finite real measurements.") from exc
    return tuple(result)


def _identities(values, limit):
    if isinstance(values, (str, bytes)):
        raise ValueError("Supply a sequence of pair identifiers.")
    try:
        result = []
        for value in values:
            if len(result) >= limit:
                raise ValueError("Pair limit exceeded.")
            hash(value)
            result.append(value)
        return tuple(result)
    except TypeError as exc:
        raise ValueError("Pair identifiers must be hashable.") from exc


def _pairs(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, same_unit=True, limit=MAX_VALUES):
    a, b = _numbers(reference, limit=limit), _numbers(candidate, limit=limit)
    left, right = _identities(pair_ids, limit), _identities(candidate_ids, limit)
    if len(a) < 3 or len(a) != len(b) or len(left) != len(a) or left != right or len(set(left)) != len(left) or any(x is None or x == "" for x in left):
        raise ValueError("At least three uniquely identified, identically ordered pairs are required.")
    if not reference_unit or not candidate_unit or (same_unit and reference_unit != candidate_unit):
        raise ValueError("Declare compatible measurement units.")
    return a, b


def ordered_errors(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit):
    """Return signed errors, mean absolute error and root mean squared error."""
    a, b = _pairs(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                  reference_unit=reference_unit, candidate_unit=candidate_unit)
    delta = tuple(y - x for x, y in zip(a, b))
    return dict(version=VERSION, errors=delta, bias=mean(delta), mae=mean(map(abs, delta)),
                rmse=sqrt(mean(d*d for d in delta)), unit=reference_unit)


def prescription_errors(target, performed, *, pair_ids, candidate_ids, reference_unit, candidate_unit):
    """Summarize linked session errors with descriptive limits for this window."""
    result = ordered_errors(target, performed, pair_ids=pair_ids, candidate_ids=candidate_ids,
                            reference_unit=reference_unit, candidate_unit=candidate_unit)
    errors = result["errors"]
    if len(errors) < 5:
        raise ValueError("At least five eligible linked sessions are required.")
    margin = 1.96 * stdev(errors)
    return result | dict(n=len(errors), descriptive_limits=(result["bias"] - margin, result["bias"] + margin))


def window_statistics(times, values, *, maximum_gap):
    """Return sample and piecewise-linear time summaries of an aligned window."""
    t, y = _numbers(times), _numbers(values)
    if len(t) != len(y) or len(t) < 2 or not isfinite(maximum_gap) or maximum_gap <= 0:
        raise ValueError("Supply an aligned window and an explicit positive maximum gap.")
    steps = [right - left for left, right in zip(t, t[1:])]
    if any(step <= 0 or step > maximum_gap for step in steps):
        raise ValueError("Window timestamps must be increasing without a gap beyond the declared maximum.")
    interval = t[-1] - t[0]
    normalizer = max(map(abs, y))
    scaled = [item / normalizer if normalizer else 0 for item in y]
    time_mean = normalizer * fsum(step / interval * (a + b) / 2 for step, a, b in zip(steps, scaled, scaled[1:]))
    time_rms = normalizer * sqrt(fsum(step / interval * (a*a + a*b + b*b) / 3 for step, a, b in zip(steps, scaled, scaled[1:])))
    integral = time_mean * interval
    if not all(isfinite(v) for v in (interval, integral, time_mean, time_rms)):
        raise ValueError("Window statistics exceed the supported numeric range.")
    return dict(n=len(y), duration=interval, minimum=min(y), maximum=max(y), sample_mean=mean(y),
                sample_rms=normalizer * sqrt(mean(v*v for v in scaled)), time_mean=time_mean,
                time_rms=time_rms, time_integral=integral)


def limits_of_agreement(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, confidence=0.95):
    """Single-pair normal limits and two distinct approximate SE conventions.

    SEs describe uncertainty of each limit, not the bias SE.
    """
    if not 0 < confidence < 1:
        raise ValueError("Confidence must be between zero and one.")
    result = ordered_errors(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                            reference_unit=reference_unit, candidate_unit=candidate_unit)
    delta, bias = result["errors"], result["bias"]
    n, sd = len(delta), stdev(delta)
    z = NormalDist().inv_cdf((1 + confidence) / 2)
    return result | dict(n=n, difference_sd=sd, confidence=confidence, limits=(bias-z*sd, bias+z*sd),
                         bias_se=sd/sqrt(n), limit_se_core=sd*sqrt(3/n),
                         limit_se_normal=sd*sqrt(1/n + z*z/(2*(n-1))))


def repeated_limits(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, subjects, weighting="pair", confidence=0.95):
    """Random-intercept ANOVA of repeated differences with varying true values.

    Report the raw between-person component and truncate it at zero only for
    the predictive variance. Weighting controls the bias, not the ANOVA fit.
    """
    base = ordered_errors(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                          reference_unit=reference_unit, candidate_unit=candidate_unit)
    delta, people = base["errors"], tuple(subjects)
    if len(people) != len(delta) or any(p is None or p == "" for p in people) or weighting not in {"pair", "subject"} or not 0 < confidence < 1:
        raise ValueError("Declare aligned subjects, weighting and valid confidence.")
    groups = {}
    for person, d in zip(people, delta):
        groups.setdefault(person, []).append(d)
    g, n = len(groups), len(delta)
    if g < 3 or n > 1000 or n <= g:
        raise ValueError("Repeated limits need at least three subjects, repeated pairs and at most 1000 pairs.")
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


def deming(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, variance_ratio):
    """Deming regression of candidate B on reference A, λ = error variance B/A."""
    a, b = _pairs(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                  reference_unit=reference_unit, candidate_unit=candidate_unit, same_unit=False)
    if not isfinite(variance_ratio) or variance_ratio <= 0:
        raise ValueError("Declare a positive error variance ratio B/A.")
    x, y = mean(a), mean(b)
    xx, yy = sum((v-x)**2 for v in a), sum((v-y)**2 for v in b)
    xy = sum((u-x)*(v-y) for u, v in zip(a, b))
    if xx == 0 or yy == 0 or abs(xy) <= 1e-14*sqrt(xx*yy):
        raise ValueError("Deming slope is unstable for zero or negligible covariance.")
    d = yy - variance_ratio*xx
    root = hypot(d, 2*sqrt(variance_ratio)*xy)
    slope = (d+root)/(2*xy) if d >= 0 else 2*variance_ratio*xy/(root-d)
    return dict(version=VERSION, slope=slope, intercept=y-slope*x, variance_ratio=variance_ratio,
                reference_unit=reference_unit, candidate_unit=candidate_unit)


def passing_bablok(reference, candidate, *, pair_ids, candidate_ids, reference_unit, candidate_unit, confidence=0.95):
    """Shifted-median Passing–Bablok slope, excluding vertical and −1 slopes.

    Rank confidence bounds use the normal approximation and are withheld for
    ties or ranks outside the observed slopes. No bootstrap is performed.
    """
    a, b = _pairs(reference, candidate, pair_ids=pair_ids, candidate_ids=candidate_ids,
                  reference_unit=reference_unit, candidate_unit=candidate_unit, same_unit=False, limit=1000)
    n = len(a)
    if n > 1000 or not 0 < confidence < 1:
        raise ValueError("Passing–Bablok requires at most 1000 pairs and valid confidence.")
    slopes, concordant, discordant, ties = [], 0, 0, False
    for i in range(n):
        for j in range(i):
            dx, dy = a[i]-a[j], b[i]-b[j]
            if dx == 0 or dy == 0:
                ties = True
            if dx == 0:
                continue
            slope = dy/dx
            if slope > 0:
                concordant += 1
            elif slope < 0:
                discordant += 1
            if slope != -1 and isfinite(slope):
                slopes.append(slope)
    slopes.sort()
    if not slopes or concordant <= discordant:
        raise ValueError("Passing–Bablok requires positive association and identifiable slopes.")
    shift, count = sum(s < -1 for s in slopes), len(slopes)
    def at(rank):
        if not 1 <= rank <= count:
            raise ValueError("Shifted slope rank is outside the observed slopes.")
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
