"""Balanced, single-measure reliability and scoped measurement change.

Rows are independent people, columns are crossed occasions or raters. Missing
cells and duplicate person/occasion records must be resolved by the caller.
Intervals assume the corresponding normal ANOVA model.
"""
from __future__ import annotations

from math import isfinite, log, sqrt
from statistics import mean, stdev

from ._checks import MAX_VALUES, Refusal, exponent, flag, kernel, numbers, ordered, probability, real, resolution, restore, scaled, squarable

VERSION = "1.0.0"


def _rows(values):
    rows, count = [], 0
    for row in ordered(values):
        if len(rows) >= MAX_VALUES:
            raise Refusal("LIMIT_EXCEEDED", "Measurement limit exceeded.")
        rows.append(numbers(row, limit=MAX_VALUES - count))
        count += len(rows[-1])
    if count:
        squarable([v for row in rows for v in row])
    return rows


def _matrix(values):
    rows = _rows(values)
    if len(rows) < 3 or len(rows[0]) < 2 or any(len(row) != len(rows[0]) for row in rows):
        raise Refusal("INSUFFICIENT_DATA", "At least three people and two complete, balanced occasions are required.")
    return rows


@kernel
def between_person_share(values):
    """Unbalanced one-way random-intercept share of training variance.

    Each row contains one person's finite observations. The raw between-person
    component and share may be negative. No interval is estimated.
    """
    rows = _rows(values)
    count = sum(map(len, rows))
    g = len(rows)
    if g < 4 or any(len(row) < 3 for row in rows):
        raise Refusal("INSUFFICIENT_DATA", "At least four people with three observations each are required.")
    grand = sum(sum(row) for row in rows)/count
    centers = [mean(row) for row in rows]
    within = sum(sum((v-center)**2 for v in row) for row, center in zip(rows, centers))/(count-g)
    between = sum(len(row)*(center-grand)**2 for row, center in zip(rows, centers))/(g-1)
    k0 = (count-sum(len(row)**2 for row in rows)/count)/(g-1)
    component = (between-within)/k0
    total = component + within
    if total <= max(map(resolution, rows))**2:
        raise Refusal("DEGENERATE_DATA", "Training variance share is undefined without positive total variance.")
    return dict(version=VERSION, people=g, n=count, k0=k0, ms_between=between, ms_within=within,
                between_variance_raw=component, between_share=component/total, negative_component=component < 0)


@kernel
def repeatability(values, *, model="consistency", confidence=0.95, interval=True):
    """Single-measure ICC(1,1), ICC(3,1), or ICC(2,1), and ANOVA error.

    ``one_way`` treats occasions as interchangeable within-person replicates.
    ``consistency`` removes fixed occasion effects. ``agreement`` treats
    occasions as random. The latter F interval uses approximate denominator df.
    Set interval=False for a standard-library-only point estimate.
    """
    confidence = probability(confidence)
    if model not in {"one_way", "consistency", "agreement"}:
        raise Refusal("INVALID_INPUT", "Choose a supported ICC model.")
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
    noise = max(map(resolution, rows))**2
    if denominator <= noise:
        raise Refusal("DEGENERATE_DATA", "ICC is undefined for these measurements.")
    icc = (msr - error) / denominator
    bounds, df, error_bounds = None, None, None
    te = stdev([row[1] - row[0] for row in rows]) / sqrt(2) if k == 2 else None
    if flag(interval, "interval"):
        if error <= noise or msr <= noise:
            raise Refusal("INTERVAL_UNDEFINED", "The F interval requires resolved subject and error mean squares; use interval=False for a point estimate.")
        try:
            from .registry import require_inference
            require_inference()
            from scipy.stats import chi2, f
        except ImportError as exc:
            raise ImportError("Reliability intervals require SciPy; use interval=False for point estimates.") from exc

        a = (1 - confidence) / 2
        restricted = model == "agreement" and k == 2
        if restricted:
            # One occasion df cannot support this approximation. TE is separate.
            pass
        elif model == "agreement":
            # Satterthwaite approximation for random occasion agreement.
            ratio = msc / mse
            term = n * (1 + (k - 1) * icc) - k * icc
            denom = (n - 1) * k**2 * icc**2 * ratio**2 + term**2
            if denom <= 0:
                raise Refusal("INTERVAL_UNDEFINED", "Agreement interval has undefined degrees of freedom.")
            v = (k - 1) * (n - 1) * (k * icc * ratio + term)**2 / denom
            if v <= 0:
                raise Refusal("INTERVAL_UNDEFINED", "Agreement interval has undefined degrees of freedom.")
            lo_f = float(f.ppf(1 - a, n - 1, v))
            hi_f = float(f.ppf(1 - a, v, n - 1))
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
        # With an estimated denominator df near zero the approximation can exclude its own estimate.
        if not restricted and (not all(isfinite(x) for x in (lower, upper)) or not lower <= icc <= upper):
            raise Refusal("INTERVAL_UNDEFINED", "The ICC interval is undefined; use interval=False for a point estimate.")
        if not restricted:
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


