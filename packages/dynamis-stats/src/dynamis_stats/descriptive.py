"""Descriptive and paired numerical primitives for already aligned inputs."""

from __future__ import annotations

from collections.abc import Iterable
from itertools import combinations
from math import atanh, floor, fsum, isfinite, sqrt, tanh
from numbers import Real
from statistics import NormalDist, StatisticsError, correlation, mean, median, stdev, variance

MAX_VALUES = 200_000
MAX_TREND_VALUES = 1_000
MAD_SCALE = {"workoutpal/v1": 1.4826, "sportsagentslab/v1": 1.4826022185056018}


def _number(value: Real) -> float:
    if not isinstance(value, Real) or isinstance(value, bool):
        raise ValueError("Measurements must be real numbers.")
    try:
        number = float(value)
    except OverflowError as error:
        raise ValueError("Measurement exceeds the supported numeric range.") from error
    if not isfinite(number):
        raise ValueError("Measurements must be finite.")
    return number


def _sample(values: Iterable[Real | None], *, omit_missing: bool = False, maximum: int = MAX_VALUES) -> tuple[list[float], int]:
    sample = []
    excluded = 0
    for index, value in enumerate(values):
        if index >= maximum:
            raise ValueError(f"This calculation accepts at most {maximum:,} values.")
        if value is None and omit_missing:
            excluded += 1
        else:
            sample.append(_number(value))
    if not sample:
        raise ValueError("At least one eligible measurement is required.")
    return sample, excluded


def _quantile(ordered: list[float], p: float) -> float:
    position = (len(ordered) - 1) * p
    index = floor(position)
    weight = position - index
    if not weight:
        return ordered[index]
    return fsum((ordered[index] * (1 - weight), ordered[index + 1] * weight))


def quantile(values: Iterable[Real], probability: float) -> float:
    """R type 7 sample quantile with linear interpolation."""
    if not 0 <= probability <= 1:
        raise ValueError("Quantile probability must be between zero and one.")
    sample, _ = _sample(values)
    return _quantile(sorted(sample), probability)


def describe(values: Iterable[Real | None], *, additive: bool = False, omit_missing: bool = False) -> dict:
    """Summarize one quantity and report whether missing cells were excluded."""
    sample, excluded = _sample(values, omit_missing=omit_missing)
    ordered = sorted(sample)
    centre = median(ordered)
    quartiles = [_quantile(ordered, p) for p in (0.25, 0.75)]
    return dict(n=len(sample), excluded=excluded, total=fsum(sample) if additive else None,
                minimum=ordered[0], maximum=ordered[-1], mean=mean(sample), median=centre,
                variance=variance(sample) if len(sample) > 1 else None,
                sd=stdev(sample) if len(sample) > 1 else None, quartiles=quartiles,
                iqr=quartiles[1] - quartiles[0], mad=median(abs(value - centre) for value in sample))


def standing(value: Real, reference: Iterable[Real], *, mad_policy: str = "sportsagentslab/v1", higher_is_better: bool = True) -> dict:
    """Stand against a caller-selected reference. Rank direction never reverses the z-score."""
    if mad_policy not in MAD_SCALE:
        raise ValueError("Unknown MAD scaling policy.")
    x = _number(value)
    sample, _ = _sample(reference)
    centre = median(sample)
    scale = stdev(sample) if len(sample) > 1 else 0.0
    robust_scale = MAD_SCALE[mad_policy] * median(abs(item - centre) for item in sample)
    z = (x - mean(sample)) / scale if scale else None
    lower = sum(item < x for item in sample)
    equal = sample.count(x)
    return dict(n=len(sample), rank=1 + (len(sample) - lower - equal if higher_is_better else lower),
                percentile=100 * (lower + 0.5 * equal) / len(sample), z=z,
                robust_z=(x - centre) / robust_scale if robust_scale else None,
                t_score=50 + 10 * z if z is not None else None)


def coefficient_of_variation(values: Iterable[Real], *, ratio_scale: bool, policy: str = "positive-mean/v1") -> float:
    """Sample SD as percent of the denominator specified by the named policy."""
    if not ratio_scale:
        raise ValueError("Coefficient of variation requires a ratio scale.")
    sample, _ = _sample(values)
    if len(sample) < 2:
        raise ValueError("Coefficient of variation requires two measurements.")
    centre = mean(sample)
    if policy == "positive-values/v1" and min(sample) <= 0:
        raise ValueError("This CV policy requires every value to be positive.")
    if policy == "absolute-mean/v1":
        centre = abs(centre)
    elif policy not in ("positive-mean/v1", "positive-values/v1"):
        raise ValueError("Unknown CV denominator policy.")
    if centre <= 0:
        raise ValueError("The selected CV denominator must be positive.")
    return 100 * stdev(sample) / centre


def _paired(first: Iterable[Real], second: Iterable[Real], *, maximum: int = MAX_VALUES) -> tuple[list[float], list[float]]:
    a, _ = _sample(first, maximum=maximum)
    b, _ = _sample(second, maximum=maximum)
    if len(a) != len(b) or len(a) < 2:
        raise ValueError("Supply two aligned vectors with at least two complete pairs.")
    return a, b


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


def paired_correlation(first: Iterable[Real], second: Iterable[Real]) -> dict:
    """Pearson correlation, midrank Spearman, and the second-on-first line."""
    a, b = _paired(first, second)
    try:
        pearson = correlation(a, b)
        spearman = correlation(_midranks(a), _midranks(b))
    except StatisticsError as error:
        raise ValueError("Correlation requires variation in both series.") from error
    slope = pearson * stdev(b) / stdev(a)
    return dict(n=len(a), pearson=pearson, spearman=spearman, r_squared=pearson**2,
                slope=slope, intercept=mean(b) - slope * mean(a))


def correlation_interval(coefficient: Real, n: int, *, policy: str, level: float = 0.95) -> tuple[float, float] | None:
    """Approximate Fisher interval with the explicitly selected standard error."""
    r = _number(coefficient)
    if abs(r) > 1 or not 0 < level < 1:
        raise ValueError("Use a correlation in [-1, 1] and a confidence level strictly between zero and one.")
    if policy == "pearson-fisher/v1":
        minimum, numerator = 5, 1.0
    elif policy == "spearman-workoutpal/v1":
        minimum, numerator = 8, 1 + r**2 / 2
    else:
        raise ValueError("Unknown Fisher interval policy.")
    if type(n) is not int or n < minimum:
        raise ValueError(f"This interval requires at least {minimum} independent pairs.")
    if abs(r) == 1:
        return None
    centre = atanh(r)
    margin = NormalDist().inv_cdf((1 + level) / 2) * sqrt(numerator / (n - 3))
    return tanh(centre - margin), tanh(centre + margin)


def trend(times: Iterable[Real], values: Iterable[Real]) -> dict:
    """Sen slope per supplied elapsed time unit and Kendall tau-b."""
    t, y = _paired(times, values, maximum=MAX_TREND_VALUES)
    if any(right <= left for left, right in zip(t, t[1:])):
        raise ValueError("Trend requires distinct elapsed times in increasing order.")
    slopes = []
    concordant = discordant = 0
    for (left_t, left_y), (right_t, right_y) in combinations(zip(t, y), 2):
        change = right_y - left_y
        slopes.append(change / (right_t - left_t))
        concordant += change > 0
        discordant += change < 0
    untied = concordant + discordant
    return dict(n=len(t), sen_slope=median(slopes),
                kendall_tau_b=(concordant - discordant) / sqrt(len(slopes) * untied) if untied else None)
