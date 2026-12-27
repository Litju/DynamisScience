"""Summaries of immutable runs and explicitly scoped uncertainty calculations.

Fixed designs and dependent draws are descriptive. Monte Carlo standard errors
and Student-t intervals require explicitly independent, successful replicates.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import islice
import math
from numbers import Real
import random
from statistics import mean, stdev

from .descriptive import _quantile

MAX_REPLICATES = 100_000
MAX_DIMENSIONS = 32


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f'{label} must be finite')
    try:
        value = float(value)
    except OverflowError as error:
        raise ValueError(f'{label} must be finite') from error
    if not math.isfinite(value):
        raise ValueError(f'{label} must be finite')
    return value


def _name(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} must be a nonempty string')
    return value


def _vector(values, label):
    try:
        result = tuple(_number(v, label) for v in islice(values, MAX_DIMENSIONS + 1))
    except TypeError as error:
        raise ValueError(f'{label} must be a sequence') from error
    if not 1 <= len(result) <= MAX_DIMENSIONS:
        raise ValueError(f'{label} must have 1–{MAX_DIMENSIONS} entries')
    return result


def _matrix(values, label):
    try:
        result = tuple(_vector(row, label) for row in islice(values, MAX_DIMENSIONS + 1))
    except TypeError as error:
        raise ValueError(f'{label} must be a matrix') from error
    if not 1 <= len(result) <= MAX_DIMENSIONS or any(len(row) != len(result[0]) for row in result):
        raise ValueError(f'{label} must have 1–{MAX_DIMENSIONS} equally sized rows')
    return result


def _covariance(values):
    """Validate a symmetric positive-semidefinite matrix and factor it."""
    a = _matrix(values, 'covariance')
    n = len(a)
    if n > 32 or len(a[0]) != n:
        raise ValueError('covariance must be square, with at most 32 inputs')
    scale = max(abs(v) for row in a for v in row)
    tol = 1e-12 * scale
    if any(a[i][i] < 0 for i in range(n)):
        raise ValueError('covariance variances cannot be negative')
    if any(abs(a[i][j] - a[j][i]) > tol for i in range(n) for j in range(i)):
        raise ValueError('covariance must be symmetric')
    a = tuple(tuple(a[i][j] / 2 + a[j][i] / 2 for j in range(n)) for i in range(n))
    lower = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            residual = a[i][j] - math.fsum(lower[i][k] * lower[j][k] for k in range(j))
            if i == j:
                if residual < -tol:
                    raise ValueError('covariance must be positive semidefinite')
                lower[i][j] = math.sqrt(max(0.0, residual))
            elif lower[j][j]:
                lower[i][j] = residual / lower[j][j]
            elif abs(residual) > tol:
                raise ValueError('covariance must be positive semidefinite')
    return a, lower


def linear_covariance(jacobian, covariance):
    """Return J Σ Jᵀ for a declared local linearization (outputs × inputs)."""
    cov, _ = _covariance(covariance)
    j = _matrix(jacobian, 'jacobian')
    if len(j[0]) != len(cov):
        raise ValueError('jacobian columns must match covariance dimensions')
    projected = [tuple(math.fsum(x * y for x, y in zip(row, column)) for column in zip(*cov)) for row in j]
    return tuple(tuple(math.fsum(x * y for x, y in zip(row, right)) for right in j) for row in projected)


def _probabilities(values):
    p = _vector(values, 'quantile probability')
    if any(not 0 <= v <= 1 for v in p) or len(set(p)) != len(p):
        raise ValueError('quantile probabilities must be distinct and between 0 and 1')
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
        raise ValueError('provide nonempty RunSummary records') from error
    if len(rows) > MAX_REPLICATES:
        raise ValueError(f'At most {MAX_REPLICATES:,} runs may be summarized at once')
    if not rows or any(not isinstance(r, RunSummary) for r in rows):
        raise ValueError('provide nonempty RunSummary records')
    first = rows[0]
    seen, seeds = set(), set()
    for r in rows:
        for label in ('design_id', 'model_revision', 'replicate_id'):
            _name(getattr(r, label), label)
        if (r.design_id, r.model_revision, r.sampling) != (first.design_id, first.model_revision, first.sampling):
            raise ValueError('summarize one design, model revision and sampling scheme at a time')
        if r.sampling not in ('fixed', 'iid', 'dependent') or r.status not in ('ok', 'failed'):
            raise ValueError('invalid sampling scheme or run status')
        if r.replicate_id in seen:
            raise ValueError('duplicate replicate identity')
        seen.add(r.replicate_id)
        if r.seed is not None and (type(r.seed) is not int):
            raise ValueError('seed must be an integer or None')
        if r.sampling == 'iid' and (r.seed is None or r.seed in seeds):
            raise ValueError('IID replicates require distinct explicit seeds')
        seeds.add(r.seed)
        if r.status == 'ok':
            _number(r.value, 'run value')
        elif r.value is not None:
            raise ValueError('failed runs must not have a value')
    return rows


def summarize_ensemble(runs, *, quantiles=(0.025, 0.5, 0.975), confidence=0.95):
    """Describe successful runs; retain failures and withhold IID intervals on failure.

    The interval estimates the replicate mean under IID assumptions, not a
    prediction interval. Quantiles describe successful values only.
    """
    rows = _runs(runs)
    probs = _probabilities(quantiles)
    confidence = _number(confidence, 'confidence')
    if not 0 < confidence < 1:
        raise ValueError('confidence must be between 0 and 1')
    values = sorted(float(r.value) for r in rows if r.status == 'ok')
    failed = tuple(r.replicate_id for r in rows if r.status == 'failed')
    avg = mean(values) if values else None
    sd = stdev(values) if len(values) >= 2 else None
    mcse = sd / math.sqrt(len(values)) if rows[0].sampling == 'iid' and sd is not None and not failed else None
    interval = None
    reason = 'A complete set of at least two independent replicates is required.'
    if mcse is not None:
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


def precision_replicates(expected_sd, half_width, *, maximum, confidence=0.95):
    """Smallest independent sample giving the planned Student-t half-width."""
    sd = _number(expected_sd, 'planning SD')
    target = _number(half_width, 'half width')
    level = _number(confidence, 'confidence')
    if sd <= 0 or target <= 0 or type(maximum) is not int or not 2 <= maximum <= MAX_REPLICATES or not 0 < level < 1:
        raise ValueError('Require positive inputs, valid confidence, and an approved replicate maximum')
    try:
        from .registry import require_inference
        require_inference()
        from scipy.stats import t
    except ImportError as error:
        raise ImportError('Precision planning requires the optional pinned inference runtime') from error

    def width(n):
        return float(t.isf((1 - level) / 2, n - 1)) * sd / math.sqrt(n)

    if width(maximum) > target:
        raise ValueError('The approved replicate maximum cannot achieve the requested precision')
    lo, hi = 2, maximum
    while lo < hi:
        mid = (lo + hi) // 2
        if width(mid) <= target:
            hi = mid
        else:
            lo = mid + 1
    return dict(replicates=lo, expected_half_width=width(lo), confidence=level)


def compare_designs(left, right, *, quantiles=(0.025, 0.5, 0.975), confidence=0.95):
    """Right minus left for matching replicate IDs and seeds of the same revision."""
    left, right = _runs(left), _runs(right)
    a, b = left[0], right[0]
    if a.design_id == b.design_id or a.model_revision != b.model_revision or a.sampling != b.sampling:
        raise ValueError('contrast requires distinct designs with the same revision and sampling scheme')
    by_id = {r.replicate_id: r for r in right}
    if set(by_id) != {r.replicate_id for r in left}:
        raise ValueError('paired designs require identical replicate identities')
    pairs, differences = [], []
    for r in left:
        other = by_id[r.replicate_id]
        if r.seed != other.seed:
            raise ValueError('paired designs require matching seeds')
        delta = other.value-r.value if r.status == other.status == 'ok' else None
        pairs.append((r.replicate_id, r.seed, delta))
        differences.append(RunSummary(f'{b.design_id} - {a.design_id}', a.model_revision, r.replicate_id,
                                      r.seed, delta, a.sampling, 'ok' if delta is not None else 'failed'))
    return PairedContrast(a.design_id, b.design_id, tuple(pairs),
                          summarize_ensemble(differences, quantiles=quantiles, confidence=confidence))


def additive_sobol(coefficients, bounds):
    """Exact first/total indices for a linear additive model of independent uniforms."""
    coefficients = _vector(coefficients, 'coefficients')
    bounds = _matrix(bounds, 'bounds')
    if len(bounds) != len(coefficients) or any(len(b) != 2 or b[1] < b[0] for b in bounds):
        raise ValueError('one increasing [lower, upper] bound is required per coefficient')
    widths = tuple(c * (hi-lo) for c, (lo, hi) in zip(coefficients, bounds))
    variances = tuple(w * w / 12 for w in widths)
    total = math.fsum(variances)
    if not math.isfinite(total) or total <= 0:
        raise ValueError('output variance must be positive and finite')
    indices = tuple(v / total for v in variances)
    return dict(variance=total, first=indices, total=indices)


def propagate_normal(function, means, covariance, *, seed, draws=10000, quantiles=(0.025, 0.5, 0.975)):
    """Seeded IID propagation of jointly normal inputs through a deterministic function.

    Returns sample moments and marginal quantiles. This is a distributional
    assumption, not a device calibration or a validated model discrepancy.
    """
    mu = _vector(means, 'means')
    cov, lower = _covariance(covariance)
    probs = _probabilities(quantiles)
    if len(mu) != len(cov) or not callable(function):
        raise ValueError('means and covariance must match and function must be callable')
    if type(seed) is not int or type(draws) is not int or not 2 <= draws <= 100000:
        raise ValueError('provide an integer seed and 2–100000 draws')
    rng = random.Random(seed)
    columns = []
    for _ in range(draws):
        z = [rng.gauss(0, 1) for _ in mu]
        point = tuple(mu[i] + math.fsum(lower[i][k]*z[k] for k in range(i+1)) for i in range(len(mu)))
        value = function(point)
        result = (_number(value, 'function output'),) if isinstance(value, Real) else _vector(value, 'function output')
        if not columns:
            columns = [[] for _ in result]
        if len(result) != len(columns):
            raise ValueError('function output dimension changed')
        for column, v in zip(columns, result):
            column.append(v)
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


def refinement_order(levels):
    """Observed order from three comparable, equally refined step sizes."""
    try:
        levels = tuple(islice(levels, 4))
    except TypeError as error:
        raise ValueError('exactly three refinement levels are required') from error
    if len(levels) != 3 or any(not isinstance(v, RefinementLevel) for v in levels):
        raise ValueError('exactly three refinement levels are required')
    for v in levels:
        _name(v.event, 'event')
        _name(v.model_revision, 'model revision')
    if len({(v.event, v.model_revision) for v in levels}) != 1:
        raise ValueError('refinement events and model revisions must match')
    h = tuple(_number(v.step, 'step') for v in levels)
    y = tuple(_number(v.value, 'value') for v in levels)
    if not h[0] > h[1] > h[2] > 0:
        raise ValueError('steps must be positive and strictly decreasing')
    ratio = h[0]/h[1]
    if not math.isfinite(ratio) or ratio <= 1 or not math.isclose(ratio, h[1]/h[2], rel_tol=1e-10):
        raise ValueError('step refinement ratios must match')
    d1, d2 = y[0]-y[1], y[1]-y[2]
    resolution = 16 * math.ulp(max(map(abs, y)))
    if min(abs(d1), abs(d2)) <= resolution:
        raise ValueError('refinement differences are unresolved at roundoff')
    if (d1 > 0) != (d2 > 0):
        raise ValueError('refinement must be monotone')
    order = math.log(abs(d1/d2)) / math.log(ratio)
    if not math.isfinite(order) or order <= 0:
        raise ValueError('refinement does not show decreasing error')
    return dict(order=order, ratio=ratio, differences=(d1, d2), event=levels[0].event,
                model_revision=levels[0].model_revision)
