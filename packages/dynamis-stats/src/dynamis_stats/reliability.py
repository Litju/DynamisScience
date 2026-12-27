"""Balanced, single-measure reliability and scoped measurement change.

Rows are independent people, columns are crossed occasions or raters. Missing
cells and duplicate person/occasion records must be resolved by the caller.
Intervals assume the corresponding normal ANOVA model.
"""
from __future__ import annotations

from math import isfinite, log, sqrt
from numbers import Real
from statistics import mean, stdev

VERSION = "1.0.0"
MAX_VALUES = 200_000


def _row_values(row, remaining):
    if isinstance(row, (str, bytes)):
        raise ValueError("Measurements must be real numbers.")
    try:
        result = []
        for value in row:
            if len(result) >= remaining:
                raise ValueError("Measurement limit exceeded.")
            if isinstance(value, bool) or not isinstance(value, Real):
                raise ValueError("Measurements must be real numbers.")
            value = float(value)
            if not isfinite(value):
                raise ValueError("Measurements must be finite and complete.")
            result.append(value)
        return tuple(result)
    except (TypeError, OverflowError) as exc:
        raise ValueError("Measurements must be real numbers.") from exc


def _matrix(values):
    try:
        rows, count = [], 0
        for row in values:
            if len(rows) >= MAX_VALUES:
                raise ValueError("Measurement limit exceeded.")
            row = _row_values(row, MAX_VALUES-count)
            count += len(row)
            rows.append(row)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Expected a bounded rectangular finite numeric matrix.") from exc
    if len(rows) < 3 or len(rows[0]) < 2 or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("At least three people and two complete, balanced occasions are required.")
    if not all(isfinite(v) for row in rows for v in row):
        raise ValueError("Measurements must be finite and complete.")
    return rows


def between_person_share(values):
    """Unbalanced one-way random-intercept share of training variance.

    Each row contains one person's finite observations. The raw between-person
    component and share may be negative. No interval is estimated.
    """
    try:
        rows, count = [], 0
        for row in values:
            if len(rows) >= MAX_VALUES:
                raise ValueError("Measurement limit exceeded.")
            row = _row_values(row, MAX_VALUES-count)
            count += len(row)
            rows.append(row)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Expected bounded finite numeric groups.") from exc
    g = len(rows)
    if g < 4 or any(len(row) < 3 for row in rows):
        raise ValueError("At least four people with three observations each are required.")
    grand = sum(sum(row) for row in rows)/count
    centers = [mean(row) for row in rows]
    within = sum(sum((v-center)**2 for v in row) for row, center in zip(rows, centers))/(count-g)
    between = sum(len(row)*(center-grand)**2 for row, center in zip(rows, centers))/(g-1)
    k0 = (count-sum(len(row)**2 for row in rows)/count)/(g-1)
    component = (between-within)/k0
    total = component + within
    if total <= 0:
        raise ValueError("Training variance share is undefined without positive total variance.")
    return dict(version=VERSION, people=g, n=count, k0=k0, ms_between=between, ms_within=within,
                between_variance_raw=component, between_share=component/total, negative_component=component < 0)


