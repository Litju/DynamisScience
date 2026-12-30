"""Descriptive and paired numerical primitives for already aligned inputs."""

from __future__ import annotations

from collections.abc import Iterable
from itertools import combinations
from math import atanh, floor, fsum, isfinite, sqrt, tanh
from numbers import Real
from statistics import NormalDist, StatisticsError, correlation, mean, median, stdev, variance

from ._checks import MAX_VALUES, Refusal, integer, exponent, flag, kernel, ordered as _ordered, probability, real, resolution, restore, scaled, squarable

MAX_TREND_VALUES = 1_000
MAD_SCALE = {"workoutpal/v1": 1.4826, "sportsagentslab/v1": 1.4826022185056018}


def _sample(values: Iterable[Real | None], *, omit_missing: bool = False, maximum: int = MAX_VALUES) -> tuple[list[float], int]:
    sample = []
    excluded = 0
    for index, value in enumerate(_ordered(values)):
        if index >= maximum:
            raise Refusal("LIMIT_EXCEEDED", f"This calculation accepts at most {maximum:,} values.")
        if value is None and omit_missing:
            excluded += 1
        else:
            sample.append(real(value))
    if not sample:
        raise Refusal("INSUFFICIENT_DATA", "At least one eligible measurement is required.")
    return sample, excluded


def _quantile(ordered: list[float], p: float) -> float:
    position = (len(ordered) - 1) * p
    index = floor(position)
    weight = position - index
    if not weight:
        return ordered[index]
    return fsum((ordered[index] * (1 - weight), ordered[index + 1] * weight))


@kernel
def quantile(values: Iterable[Real], probability: float) -> float:
    """R type 7 sample quantile with linear interpolation."""
    probability = real(probability, "Quantile probability")
    if not 0 <= probability <= 1:
        raise Refusal("INVALID_INPUT", "Quantile probability must be between zero and one.")
    sample, _ = _sample(values)
    return _quantile(sorted(sample), probability)


@kernel
def describe(values: Iterable[Real | None], *, additive: bool = False, omit_missing: bool = False) -> dict:
    """Summarize one quantity and report whether missing cells were excluded."""
    flag(additive, "additive")
    sample, excluded = _sample(values, omit_missing=flag(omit_missing, "omit_missing"))
    squarable(sample)
    ordered = sorted(sample)
    centre = median(ordered)
    quartiles = [_quantile(ordered, p) for p in (0.25, 0.75)]
    return dict(n=len(sample), excluded=excluded, total=fsum(sample) if additive else None,
                minimum=ordered[0], maximum=ordered[-1], mean=mean(sample), median=centre,
                variance=variance(sample) if len(sample) > 1 else None,
                sd=stdev(sample) if len(sample) > 1 else None, quartiles=quartiles,
                iqr=quartiles[1] - quartiles[0], mad=median(abs(value - centre) for value in sample))


@kernel
def standing(value: Real, reference: Iterable[Real], *, mad_policy: str = "sportsagentslab/v1", higher_is_better: bool = True) -> dict:
    """Stand against a caller-selected reference. Rank direction never reverses the z-score."""
    flag(higher_is_better, "higher_is_better")
    if mad_policy not in MAD_SCALE:
        raise Refusal("INVALID_INPUT", "Unknown MAD scaling policy.")
    x = real(value)
    sample, _ = _sample(reference)
    centre = median(sample)
    noise = resolution(sample)
    scale = stdev(sample) if max(sample) - min(sample) > noise else 0.0
    mad = median(abs(item - centre) for item in sample)
    robust_scale = MAD_SCALE[mad_policy] * mad if mad > noise else 0.0
    z = (x - mean(sample)) / scale if scale else None
    lower = sum(item < x for item in sample)
    equal = sample.count(x)
    return dict(n=len(sample), rank=1 + (len(sample) - lower - equal if higher_is_better else lower),
                percentile=100 * (lower + 0.5 * equal) / len(sample), z=z,
                robust_z=(x - centre) / robust_scale if robust_scale else None,
                t_score=50 + 10 * z if z is not None else None)