@kernel
def rater_reliability(values, *, rater_ids, occasion_ids, design, model="agreement", **options):
    """Require explicit crossed inter-rater or repeated intra-rater identities."""
    rows = _matrix(values)
    raters, occasions = tuple(ordered(rater_ids, "Rater identities")), tuple(ordered(occasion_ids, "Occasion identities"))
    k = len(rows[0])
    if any(type(x) not in (int, str) or not str(x).strip() for x in raters + occasions):
        raise Refusal("INVALID_INPUT", "Rater and occasion identifiers must be nonblank strings or integers.")
    if len(raters) != k or len(occasions) != k or len(set(zip(raters, occasions))) != k:
        raise Refusal("INVALID_INPUT", "Each column needs a unique rater/occasion identity.")
    if design == "inter" and (len(set(raters)) != k or len(set(occasions)) != 1):
        raise Refusal("INVALID_INPUT", "Inter-rater columns must identify distinct raters at one occasion.")
    if design == "intra" and (len(set(raters)) != 1 or len(set(occasions)) != k):
        raise Refusal("INVALID_INPUT", "Intra-rater columns must identify one rater at distinct occasions.")
    if design not in {"inter", "intra"}:
        raise Refusal("INVALID_INPUT", "Declare inter- or intra-rater design.")
    return repeatability(rows, model=model, **options) | dict(design=design, rater_ids=raters, occasion_ids=occasions)


@kernel
def error_cv(sem, grand_mean, *, ratio_scale):
    """Error CV in percent, requiring a positive ratio-scale mean."""
    sem, grand_mean = real(sem, "SEM"), real(grand_mean, "Grand mean")
    if not flag(ratio_scale, "ratio_scale") or sem < 0 or grand_mean <= 0:
        raise Refusal("INVALID_INPUT", "Error CV requires nonnegative SEM and a positive ratio-scale mean.")
    return 100 * sem / grand_mean


@kernel
def detectable_change(sem, *, confidence=0.95, second_sem=None):
    """Two independent measurement errors; defaults to equal SEMs."""
    from statistics import NormalDist

    sem = real(sem, "SEM")
    second_sem = sem if second_sem is None else real(second_sem, "SEM")
    confidence = probability(confidence)
    if min(sem, second_sem) < 0:
        raise Refusal("INVALID_INPUT", "SEM must be nonnegative.")
    power = exponent((sem, second_sem))
    first, second = scaled((sem, second_sem), power)
    return restore(NormalDist().inv_cdf((1 + confidence) / 2) * sqrt(first**2 + second**2), power)


@kernel
def meaningful_change(*, between_sd=None, sesoi=None):
    """Return cohort SWC and/or the separately declared practical threshold."""
    if between_sd is None and sesoi is None:
        raise Refusal("INVALID_INPUT", "Supply between-person SD or a declared SESOI.")
    if any(real(x, "Threshold") < 0 for x in (between_sd, sesoi) if x is not None):
        raise Refusal("INVALID_INPUT", "Threshold inputs must be finite and nonnegative.")
    return dict(swc=None if between_sd is None else 0.2 * between_sd, sesoi=sesoi)