def repeatability(values, *, model="consistency", confidence=0.95, interval=True):
    """Single-measure ICC(1,1), ICC(3,1), or ICC(2,1), and ANOVA error.

    ``one_way`` treats occasions as interchangeable within-person replicates.
    ``consistency`` removes fixed occasion effects. ``agreement`` treats
    occasions as random. The latter F interval uses approximate denominator df.
    Set interval=False for a standard-library-only point estimate.
    """
    if model not in {"one_way", "consistency", "agreement"} or not 0 < confidence < 1:
        raise ValueError("Choose a supported ICC model and confidence between zero and one.")
    rows = _matrix(values)
    n, k = len(rows), len(rows[0])
    r = [mean(row) for row in rows]
    c = [mean(col) for col in zip(*rows)]
    g = mean(r)
    msr = k * sum((v - g) ** 2 for v in r) / (n - 1)
    msc = n * sum((v - g) ** 2 for v in c) / (k - 1)
    mse = sum((v - r[i] - c[j] + g) ** 2 for i, row in enumerate(rows) for j, v in enumerate(row)) / ((n - 1) * (k - 1))
    msw = sum((v - r[i]) ** 2 for i, row in enumerate(rows) for v in row) / (n * (k - 1))
    error = msw if model == "one_way" else mse
    denominator = msr + (k - 1) * error
    if model == "agreement":
        denominator += k * (msc - mse) / n
    if denominator <= 0:
        raise ValueError("ICC is undefined for these measurements.")
    icc = (msr - error) / denominator
    bounds, df, error_bounds = None, None, None
    te = stdev([row[1] - row[0] for row in rows]) / sqrt(2) if k == 2 else None
    if interval:
        if error <= 0 or msr <= 0:
            raise ValueError("The F interval requires positive subject and error mean squares; use interval=False for a point estimate.")
        try:
            from .registry import require_inference
            require_inference()
            from scipy.stats import chi2, f
        except ImportError as exc:
            raise ImportError("Reliability intervals require SciPy; use interval=False for point estimates.") from exc

        a = (1 - confidence) / 2
        if model == "agreement":
            # Satterthwaite approximation for random occasion agreement.
            ratio = msc / mse
            term = n * (1 + (k - 1) * icc) - k * icc
            denom = (n - 1) * k**2 * icc**2 * ratio**2 + term**2
            if denom <= 0:
                raise ValueError("Agreement interval has undefined degrees of freedom.")
            v = (k - 1) * (n - 1) * (k * icc * ratio + term)**2 / denom
            if v <= 0:
                raise ValueError("Agreement interval has undefined degrees of freedom.")
            lo_f = f.ppf(1 - a, n - 1, v)
            hi_f = f.ppf(1 - a, v, n - 1)
            lower = n * (msr - lo_f * mse) / (lo_f * (k * msc + (k*n-k-n)*mse) + n*msr)
            upper = n * (hi_f * msr - mse) / (k * msc + (k*n-k-n)*mse + n * hi_f * msr)
            df = (n - 1, v)
        else:
            d2 = n * (k - 1) if model == "one_way" else (n - 1) * (k - 1)
            ratio = msr / error
            lower_f = ratio / f.ppf(1 - a, n - 1, d2)
            upper_f = ratio * f.ppf(1 - a, d2, n - 1)
            lower, upper = (lower_f - 1) / (lower_f + k - 1), (upper_f - 1) / (upper_f + k - 1)
            df = (n - 1, d2)
        if not all(isfinite(x) for x in (lower, upper)):
            raise ValueError("The ICC interval is undefined.")
        bounds = (float(lower), float(upper))
        # Paired TE uses the variance of differences, independently of fixed shift.
        # For more occasions the residual SEM has the usual ANOVA chi-square interval.
        error_df = n - 1 if k == 2 else (n * (k - 1) if model == "one_way" else (n - 1) * (k - 1))
        error_sd = te if k == 2 else sqrt(error)
        error_bounds = (error_sd * sqrt(error_df / chi2.ppf(1-a, error_df)),
                        error_sd * sqrt(error_df / chi2.ppf(a, error_df)))
    return dict(version=VERSION, model=model, n=n, k=k, icc=icc, interval=bounds, df=df,
                confidence=confidence if interval else None, ms_subject=msr, ms_occasion=msc,
                ms_error=mse, sem=sqrt(error), typical_error=te, error_interval=error_bounds,
                error_interval_measure="typical_error" if k == 2 else "sem")


def rater_reliability(values, *, rater_ids, occasion_ids, design, model="agreement", **options):
    """Require explicit crossed inter-rater or repeated intra-rater identities."""
    rows = _matrix(values)
    raters, occasions = tuple(rater_ids), tuple(occasion_ids)
    k = len(rows[0])
    if len(raters) != k or len(occasions) != k or len(set(zip(raters, occasions))) != k:
        raise ValueError("Each column needs a unique rater/occasion identity.")
    if design == "inter" and (len(set(raters)) != k or len(set(occasions)) != 1):
        raise ValueError("Inter-rater columns must identify distinct raters at one occasion.")
    if design == "intra" and (len(set(raters)) != 1 or len(set(occasions)) != k):
        raise ValueError("Intra-rater columns must identify one rater at distinct occasions.")
    if design not in {"inter", "intra"}:
        raise ValueError("Declare inter- or intra-rater design.")
    return repeatability(rows, model=model, **options) | dict(design=design, rater_ids=raters, occasion_ids=occasions)


def error_cv(sem, grand_mean, *, ratio_scale):
    """Error CV in percent, requiring a positive ratio-scale mean."""
    if not ratio_scale or not all(isfinite(x) for x in (sem, grand_mean)) or sem < 0 or grand_mean <= 0:
        raise ValueError("Error CV requires nonnegative SEM and a positive ratio-scale mean.")
    return 100 * sem / grand_mean


def detectable_change(sem, *, confidence=0.95, second_sem=None):
    """Two independent measurement errors; defaults to equal SEMs."""
    from statistics import NormalDist

    second_sem = sem if second_sem is None else second_sem
    if not 0 < confidence < 1 or not all(isfinite(x) and x >= 0 for x in (sem, second_sem)):
        raise ValueError("SEM must be finite and nonnegative and confidence between zero and one.")
    return NormalDist().inv_cdf((1 + confidence) / 2) * sqrt(sem**2 + second_sem**2)


def meaningful_change(*, between_sd=None, sesoi=None):
    """Return cohort SWC and/or the separately declared practical threshold."""
    if between_sd is None and sesoi is None:
        raise ValueError("Supply between-person SD or a declared SESOI.")
    if any(not isfinite(x) or x < 0 for x in (between_sd, sesoi) if x is not None):
        raise ValueError("Threshold inputs must be finite and nonnegative.")
    return dict(swc=None if between_sd is None else 0.2 * between_sd, sesoi=sesoi)