@kernel
def coefficient_of_variation(values: Iterable[Real], *, ratio_scale: bool, policy: str = "positive-mean/v1") -> float:
    """Sample SD as percent of the denominator specified by the named policy."""
    if not flag(ratio_scale, "ratio_scale"):
        raise Refusal("INVALID_INPUT", "Coefficient of variation requires a ratio scale.")
    sample, _ = _sample(values)
    if len(sample) < 2:
        raise Refusal("INSUFFICIENT_DATA", "Coefficient of variation requires two measurements.")
    centre = mean(sample)
    if policy == "positive-values/v1" and min(sample) <= 0:
        raise Refusal("INVALID_INPUT", "This CV policy requires every value to be positive.")
    if policy == "absolute-mean/v1":
        centre = abs(centre)
    elif policy not in ("positive-mean/v1", "positive-values/v1"):
        raise Refusal("INVALID_INPUT", "Unknown CV denominator policy.")
    if centre <= 0:
        raise Refusal("DEGENERATE_DATA", "The selected CV denominator must be positive.")
    return 100 * stdev(sample) / centre


def _paired(first: Iterable[Real], second: Iterable[Real], *, maximum: int = MAX_VALUES) -> tuple[list[float], list[float]]:
    a, _ = _sample(first, maximum=maximum)
    b, _ = _sample(second, maximum=maximum)
    if len(a) != len(b):
        raise Refusal("PAIRING_MISMATCH", "Supply two aligned vectors of equal length.")
    if len(a) < 2:
        raise Refusal("INSUFFICIENT_DATA", "At least two complete pairs are required.")
    return a, b


def _pearson(a: list[float], b: list[float]) -> float:
    if any(max(v) - min(v) <= resolution(v) for v in (a, b)):
        raise Refusal("DEGENERATE_DATA", "Correlation requires variation in both series.")
    try:
        r = correlation(scaled(a, exponent(a)), scaled(b, exponent(b)))
    except StatisticsError as error:
        raise Refusal("DEGENERATE_DATA", "Correlation requires variation in both series.") from error
    return max(-1.0, min(1.0, r))  # Rounding can place an exact line one ulp outside the range.


def _midranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(order)
    first = 0
    while first < len(order):
        end = first + 1
        while end < len(order) and values[order[end]] == values[order[first]]:
            end += 1
        for index in order[first:end]:
            ranks[index] = (first + end + 1) / 2
        first = end
    return ranks


@kernel
def paired_correlation(first: Iterable[Real], second: Iterable[Real]) -> dict:
    """Pearson correlation, midrank Spearman, and the second-on-first line."""
    a, b = _paired(first, second)
    pearson, spearman = _pearson(a, b), _pearson(_midranks(a), _midranks(b))
    slope = pearson * stdev(b) / stdev(a)
    if pearson and not slope:
        raise Refusal("NUMERIC_RANGE", "The slope is too small to represent.")
    return dict(n=len(a), pearson=pearson, spearman=spearman, r_squared=pearson**2,
                slope=slope, intercept=mean(b) - slope * mean(a))


@kernel
def correlation_interval(coefficient: Real, n: int, *, policy: str, level: float = 0.95) -> tuple[float, float] | None:
    """Approximate Fisher interval with the explicitly selected standard error."""
    r, level = real(coefficient, "Correlation"), probability(level)
    if abs(r) > 1:
        raise Refusal("INVALID_INPUT", "Use a correlation in [-1, 1].")
    if policy == "pearson-fisher/v1":
        minimum, numerator = 5, 1.0
    elif policy == "spearman-workoutpal/v1":
        minimum, numerator = 8, 1 + r**2 / 2
    else:
        raise Refusal("INVALID_INPUT", "Unknown Fisher interval policy.")
    n = integer(n)
    if n < minimum:
        raise Refusal("INSUFFICIENT_DATA", f"This interval requires at least {minimum} independent pairs.")
    if abs(r) == 1:
        return None
    centre = atanh(r)
    margin = NormalDist().inv_cdf((1 + level) / 2) * sqrt(numerator / (n - 3))
    return tanh(centre - margin), tanh(centre + margin)