@kernel
def scoped_change(change, *, sem, reference_scope, comparison_scope, sesoi=None, confidence=0.95, second_sem=None):
    """Compare a signed change with noise and a separate practical threshold.

    Scope should identify outcome, units, protocol, population and measurement schedule.
    """
    change = real(change, "Change")
    if not reference_scope or reference_scope != comparison_scope:
        raise Refusal("PAIRING_MISMATCH", "Change requires matching, declared measurement scopes.")
    if sesoi is not None:
        meaningful_change(sesoi=sesoi)
    mdc = detectable_change(sem, confidence=confidence, second_sem=second_sem)
    return dict(change=change, mdc=mdc, exceeds_noise=abs(change) > mdc,
                change_interval=(change-mdc, change+mdc),
                sesoi=sesoi, exceeds_practical=None if sesoi is None else abs(change) > sesoi)


@kernel
def personal_variation(values, *, scope):
    """Half the mean squared successive differences, for one ordered series.

    This includes genuine change and is not an estimate of pure measurement
    error without a stable underlying value and independent errors.
    """
    series = numbers(values)
    if not scope or len(series) < 3:
        raise Refusal("INSUFFICIENT_DATA", "Declare scope and supply at least three finite ordered values.")
    squarable(series)
    differences = [b-a for a, b in zip(series, series[1:])]
    m = len(differences)
    # Satterthwaite df under independent, equal-variance Gaussian errors.
    # Adjacent differences share one error, giving correlation -1/2.
    effective_df = 2*m*m/(3*m-1)
    return dict(scope=scope, n=len(series), differences=tuple(differences), effective_df=effective_df,
                half_mean_squared_difference=mean(d*d for d in differences)/2)


@kernel
def shrink_change(change, *, measurement_variance, prior_mean, prior_variance, scope):
    """Normal-normal posterior mean with explicitly supplied variance components.

    The caller must justify the prior and measurement variance for this scope.
    The original signed change is retained for inspection.
    """
    change, measurement_variance, prior_mean, prior_variance = (
        real(v, "Shrinkage input") for v in (change, measurement_variance, prior_mean, prior_variance))
    if not scope or min(measurement_variance, prior_variance) < 0 or measurement_variance + prior_variance <= 0:
        raise Refusal("INVALID_INPUT", "Declare scope and finite, nonnegative variances with positive sum.")
    total = prior_variance + measurement_variance
    # Halving both keeps the ratio when only their sum exceeds binary64.
    weight = prior_variance / total if isfinite(total) else prior_variance / 2 / (prior_variance / 2 + measurement_variance / 2)
    return dict(scope=scope, unshrunk=change, shrunk=weight*change+(1-weight)*prior_mean,
                weight=weight, measurement_variance=measurement_variance,
                prior_mean=prior_mean, prior_variance=prior_variance)


@kernel
def empirical_shrink_changes(changes, *, measurement_variances, scope):
    """Moment-estimated normal prior for independent, comparable changes.

    Subtract mean measurement variance from the observed between-person
    variance and truncate at zero. Retain each unshrunk estimate.
    """
    values, variances = numbers(changes), numbers(measurement_variances)
    if not scope or len(values) < 3 or len(values) != len(variances) or min(variances) < 0:
        raise Refusal("INSUFFICIENT_DATA", "Declare scope and at least three changes with aligned nonnegative variances.")
    squarable(values)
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


@kernel
def log_error(values):
    """Log-scale paired error and multiplicative limits for positive measurements."""
    from math import exp, expm1
    from statistics import NormalDist, correlation

    rows = _matrix(values)
    if len(rows[0]) != 2 or any(v <= 0 for row in rows for v in row):
        raise Refusal("INVALID_INPUT", "Log error needs two positive measurements per person.")
    delta = [log(b) - log(a) for a, b in rows]
    midpoint = [(log(a) + log(b)) / 2 for a, b in rows]
    bias, sd = mean(delta), stdev(delta)
    z = NormalDist().inv_cdf(.975)
    absolute_residuals = [abs(d - bias) for d in delta]
    noise = resolution([log(v) for row in rows for v in row])
    varies = all(max(x) - min(x) > noise for x in (midpoint, absolute_residuals))
    association = max(-1.0, min(1.0, correlation(midpoint, absolute_residuals))) if varies else None
    return dict(log_bias=bias, log_sd=sd, log_te=sd/sqrt(2), error_cv=100*expm1(sd/sqrt(2)),
                ratio_limits=(exp(bias-z*sd), exp(bias+z*sd)), magnitude_error_correlation=association)