def scoped_change(change, *, sem, reference_scope, comparison_scope, sesoi=None, confidence=0.95, second_sem=None):
    """Compare a signed change with noise and a separate practical threshold.

    Scope should identify outcome, units, protocol, population and measurement schedule.
    """
    if not reference_scope or reference_scope != comparison_scope or not isfinite(change):
        raise ValueError("Change requires finite values and matching, declared measurement scopes.")
    if sesoi is not None:
        meaningful_change(sesoi=sesoi)
    mdc = detectable_change(sem, confidence=confidence, second_sem=second_sem)
    return dict(change=change, mdc=mdc, exceeds_noise=abs(change) > mdc,
                change_interval=(change-mdc, change+mdc),
                sesoi=sesoi, exceeds_practical=None if sesoi is None else abs(change) > sesoi)


def personal_variation(values, *, scope):
    """Half the mean squared successive differences, for one ordered series.

    This includes genuine change and is not an estimate of pure measurement
    error without a stable underlying value and independent errors.
    """
    try:
        series = tuple(float(v) for v in values)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Expected a finite ordered series.") from exc
    if not scope or len(series) < 3 or not all(isfinite(v) for v in series):
        raise ValueError("Declare scope and supply at least three finite ordered values.")
    differences = [b-a for a, b in zip(series, series[1:])]
    m = len(differences)
    # Satterthwaite df under independent, equal-variance Gaussian errors.
    # Adjacent differences share one error, giving correlation -1/2.
    effective_df = 2*m*m/(3*m-1)
    return dict(scope=scope, n=len(series), differences=tuple(differences), effective_df=effective_df,
                half_mean_squared_difference=mean(d*d for d in differences)/2)


def shrink_change(change, *, measurement_variance, prior_mean, prior_variance, scope):
    """Normal-normal posterior mean with explicitly supplied variance components.

    The caller must justify the prior and measurement variance for this scope.
    The original signed change is retained for inspection.
    """
    if not scope or not all(isfinite(v) for v in (change, measurement_variance, prior_mean, prior_variance)) or min(measurement_variance, prior_variance) < 0 or measurement_variance + prior_variance <= 0:
        raise ValueError("Declare scope and finite, nonnegative variances with positive sum.")
    weight = prior_variance / (prior_variance + measurement_variance)
    return dict(scope=scope, unshrunk=change, shrunk=weight*change+(1-weight)*prior_mean,
                weight=weight, measurement_variance=measurement_variance,
                prior_mean=prior_mean, prior_variance=prior_variance)


def empirical_shrink_changes(changes, *, measurement_variances, scope):
    """Moment-estimated normal prior for independent, comparable changes.

    Subtract mean measurement variance from the observed between-person
    variance and truncate at zero. Retain each unshrunk estimate.
    """
    try:
        values = tuple(float(v) for v in changes)
        variances = tuple(float(v) for v in measurement_variances)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Changes and measurement variances must be numeric.") from exc
    if not scope or len(values) < 3 or len(values) != len(variances) or not all(isfinite(v) for v in values + variances) or min(variances) < 0:
        raise ValueError("Declare scope and at least three changes with aligned nonnegative variances.")
    center = mean(values)
    prior_variance = max(0, stdev(values)**2 - mean(variances))
    results = []
    for value, variance in zip(values, variances):
        if variance == prior_variance == 0:
            results.append(dict(scope=scope, unshrunk=value, shrunk=value, weight=1.0,
                                measurement_variance=0.0, prior_mean=center, prior_variance=0.0))
        else:
            results.append(shrink_change(value, measurement_variance=variance, prior_mean=center,
                                         prior_variance=prior_variance, scope=scope))
    return dict(scope=scope, prior_mean=center, prior_variance=prior_variance, estimates=tuple(results))


def log_error(values):
    """Log-scale paired error and multiplicative limits for positive measurements."""
    from math import exp, expm1
    from statistics import NormalDist, correlation

    rows = _matrix(values)
    if len(rows[0]) != 2 or any(v <= 0 for row in rows for v in row):
        raise ValueError("Log error needs two positive measurements per person.")
    delta = [log(b) - log(a) for a, b in rows]
    midpoint = [(log(a) + log(b)) / 2 for a, b in rows]
    bias, sd = mean(delta), stdev(delta)
    z = NormalDist().inv_cdf(.975)
    absolute_residuals = [abs(d - bias) for d in delta]
    association = correlation(midpoint, absolute_residuals) if len(set(midpoint)) > 1 and len(set(absolute_residuals)) > 1 else None
    return dict(log_bias=bias, log_sd=sd, log_te=sd/sqrt(2), error_cv=100*expm1(sd/sqrt(2)),
                ratio_limits=(exp(bias-z*sd), exp(bias+z*sd)), magnitude_error_correlation=association)
