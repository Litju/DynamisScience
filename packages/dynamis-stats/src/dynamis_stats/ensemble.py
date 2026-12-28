"""Summaries of immutable runs and explicitly scoped uncertainty calculations.

Fixed designs and dependent draws are descriptive. Monte Carlo standard errors
and Student-t intervals require explicitly independent, successful replicates.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import islice
import math
from numbers import Real
import random
import sys
from statistics import mean, stdev

from ._checks import Refusal, integer, kernel, ordered, probability, real, resolution, squarable
from .descriptive import _quantile

MAX_REPLICATES = 100_000
MAX_DIMENSIONS = 32


def _name(value, label):
    if not isinstance(value, str) or not value.strip():
        raise Refusal("INVALID_INPUT", f'{label} must be a nonempty string')
    return value


def _vector(values, label):
    try:
        result = tuple(real(v, label) for v in islice(ordered(values, label), MAX_DIMENSIONS + 1))
    except TypeError as error:
        raise Refusal("INVALID_INPUT", f'{label} must be a sequence') from error
    if not 1 <= len(result) <= MAX_DIMENSIONS:
        raise Refusal("INVALID_INPUT", f'{label} must have 1–{MAX_DIMENSIONS} entries')
    return result


def _matrix(values, label):
    try:
        result = tuple(_vector(row, label) for row in islice(ordered(values, label), MAX_DIMENSIONS + 1))
    except TypeError as error:
        raise Refusal("INVALID_INPUT", f'{label} must be a matrix') from error
    if not 1 <= len(result) <= MAX_DIMENSIONS or any(len(row) != len(result[0]) for row in result):
        raise Refusal("INVALID_INPUT", f'{label} must have 1–{MAX_DIMENSIONS} equally sized rows')
    return result


def _pivoted_factor(a, sd):
    """Factor a singular semidefinite matrix, largest remaining pivot first, or refuse it.

    The factor L satisfies L Lᵀ = a, but it is not lower triangular.
    """
    n = len(a)
    scale = [s or 1.0 for s in sd]
    rest = [[a[i][j] / scale[i] / scale[j] for j in range(n)] for i in range(n)]
    lower = [[0.0] * n for _ in range(n)]
    for k in range(n):
        p = max(range(n), key=lambda i: rest[i][i])
        if rest[p][p] <= 1e-12:
            break
        root = math.sqrt(rest[p][p])
        column = [rest[i][p] / root for i in range(n)]
        for i in range(n):
            lower[i][k] = column[i] * scale[i]
            for j in range(n):
                rest[i][j] -= column[i] * column[j]
        for i in range(n):
            rest[i][p] = rest[p][i] = 0.0
    if any(abs(v) > 1e-11 for row in rest for v in row):
        raise Refusal("DEGENERATE_DATA", 'covariance must be positive semidefinite')
    return lower


def _covariance(values):
    """Validate a symmetric positive-semidefinite matrix and factor it."""
    a = _matrix(values, 'covariance')
    n = len(a)
    if len(a[0]) != n:
        raise Refusal("INVALID_INPUT", 'covariance must be square')
    if any(a[i][i] < 0 for i in range(n)):
        raise Refusal("INVALID_INPUT", 'covariance variances cannot be negative')
    # Tolerances follow each pair's own SDs, so inputs in very different units are checked equally.
    sd = [math.sqrt(a[i][i]) for i in range(n)]
    tol = [[1e-12 * u * v for v in sd] for u in sd]
    if any(abs(a[i][j] - a[j][i]) > tol[i][j] for i in range(n) for j in range(i)):
        raise Refusal("INVALID_INPUT", 'covariance must be symmetric')
    if any(sd[i] == 0 and a[i][j] for i in range(n) for j in range(n)):
        raise Refusal("DEGENERATE_DATA", 'an input without variance cannot covary')
    a = tuple(tuple(a[i][j] / 2 + a[j][i] / 2 for j in range(n)) for i in range(n))
    lower = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            residual = a[i][j] - math.fsum(lower[i][k] * lower[j][k] for k in range(j))
            if i == j:
                if residual < -tol[i][i]:
                    return a, _pivoted_factor(a, sd)
                lower[i][j] = math.sqrt(max(0.0, residual))
            elif lower[j][j]:
                lower[i][j] = residual / lower[j][j]
            elif abs(residual) > tol[i][j]:  # A near-zero pivot magnifies rounding in the given order.
                return a, _pivoted_factor(a, sd)
    return a, lower


def _representable(value):
    result = float(value)
    if value and abs(result) < sys.float_info.min:
        raise Refusal("NUMERIC_RANGE", "A propagated covariance is too small to represent.")
    return result


@kernel
def linear_covariance(jacobian, covariance):
    """Return J Σ Jᵀ for a declared local linearization (outputs × inputs)."""
    cov, _ = _covariance(covariance)
    j = _matrix(jacobian, 'jacobian')
    if len(j[0]) != len(cov):
        raise Refusal("INVALID_INPUT", 'jacobian columns must match covariance dimensions')
    if all(v == 0 or 1e-30 <= abs(v) <= 1e30 for row in (*j, *cov) for v in row):
        total, result = math.fsum, float
    else:  # Products can leave the binary64 range, so sum them exactly.
        j, cov = [[list(map(Fraction, row)) for row in matrix] for matrix in (j, cov)]
        total, result = sum, _representable
    projected = [tuple(total(x * y for x, y in zip(row, column)) for column in zip(*cov)) for row in j]
    products = [[result(total(x * y for x, y in zip(row, right))) for right in j] for row in projected]
    def noise(p, q):  # Rounding error is far below 1e-14 of the summed term sizes.
        return 1e-14 * sum(abs(j[p][k] * v * j[q][m]) for k, row in enumerate(cov) for m, v in enumerate(row))

    for i in range(len(j)):
        if products[i][i] > noise(i, i):
            continue
        # This variance is zero within rounding, so its covariances must be as well.
        if any(max(abs(products[i][k]), abs(products[k][i])) > noise(i, k) for k in range(len(j))):
            raise Refusal("NUMERIC_RANGE", "An output variance cancels to rounding error, but its covariance does not.")
        for k in range(len(j)):
            products[i][k] = products[k][i] = 0.0
    return tuple(map(tuple, products))


def _probabilities(values):
    p = _vector(values, 'quantile probability')
    if any(not 0 <= v <= 1 for v in p) or len(set(p)) != len(p):
        raise Refusal("INVALID_INPUT", 'quantile probabilities must be distinct and between 0 and 1')
    return p


@dataclass(frozen=True)
class RunSummary:
    design_id: str
    model_revision: str
    replicate_id: str
    seed: int | None
    value: float | None
    sampling: str = 'fixed'  # fixed, iid, or dependent
    status: str = 'ok'       # ok or failed


@dataclass(frozen=True)
class EnsembleSummary:
    design_id: str
    model_revision: str
    sampling: str
    count: int
    successful: int
    failed_replicates: tuple[str, ...]
    mean: float | None
    sd: float | None
    quantiles: tuple[tuple[float, float], ...]
    mcse: float | None
    mean_interval: tuple[float, float] | None
    interval_reason: str | None


def _runs(runs):
    try:
        rows = tuple(islice(runs, MAX_REPLICATES + 1))
    except TypeError as error:
        raise Refusal("INVALID_INPUT", 'provide nonempty RunSummary records') from error
    if len(rows) > MAX_REPLICATES:
        raise Refusal("LIMIT_EXCEEDED", f'At most {MAX_REPLICATES:,} runs may be summarized at once')
    if not rows or any(not isinstance(r, RunSummary) for r in rows):
        raise Refusal("INVALID_INPUT", 'provide nonempty RunSummary records')
    first = rows[0]
    seen, seeds = set(), set()
    for r in rows:
        for label in ('design_id', 'model_revision', 'replicate_id'):
            _name(getattr(r, label), label)
        if (r.design_id, r.model_revision, r.sampling) != (first.design_id, first.model_revision, first.sampling):
            raise Refusal("INVALID_INPUT", 'summarize one design, model revision and sampling scheme at a time')
        if r.sampling not in ('fixed', 'iid', 'dependent') or r.status not in ('ok', 'failed'):
            raise Refusal("INVALID_INPUT", 'invalid sampling scheme or run status')
        if r.replicate_id in seen:
            raise Refusal("PAIRING_MISMATCH", 'duplicate replicate identity')
        seen.add(r.replicate_id)
        if r.seed is not None:
            integer(r.seed)
        if r.sampling == 'iid' and (r.seed is None or r.seed in seeds):
            raise Refusal("INVALID_INPUT", 'IID replicates require distinct explicit seeds')
        seeds.add(r.seed)
        if r.status == 'ok':
            real(r.value, 'run value')
        elif r.value is not None:
            raise Refusal("INVALID_INPUT", 'failed runs must not have a value')
    return tuple(replace(r, seed=int(r.seed)) if type(r.seed) is float else r for r in rows)


@kernel
def summarize_ensemble(runs, *, quantiles=(0.025, 0.5, 0.975), confidence=0.95):
    """Describe successful runs; retain failures and withhold IID intervals on failure.

    The interval estimates the replicate mean under IID assumptions, not a
    prediction interval. Quantiles describe successful values only.
    """
    return _summarize(_runs(runs), quantiles, confidence)


def _summarize(rows, quantiles, confidence, noise=0.0):
    probs = _probabilities(quantiles)
    confidence = probability(confidence)
    values = sorted(float(r.value) for r in rows if r.status == 'ok')
    failed = tuple(r.replicate_id for r in rows if r.status == 'failed')
    avg = mean(values) if values else None
    sd = stdev(values) if len(values) >= 2 else None
    mcse = sd / math.sqrt(len(values)) if rows[0].sampling == 'iid' and sd is not None and not failed else None
    interval = None
    reason = 'A complete set of at least two independent replicates is required.'
    if mcse is not None and max(values) - min(values) <= max(noise, resolution(values)):
        reason = 'Replicates do not vary beyond rounding.'
    elif mcse is not None:
        try:
            from .registry import require_inference
            require_inference()
            from scipy.stats import t
        except ImportError:
            reason = 'Student-t bounds require the optional pinned inference runtime.'
        else:
            half = float(t.isf((1 - confidence) / 2, len(values) - 1)) * mcse
            interval = (avg - half, avg + half)
            reason = None
    return EnsembleSummary(rows[0].design_id, rows[0].model_revision, rows[0].sampling,
                           len(rows), len(values), failed, avg, sd,
                           tuple((p, _quantile(values, p)) for p in probs) if values else (), mcse, interval, reason)


@dataclass(frozen=True)
class PairedContrast:
    left_design: str
    right_design: str
    pairs: tuple[tuple[str, int | None, float | None], ...]
    summary: EnsembleSummary


@kernel
def precision_replicates(expected_sd, half_width, *, maximum, confidence=0.95):
    """Smallest independent sample giving the planned Student-t half-width."""
    sd = real(expected_sd, 'planning SD')
    target = real(half_width, 'half width')
    level = probability(confidence)
    maximum = integer(maximum)
    if sd <= 0 or target <= 0 or not 2 <= maximum <= MAX_REPLICATES:
        raise Refusal("INVALID_INPUT", 'Require positive inputs, valid confidence, and an approved replicate maximum')
    try:
        from .registry import require_inference
        require_inference()
        from scipy.stats import t
    except ImportError as error:
        raise ImportError('Precision planning requires the optional pinned inference runtime') from error

    def width(n):
        return float(t.isf((1 - level) / 2, n - 1)) * sd / math.sqrt(n)

    if width(maximum) > target:
        raise Refusal("LIMIT_EXCEEDED", 'The approved replicate maximum cannot achieve the requested precision')
    lo, hi = 2, maximum
    while lo < hi:
        mid = (lo + hi) // 2
        if width(mid) <= target:
            hi = mid
        else:
            lo = mid + 1
    return dict(replicates=lo, expected_half_width=width(lo), confidence=level)


@kernel
def compare_designs(left, right, *, quantiles=(0.025, 0.5, 0.975), confidence=0.95):
    """Right minus left for matching replicate IDs and seeds of the same revision."""
    left, right = _runs(left), _runs(right)
    a, b = left[0], right[0]
    if a.design_id == b.design_id or a.model_revision != b.model_revision or a.sampling != b.sampling:
        raise Refusal("PAIRING_MISMATCH", 'contrast requires distinct designs with the same revision and sampling scheme')
    by_id = {r.replicate_id: r for r in right}
    if set(by_id) != {r.replicate_id for r in left}:
        raise Refusal("PAIRING_MISMATCH", 'paired designs require identical replicate identities')
    pairs, differences = [], []
    for r in left:
        other = by_id[r.replicate_id]
        if r.seed != other.seed:
            raise Refusal("PAIRING_MISMATCH", 'paired designs require matching seeds')
        delta = other.value-r.value if r.status == other.status == 'ok' else None
        pairs.append((r.replicate_id, r.seed, delta))
        differences.append(RunSummary(f'{b.design_id} - {a.design_id}', a.model_revision, r.replicate_id,
                                      r.seed, delta, a.sampling, 'ok' if delta is not None else 'failed'))
    return PairedContrast(a.design_id, b.design_id, tuple(pairs),
                          _summarize(_runs(differences), quantiles, confidence,
                                     resolution([r.value for r in (*left, *right) if r.status == 'ok'] or [0.0])))


@kernel
def additive_sobol(coefficients, bounds):
    """Exact first/total indices for a linear additive model of independent uniforms."""
    coefficients = _vector(coefficients, 'coefficients')
    bounds = _matrix(bounds, 'bounds')
    if len(bounds) != len(coefficients) or any(len(b) != 2 or b[1] < b[0] for b in bounds):
        raise Refusal("INVALID_INPUT", 'one increasing [lower, upper] bound is required per coefficient')
    widths = tuple(c * (hi-lo) for c, (lo, hi) in zip(coefficients, bounds))
    variances = tuple(w * w / 12 for w in widths)
    total = math.fsum(variances)
    if not math.isfinite(total) or total <= 0:
        raise Refusal("DEGENERATE_DATA", 'output variance must be positive and finite')
    indices = tuple(v / total for v in variances)
    return dict(variance=total, first=indices, total=indices)


@kernel
def propagate_normal(function, means, covariance, *, seed, draws=10000, quantiles=(0.025, 0.5, 0.975)):
    """Seeded IID propagation of jointly normal inputs through a deterministic function.

    Returns sample moments and marginal quantiles. This is a distributional
    assumption, not a device calibration or a validated model discrepancy.
    """
    mu = _vector(means, 'means')
    cov, lower = _covariance(covariance)
    probs = _probabilities(quantiles)
    if len(mu) != len(cov) or not callable(function):
        raise Refusal("INVALID_INPUT", 'means and covariance must match and function must be callable')
    seed, draws = integer(seed), integer(draws)
    if not 2 <= draws <= 100000:
        raise Refusal("INVALID_INPUT", 'provide an integer seed and 2–100000 draws')
    rng = random.Random(seed)
    columns = []
    for _ in range(draws):
        z = [rng.gauss(0, 1) for _ in mu]
        point = tuple(mu[i] + math.fsum(lower[i][k]*z[k] for k in range(len(mu))) for i in range(len(mu)))
        value = function(point)
        result = (real(value, 'function output'),) if isinstance(value, Real) else _vector(value, 'function output')
        if not columns:
            columns = [[] for _ in result]
        if len(result) != len(columns):
            raise Refusal("INVALID_INPUT", 'function output dimension changed')
        for column, v in zip(columns, result):
            column.append(v)
    for column in columns:
        squarable(column)
    averages = tuple(mean(c) for c in columns)
    output_cov = tuple(tuple(math.fsum((x-averages[i])*(y-averages[j]) for x,y in zip(a,b))/(draws-1)
                             for j,b in enumerate(columns)) for i,a in enumerate(columns))
    sorted_columns = [sorted(c) for c in columns]
    return dict(seed=seed, draws=draws, mean=averages, covariance=output_cov,
                quantiles=tuple((p, tuple(_quantile(c, p) for c in sorted_columns)) for p in probs))


@dataclass(frozen=True)
class RefinementLevel:
    step: float
    value: float
    event: str
    model_revision: str


@kernel
def refinement_order(levels):
    """Observed order from three comparable, equally refined step sizes."""
    try:
        levels = tuple(islice(levels, 4))
    except TypeError as error:
        raise Refusal("INSUFFICIENT_DATA", 'exactly three refinement levels are required') from error
    if len(levels) != 3 or any(not isinstance(v, RefinementLevel) for v in levels):
        raise Refusal("INSUFFICIENT_DATA", 'exactly three refinement levels are required')
    for v in levels:
        _name(v.event, 'event')
        _name(v.model_revision, 'model revision')
    if len({(v.event, v.model_revision) for v in levels}) != 1:
        raise Refusal("PAIRING_MISMATCH", 'refinement events and model revisions must match')
    h = tuple(real(v.step, 'step') for v in levels)
    y = tuple(real(v.value, 'value') for v in levels)
    if not h[0] > h[1] > h[2] > 0:
        raise Refusal("INVALID_INPUT", 'steps must be positive and strictly decreasing')
    ratio = h[0]/h[1]
    if not math.isfinite(ratio) or ratio <= 1 or not math.isclose(ratio, h[1]/h[2], rel_tol=1e-10):
        raise Refusal("INVALID_INPUT", 'step refinement ratios must match')
    d1, d2 = y[0]-y[1], y[1]-y[2]
    if min(abs(d1), abs(d2)) <= 2 * resolution(y):
        raise Refusal("DEGENERATE_DATA", 'refinement differences are unresolved at roundoff')
    if (d1 > 0) != (d2 > 0):
        raise Refusal("DEGENERATE_DATA", 'refinement must be monotone')
    order = math.log(abs(d1/d2)) / math.log(ratio)
    if not math.isfinite(order) or order <= 0:
        raise Refusal("DEGENERATE_DATA", 'refinement does not show decreasing error')
    return dict(order=order, ratio=ratio, differences=(d1, d2), event=levels[0].event,
                model_revision=levels[0].model_revision)
