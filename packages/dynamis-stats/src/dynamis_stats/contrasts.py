"""Contrasts on explicitly identified independent people.

Repeated rows within a person/condition are averaged before testing. Missing
values are excluded by person for paired and repeated analyses. Intervals are
pointwise 95% intervals unless marked as Games–Howell simultaneous intervals.
Difference-SD intervals invert a noncentral t. RMS and pooled effects use
normal approximations. RMS intervals require at least twelve complete pairs.
"""
from __future__ import annotations

from collections.abc import Sequence
from functools import wraps
from inspect import signature
from itertools import combinations
from json import dumps
from math import isnan
from numbers import Real

from ._checks import Refusal, kernel, ordered, real, resolution, squarable

MAX_ROWS = 200_000
MAX_CELLS = 1_000_000
MAX_LEVELS = 12  # At most 66 pairwise contrasts, matching the lab's group limit.
MAX_FAMILY = 10_000


def _science():
    """Load optional inference dependencies only when inference is requested."""
    from .registry import require_inference
    require_inference()
    import numpy as np
    from scipy import stats

    return np, stats


def _inference(fn):
    """Run on the pinned runtime with floating-point errors raised instead of propagated."""
    parameters = signature(fn)

    @kernel
    def checked(*args, **kwargs):
        np, _ = _science()
        with np.errstate(over="raise", invalid="raise", divide="raise", under="ignore"):
            return fn(*args, **kwargs)

    @wraps(fn)
    def call(*args, **kwargs):
        parameters.bind(*args, **kwargs)  # A wrong signature stays a TypeError, as in every other kernel.
        return checked(*args, **kwargs)
    return call


def _constant(values, scale):
    """Whether variation is absent or only binary64 rounding of the measurements."""
    return max(values) - min(values) <= resolution(scale)


@kernel
def holm(p_values: Sequence[float], *, family: Sequence[str]) -> list[float]:
    """Holm-adjust a declared family, returning values in the original order."""
    ordered(p_values, "P values")
    ordered(family, "The family")
    if len(p_values) > MAX_FAMILY or len(family) > MAX_FAMILY:
        raise Refusal("LIMIT_EXCEEDED", f"A Holm family may contain at most {MAX_FAMILY} tests.")
    p = [real(x, "P value") for x in p_values]
    if len(p) != len(family) or any(not isinstance(x, str) or not x.strip() for x in family) or len(set(family)) != len(family):
        raise Refusal("INVALID_INPUT", "Declare one distinct name for every test in the family.")
    if any(not 0 <= x <= 1 for x in p):
        raise Refusal("INVALID_INPUT", "P values must be finite and between zero and one.")
    adjusted, previous = [0.0] * len(p), 0.0
    for i, index in enumerate(sorted(range(len(p)), key=p.__getitem__)):
        previous = max(previous, min(1.0, (len(p) - i) * p[index]))
        adjusted[index] = previous
    return adjusted


def _value(x):
    if x is None:
        return None
    if isinstance(x, Real) and isnan(x):
        return None
    value = real(x)
    if abs(value) > 1e100:
        raise Refusal("NUMERIC_RANGE", "Measurement magnitude exceeds the supported numerical range.")
    return value


def _subjects(subjects, n):
    ordered(subjects, "Subjects")
    if len(subjects) != n or any(not isinstance(s, (str, int)) or isinstance(s, bool) or not str(s).strip() for s in subjects):
        raise Refusal("INVALID_INPUT", "Every row needs an identified independent subject.")


def _cells(values, subjects, conditions):
    """Average repeated observations per person and condition."""
    ordered(values)
    ordered(conditions, "Conditions")
    if len(values) != len(subjects) or len(values) != len(conditions):
        raise Refusal("INVALID_INPUT", "Values, subjects and conditions must have the same length.")
    _subjects(subjects, len(values))
    cells = {}
    for row, subject, condition in zip(values, subjects, conditions):
        if not isinstance(condition, str) or not condition.strip():
            raise Refusal("INVALID_INPUT", "Each condition needs a name.")
        cell = cells.setdefault(subject, {}).setdefault(condition, [])
        if (v := _value(row)) is not None:
            cell.append(v)
    return {s: {c: sum(v) / len(v) for c, v in row.items() if v} for s, row in cells.items()}