@kernel
def trend(times: Iterable[Real], values: Iterable[Real]) -> dict:
    """Sen slope per supplied elapsed time unit and Kendall tau-b."""
    t, y = _paired(times, values, maximum=MAX_TREND_VALUES)
    if any(right <= left for left, right in zip(t, t[1:])):
        raise Refusal("INVALID_INPUT", "Trend requires distinct elapsed times in increasing order.")
    slopes = []
    concordant = discordant = 0
    for (left_t, left_y), (right_t, right_y) in combinations(zip(t, y), 2):
        change = right_y - left_y
        slope = change / (right_t - left_t)
        if not isfinite(slope) or (change and not slope):
            raise Refusal("NUMERIC_RANGE", "A pairwise slope cannot be represented.")
        slopes.append(slope)
        concordant += change > 0
        discordant += change < 0
    untied = concordant + discordant
    return dict(n=len(t), sen_slope=median(slopes),
                kendall_tau_b=(concordant - discordant) / sqrt(len(slopes) * untied) if untied else None)


def _student(level: float, df: float) -> float:
    from .registry import require_inference
    require_inference()
    from scipy.stats import t

    return float(t.isf((1 - level) / 2, df))


@kernel
def mean_interval(values: Iterable[Real], *, confidence: float = 0.95) -> dict:
    """Student t interval for the mean of independent, approximately normal observations."""
    confidence = probability(confidence)
    sample, _ = _sample(values)
    if len(sample) < 3:
        raise Refusal("INSUFFICIENT_DATA", "A mean interval requires at least three independent observations.")
    centre, sd = mean(sample), stdev(sample)
    if sd <= resolution(sample):
        raise Refusal("DEGENERATE_DATA", "A mean interval requires resolved variation.")
    se = sd / sqrt(len(sample))
    half = _student(confidence, len(sample) - 1) * se
    return dict(n=len(sample), mean=centre, se=se, df=len(sample) - 1, confidence=confidence,
                interval=(centre - half, centre + half))


@kernel
def linear_trend(times: Iterable[Real], values: Iterable[Real], *, confidence: float = 0.95) -> dict:
    """Least-squares slope per elapsed time unit with a t(n-2) interval for independent residuals."""
    confidence = probability(confidence)
    t, y = _paired(times, values, maximum=MAX_TREND_VALUES)
    if len(t) < 4:
        raise Refusal("INSUFFICIENT_DATA", "A slope interval requires at least four observations.")
    if any(right <= left for left, right in zip(t, t[1:])):
        raise Refusal("INVALID_INPUT", "Trend requires distinct elapsed times in increasing order.")
    at, ay = exponent(t), exponent(y)
    u, v = scaled(t, at), scaled(y, ay)
    mu, mv = mean(u), mean(v)
    spread = fsum((x - mu) ** 2 for x in u)
    slope = fsum((x - mu) * (z - mv) for x, z in zip(u, v)) / spread
    residuals = [z - mv - slope * (x - mu) for x, z in zip(u, v)]
    residual_sd = sqrt(fsum(e * e for e in residuals) / (len(t) - 2))
    if residual_sd <= resolution(v):
        raise Refusal("DEGENERATE_DATA", "A slope interval requires resolved residual variation.")
    se = residual_sd / sqrt(spread)
    half = _student(confidence, len(t) - 2) * se
    slope, se, low, high = (restore(x, ay - at) for x in (slope, se, slope - half, slope + half))
    return dict(n=len(t), slope=slope, intercept=mean(y) - slope * mean(t), se=se, df=len(t) - 2,
                residual_sd=restore(residual_sd, ay), confidence=confidence, interval=(low, high))