def _pair(a, b, np, stats):
    """Paired b−a, with both difference-SD and average-variance-SD effects."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    d, n = b - a, len(a)
    if n < 3:
        raise Refusal("INSUFFICIENT_DATA", "At least three complete pairs are required.")
    if _constant(d.tolist(), [*a.tolist(), *b.tolist()]):
        raise Refusal("DEGENERATE_DATA", "Paired differences must vary beyond rounding.")
    squarable(d.tolist())
    mean, sd = float(d.mean()), float(d.std(ddof=1))
    df, correction = n - 1, 1 - 3 / (4 * n - 5)
    half = float(stats.t.ppf(.975, df) * sd / np.sqrt(n))
    dz = correction * mean / sd
    # The pivot is t with noncentrality sqrt(n) * population mean / SD.
    # The finite-sample correction belongs only to the point estimator.
    from scipy.optimize import brentq
    root = float(np.sqrt(n))
    observed = root * mean / sd
    difference_ci = None
    if abs(observed) < 1e4:
        # Reflect negative t. For t >= 0 the CDF at nc=-2 is at least
        # Phi(2) > .975. Avoid unstable evaluation deep in the opposite tail.
        def endpoint(tail):
            def residual(nc):
                return stats.nct.cdf(abs(observed), df, nc) - tail

            nc = brentq(residual, -2., 4. + 3. * abs(observed))
            if not abs(residual(nc)) <= 1e-10:
                raise ValueError("Unresolved noncentral t quantile")
            return nc / root

        try:
            low, high = endpoint(.975), endpoint(.025)
            difference_ci = [low, high] if observed >= 0 else [-high, -low]
        except (ValueError, RuntimeError, FloatingPointError):
            pass  # A failed inversion cannot invalidate a finite point estimate.
    rms = float(np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2))
    # The RMS-SD variant is a distinct estimand. Its original source requires
    # five pairs, so it is withheld for smaller samples.
    dav = correction * mean / rms if n >= 5 and rms > 0 else None
    av_se = None
    if dav is not None and n >= 12:
        va, vb, cov = a.var(ddof=1), b.var(ddof=1), np.cov(a, b, ddof=1)[0, 1]
        v = (va + vb) / 2
        # Delta method under bivariate normality, retaining within-person covariance.
        av_se = float(correction * np.sqrt(sd**2 / (n * v) + mean**2 * (va**2 + vb**2 + 2 * cov**2) / (8 * (n - 1) * v**3)))
    # The signed-rank test drops zero differences, so a rounding-only difference must be zero.
    ranked = np.array([0 if abs(v) <= resolution(pair) else v for v, *pair in zip(d.tolist(), a.tolist(), b.tolist())])
    rank_method = "exact" if n <= 50 and np.all(ranked != 0) and len(np.unique(abs(ranked))) == n else "approx"
    return dict(n=n, df=df, difference=mean, ci=[mean - half, mean + half],
                p=float(stats.ttest_1samp(d, 0).pvalue),
                signed_rank_p=float(stats.wilcoxon(ranked, zero_method="wilcox", method=rank_method, correction=True).pvalue),
                difference_sd=sd, rms_sd=rms, correction=correction,
                g_difference=dz, g_difference_ci=difference_ci,
                g_rms=dav, g_rms_ci=[dav - 1.96 * av_se, dav + 1.96 * av_se] if av_se is not None else None)


@_inference
def paired_change(before: Sequence[float | None], after: Sequence[float | None], *, subjects: Sequence[str]) -> dict:
    """After minus before. Repeated rows are averaged within person and condition."""
    ordered(before)
    ordered(after)
    if len(before) > MAX_ROWS:
        raise Refusal("LIMIT_EXCEEDED", f"At most {MAX_ROWS} paired rows are supported.")
    ordered(subjects, "Subjects")
    if len(before) != len(after) or len(before) != len(subjects):
        raise Refusal("INVALID_INPUT", "Before, after and subjects must have the same length.")
    cells = _cells([*before, *after], [*subjects, *subjects],
                   ["before"] * len(before) + ["after"] * len(after))
    complete = [s for s, row in cells.items() if "before" in row and "after" in row]
    kept = set(complete)
    np, stats = _science()
    result = _pair([cells[s]["before"] for s in complete], [cells[s]["after"] for s in complete], np, stats)
    return result | dict(subjects=complete, excluded=[s for s in cells if s not in kept],
                         direction="after minus before", effect_intervals="pointwise 95%: noncentral t for difference SD, delta normal for RMS only at n >= 12")


def _welch(groups, np, stats):
    n = np.array([len(g) for g in groups])
    means = np.array([g.mean() for g in groups])
    w = np.array([len(g) / g.var(ddof=1) for g in groups])
    k = len(groups)
    centre = (w * means).sum() / w.sum()
    slack = (((1 - w / w.sum()) ** 2) / (n - 1)).sum()
    f = (w * (means - centre) ** 2).sum() / (k - 1) / (1 + 2 * (k - 2) * slack / (k * k - 1))
    df = (k * k - 1) / (3 * slack)
    return dict(statistic=float(f), df=[k - 1, float(df)], p=float(stats.f.sf(f, k - 1, df)))


def _independent(a, b, k, np, stats):
    n, m = len(a), len(b)
    delta = float(b.mean() - a.mean())
    va, vb = a.var(ddof=1) / n, b.var(ddof=1) / m
    df = float((va + vb) ** 2 / (va * va / (n - 1) + vb * vb / (m - 1)))
    se = float(np.sqrt(va + vb))
    half = float(stats.t.ppf(.975, df) * se)
    pooled = float(np.sqrt(((n - 1) * a.var(ddof=1) + (m - 1) * b.var(ddof=1)) / (n + m - 2)))
    g = delta / pooled * (1 - 3 / (4 * (n + m) - 9))
    gse = float(np.sqrt((n + m) / (n * m) + g * g / (2 * (n + m))))
    if k > 2:
        q = abs(delta) / (se / np.sqrt(2))
        ghp = float(stats.studentized_range.sf(q, k, df))
        ghhalf = float(stats.studentized_range.ppf(.95, k, df) * se / np.sqrt(2))
    else:
        ghp, ghhalf = None, None
    rank_method = "exact" if max(n, m) < 50 and len(np.unique(np.concatenate((a, b)))) == n + m else "asymptotic"
    return dict(n=[n, m], difference=delta, df=df, ci=[delta - half, delta + half],
                p=float(2 * stats.t.sf(abs(delta / se), df)), g_pooled=g,
                g_pooled_ci=[g - 1.96 * gse, g + 1.96 * gse],
                rank_p=float(stats.mannwhitneyu(b, a, method=rank_method, use_continuity=True).pvalue),
                games_howell_p=ghp,
                games_howell_ci=[delta - ghhalf, delta + ghhalf] if ghhalf is not None else None)


@_inference
def compare_groups(values: Sequence[float | None], groups: Sequence[str], *, subjects: Sequence[str]) -> dict:
    """Compare independent groups after averaging repeated person/group cells."""
    if len(values) > MAX_ROWS:
        raise Refusal("LIMIT_EXCEEDED", f"At most {MAX_ROWS} group rows are supported.")
    cells = _cells(values, subjects, groups)
    if not 2 <= len(set(groups)) <= MAX_LEVELS:
        raise Refusal("INVALID_INPUT", f"Provide between 2 and {MAX_LEVELS} groups.")
    membership = {}
    for subject, group in zip(subjects, groups):
        if subject in membership and membership[subject] != group:
            raise Refusal("PAIRING_MISMATCH", "Independent groups must not share subjects. Use repeated measures.")
        membership[subject] = group
    levels, excluded = {}, []
    for subject, row in cells.items():
        if len(row) > 1:
            raise Refusal("PAIRING_MISMATCH", "Independent groups must not share subjects. Use repeated measures.")
        if not row:
            excluded.append(subject)
        else:
            group, value = next(iter(row.items()))
            levels.setdefault(group, []).append(value)
    np, stats = _science()
    names = sorted(levels)
    if set(names) != set(groups):
        raise Refusal("INSUFFICIENT_DATA", "Every declared group needs observed measurements.")
    samples = [np.asarray(levels[g], dtype=float) for g in names]
    if any(len(g) < 3 for g in samples):
        raise Refusal("INSUFFICIENT_DATA", "Each independent group needs three subjects.")
    if any(_constant(g.tolist(), g.tolist()) for g in samples):
        raise Refusal("DEGENERATE_DATA", "Each independent group needs spread beyond rounding.")
    for g in samples:
        squarable(g.tolist())
    pairs = [dict(groups=[names[i], names[j]], **_independent(samples[i], samples[j], len(names), np, stats))
             for i, j in combinations(range(len(names)), 2)]
    omnibus = None
    if len(names) > 2:
        rank = stats.kruskal(*samples)
        omnibus = dict(welch=_welch(samples, np, stats),
                       kruskal=dict(statistic=float(rank.statistic), df=len(names) - 1, p=float(rank.pvalue)))
    family = [dumps(p["groups"], ensure_ascii=False, separators=(",", ":")) for p in pairs]
    return dict(groups=names, pairs=pairs, omnibus=omnibus, excluded=excluded,
                rank_family=family, rank_holm=holm([p["rank_p"] for p in pairs], family=family),
                direction="second minus first", intervals="pointwise except Games–Howell")


@_inference
def repeated_measures(values: Sequence[Sequence[float | None]], *, subjects: Sequence[str],
                      conditions: Sequence[str]) -> dict:
    """Complete person-by-condition analysis with Greenhouse–Geisser and Friedman tests."""
    ordered(values)
    ordered(conditions, "Conditions")
    if len(values) > MAX_ROWS or len(values) * len(conditions) > MAX_CELLS:
        raise Refusal("LIMIT_EXCEEDED", f"At most {MAX_ROWS} rows and {MAX_CELLS} cells are supported.")
    ordered(subjects, "Subjects")
    if len(values) != len(subjects) or not 2 <= len(conditions) <= MAX_LEVELS:
        raise Refusal("INSUFFICIENT_DATA", "Provide identified rows and at least two distinct conditions.")
    if any(not isinstance(c, str) or not c for c in conditions) or len(set(conditions)) != len(conditions) or any(len(row) != len(conditions) for row in values):
        raise Refusal("INVALID_INPUT", "Every row must match the named conditions.")
    cells = _cells([v for row in values for v in ordered(row)], [s for s in subjects for _ in conditions],
                   list(conditions) * len(subjects))
    complete = [s for s, row in cells.items() if all(c in row for c in conditions)]
    kept = set(complete)
    if len(complete) < 3:
        raise Refusal("INSUFFICIENT_DATA", "At least three subjects must have all conditions.")
    np, stats = _science()
    matrix = np.array([[cells[s][c] for c in conditions] for s in complete])
    n, k = matrix.shape
    pairs = [dict(conditions=[conditions[i], conditions[j]], **_pair(matrix[:, i], matrix[:, j], np, stats))
             for i, j in combinations(range(k), 2)]
    family = [dumps(p["conditions"], ensure_ascii=False, separators=(",", ":")) for p in pairs]
    p_holm = holm([p["p"] for p in pairs], family=family)
    rank_holm = holm([p["signed_rank_p"] for p in pairs], family=family)
    omnibus = None
    if k > 2:
        col, row, grand = matrix.mean(0), matrix.mean(1, keepdims=True), matrix.mean()
        error = ((matrix - row - col + grand) ** 2).sum()
        if error <= matrix.size * resolution(matrix.ravel().tolist())**2:
            raise Refusal("DEGENERATE_DATA", "Repeated-measures residual spread is zero.")
        f = (n * ((col - grand) ** 2).sum() / (k - 1)) / (error / ((n - 1) * (k - 1)))
        covariance = np.cov(matrix.T)
        centered = covariance - covariance.mean(0) - covariance.mean(1)[:, None] + covariance.mean()
        epsilon = float(np.clip(np.trace(centered) ** 2 / ((k - 1) * (centered ** 2).sum()), 1 / (k - 1), 1))
        df1, df2 = epsilon * (k - 1), epsilon * (k - 1) * (n - 1)
        rank = stats.friedmanchisquare(*matrix.T)
        omnibus = dict(gg=dict(statistic=float(f), epsilon=epsilon, df=[df1, df2], p=float(stats.f.sf(f, df1, df2))),
                       friedman=dict(statistic=float(rank.statistic), df=k - 1, p=float(rank.pvalue)))
    return dict(n=n, subjects=complete, excluded=[s for s in cells if s not in kept],
                conditions=list(conditions), pairs=pairs, omnibus=omnibus,
                family=family, p_holm=p_holm, rank_holm=rank_holm, intervals="pointwise 95%")
