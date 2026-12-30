"""Curves whose events do not line up in time, sensors that report late, and devices that drift."""
from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field
from scipy import stats

from .response import Refusal
from .sheets import Ref
from .squad import Request

Positive = Annotated[float, Field(gt=1e-9, le=1e12)]
GRID = 101


class RegisteredCurves(Request):
    """One trace per person, lined up at events such as take-off or peak force. Separates differences in timing from differences in size, on the displayed grid. The default band is exploratory. Choose Gaussian grid only for independent people with Gaussian values at each aligned time within group."""
    method: Literal["registered_curves"] = "registered_curves"
    outcome: Ref
    landmarks: Annotated[list[Ref], Field(min_length=1, max_length=4)]        # time of each event, the same in every row of a person, in order
    by: Ref | None = None
    gaussian_grid: bool = False  # Bonferroni t intervals conditional on independent persons and Gaussian margins
    landmark_error_bound: Positive | None = None
    exchangeable_people_reviewed: bool = Field(default=False, strict=True)
    maximum_gap: Positive                                                      # largest step between samples that may be bridged, in the unit of time
    draws: int = Field(default=4000, ge=1000, le=20000)
    seed: int = Field(default=1, ge=0, le=2147483647)


class SensorFusion(Request):
    """Several channels that measure the same quantity, at their own times and with their own delay and noise. Each estimate uses only what was known by then. Choose the positive filter only for a positive ratio scale with multiplicative changes and independently calibrated additive noise. Give the drift SD at the starting mean."""
    method: Literal["sensor_fusion"] = "sensor_fusion"
    participant: Annotated[str, Field(min_length=1, max_length=120)]
    value: Ref
    channel: Ref
    known: Ref                            # when the value became available, on the same clock
    noise_sd: Ref                         # SD of one reading of that channel
    quality: Ref | None = None
    accept: Annotated[list[str], Field(max_length=10)] = []      # quality marks that may be used
    start_mean: float
    start_sd: Positive
    drift_sd: Positive                    # SD of the true change over one unit of time
    every: Positive                       # time between estimates
    maximum_age: Positive                 # no estimate when the newest usable reading is older
    fusion_cutoff: float | None = None  # only readings available by this time, including diagnostics
    channels_calibrated_to_one_scale: bool = False
    positive_filter_reviewed: bool = Field(default=False, strict=True)


class DeviceDrift(Request):
    """Check a device against a reference over time: offset, gain, drift per unit of time, and how to correct a reading today."""
    method: Literal["device_drift"] = "device_drift"
    device: Ref
    reference: Ref
    correct_at: float                     # time for which a correction is wanted
    device_reading: float                 # the reading to correct
    allowed_error: Positive


def _table(title, head, rows):
    return dict(title=title, head=head, rows=rows)


# curves ------------------------------------------------------------------------------------------------

def warp(t, y, knots, target, u):
    """Value of a trace at common times u, after moving its knots to the target knots with straight pieces."""
    return np.interp(np.interp(u, target, knots), t, y)


def band(groups, draws, rng):
    """Mean (or second minus first mean) with a simultaneous 95% band: the largest standardized error over the curve, from Gaussian multipliers with a t correction."""
    centre = groups[-1].mean(0) - (groups[0].mean(0) if len(groups) == 2 else 0)
    parts = [(g - g.mean(0)) / np.sqrt(len(g) * (len(g) - 1)) for g in groups]
    pieces = [(p ** 2).sum(0) for p in parts]
    se = np.sqrt(sum(pieces))
    if (se <= 1e-12 * max(1., np.abs(centre).max())).any():
        raise Refusal("Everybody has the same value somewhere on the curve, so a band for the whole curve has no width there.")
    df = float((se ** 4 / sum(p ** 2 / (len(g) - 1) for p, g in zip(pieces, groups))).min())
    # Keep the same stream order by drawing all batches of one group before the next.
    noise = np.zeros((draws, len(se)))
    for part in parts:
        batch = max(1, 1_000_000 // len(part))
        scaled = part/se
        for start in range(0, draws, batch):
            chunk = noise[start:start+batch]
            chunk += rng.normal(size=(len(chunk), len(part))) @ scaled
    top = np.abs(noise).max(1) / np.sqrt(rng.chisquare(df, draws) / df)
    limit = float(np.quantile(top, .95, method="higher"))
    return centre, centre - limit * se, centre + limit * se, limit, df


def gaussian_band(groups):
    """Union bound over all group means and times, with separate variance estimates."""
    alpha = .05 / (len(groups) * groups[0].shape[1])
    means, widths, diagnostics = [], [], []
    for group in groups:
        mean = group.mean(axis=0)
        se = group.std(axis=0, ddof=1) / np.sqrt(len(group))
        if not np.isfinite([mean, se]).all() or (se <= 1e-12 * max(1., np.abs(mean).max())).any():
            raise Refusal("Require finite, resolvable variation at every aligned time in each group.")
        critical = float(stats.t.isf(alpha / 2, len(group) - 1))
        means.append(mean)
        widths.append(critical * se)
        diagnostics.append([len(group), len(group)-1, alpha, critical])
    centre = means[-1] - (means[0] if len(groups) == 2 else 0)
    half = sum(widths)
    return centre, centre-half, centre+half, diagnostics


def timing_extrema(t, y, knots, target, u, bound):
    """Sharp pointwise ranges with fixed target clock and independently bounded markers."""
    radius = np.full(len(knots), bound, dtype=float)
    radius[[0,-1]] = 0
    early, late = knots-radius, knots+radius
    if np.any(late[:-1] >= early[1:]) or np.any(np.diff(target) <= 0):
        raise Refusal("The event error bound allows events to touch, cross or leave the trace.")
    if np.any(early[1:-1] == late[1:-1]):
        raise Refusal("The event error bound is below the clock resolution.")
    a, b = np.interp(u, target, early), np.interp(u, target, late)
    left, right = np.interp(a, t, y), np.interp(b, t, y)
    lo, hi = np.minimum(left,right), np.maximum(left,right)
    # A linear interpolant can also attain an extremum at any interior measured sample.
    for j, (start,end) in enumerate(zip(t.searchsorted(a), t.searchsorted(b,side="right"))):
        if end > start:
            lo[j] = min(lo[j], y[start:end].min())
            hi[j] = max(hi[j], y[start:end].max())
    return np.stack([lo,hi])


def _peak_contrasts(curves, labels, count):
    # Both groups keep their sizes. Each row of labels denotes a whole allocation.
    n = len(curves)
    return np.abs((labels.astype(float)*n-count) @ curves)/(count*(n-count))


def person_permutation(curves, membership, draws, seed, tick=lambda _:None):
    """One global test. Recheck close ties exactly on the binary registered values."""
    from fractions import Fraction

    n, width = curves.shape
    count = int(membership.sum())
    if not 0<count<n or n*width*draws > 120_000_000:
        raise Refusal("Use two groups and at most 120 million person-time draws.")
    if len(np.unique(curves,axis=0)) != n:
        raise Refusal("Duplicate aligned profiles require an independent source check before permutation.")
    limit = float(np.abs(curves).max())
    if not 1e-140 < limit < 1e140 or not np.isfinite(curves).all():
        raise Refusal("Use finite, nonzero measurements in supported units for permutation.")
    # Protect the exact tail against summation order. The absolute coefficient
    # sum is two, with n products and additions in each mean contrast.
    tolerance = 32*np.finfo(float).eps*n*limit
    visited = 0

    def exact(labels, row):
        nonlocal visited
        candidates = np.flatnonzero(row >= row.max()-tolerance)
        visited += n*len(candidates)
        if visited > 500000:
            raise Refusal("Too many unresolved ties. Check measurement resolution.")
        weights = [n-count if x else -count for x in labels]
        return max(abs(sum(c*Fraction(float(x)) for c,x in zip(weights,curves[:,j])))
                   for j in candidates)

    baseline = _peak_contrasts(curves, membership[None,:], count)[0]
    seen = float(baseline.max())
    truth = exact(membership,baseline)
    rng = np.random.default_rng([seed, 1078])
    null = np.empty(draws)
    exceed = 0
    for start in range(0,draws,128):
        tick(start/draws)
        part = null[start:start+128]
        mask = rng.permuted(np.broadcast_to(membership,(len(part),n)),axis=1)
        values = _peak_contrasts(curves,mask,count)
        part[:] = values.max(axis=1)
        exceed += int(np.sum(part>seen+tolerance))
        for j in np.flatnonzero((part>=seen-tolerance)&(part<=seen+tolerance)):
            exceed += int(exact(mask[j],values[j])>=truth)
    interval = stats.binomtest(exceed,draws).proportion_ci()
    summary = [seen,exceed,draws,(exceed+1)/(draws+1),float(interval.low),float(interval.high)]
    distribution = [[float(i/100),float(x)] for i,x in enumerate(
        np.quantile(null,np.linspace(0,1,101),method="higher"))]
    return summary, distribution



def registered_curves(s, r, tick=lambda _: None, **_):
    from .analyse import _done, holm

    y, who = s.number(r.outcome), s.person()
    if not s.time or s.columns[s.time]["type"] not in ("number", "integer"):
        raise Refusal("Say which number column holds the time first.")
    marks = [s.number(c) for c in r.landmarks]
    by = [s.category(r.by, 2)] if r.by else []
    names = [who, s.time, y, *marks, *by]
    if len(set(names)) < len(names):
        raise Refusal("Use each column once.")
    if any(s.columns[c]["unit"] != s.columns[s.time]["unit"] for c in marks):
        raise Refusal("Event times need the same unit as the time column.")
    identity = [key for key, field in s.columns.items()
                if key in ("session_id", "trial_id") or field.get("role") == "trial"]
    if identity:
        for key in identity:
            ids = s.frame[key]
            if ids.null_count() or (ids.cast(pl.String).str.strip_chars() == "").any():
                raise Refusal("Supply complete acquisition identifiers before curve registration.")
        if s.frame.select(who, *identity).n_unique() != s.frame[who].n_unique():
            raise Refusal("Keep one acquisition per person before curve registration.")
    used, lost = s.complete(*names)
    if r.exchangeable_people_reviewed and (not by or lost or not s.columns[y]["unit"] or not s.columns[s.time]["unit"]):
        raise Refusal("Permutation requires two groups, complete records, and outcome and time units.")
    if used.is_empty():
        raise Refusal("No complete measurements for registration.")
    if len(used) > 200000:
        raise Refusal("At most 200,000 samples.")
    used = used.sort(who, s.time)
    if used.select(who, s.time).is_duplicated().any():
        raise Refusal("A person has two values at one time. Keep one trial per person.")
    traces, knots, people, level = [], [], [], []
    for (person,), g in used.group_by(who, maintain_order=True):
        t, v = (g[c].to_numpy().astype(float) for c in (s.time, y))
        if any(g[c].n_unique() > 1 for c in [*marks, *by]):
            raise Refusal(f"{person} has more than one value for an event time or group.")
        k = np.array([t[0], *(float(g[c][0]) for c in marks), t[-1]])
        if not (np.isfinite(t).all() and np.isfinite(v).all() and np.isfinite(k).all()):
            raise Refusal("Times and values must be finite.")
        if (np.diff(k) <= 0).any():
            raise Refusal(f"The events of {person} are not in order inside the trace.")
        if np.diff(t).max() > r.maximum_gap:
            raise Refusal(f"{person} has a gap of {np.diff(t).max():.3g}, more than allowed.")
        traces.append((t, v)), knots.append(k), people.append(str(person)), level.append(str(g[by[0]][0]) if by else "")
    knots, level = np.array(knots), np.array(level)
    levels = sorted(set(level))
    if by and len(levels) != 2:
        raise Refusal("Exactly two groups are needed.")
    if min((level == v).sum() for v in levels) < 10:
        raise Refusal("At least 10 persons are needed in each group." if by else "At least 10 persons are needed.")
    target = knots.mean(0)
    u = np.unique(np.concatenate([np.linspace(target[0], target[-1], GRID), target]))
    lined = np.array([warp(t, v, k, target, u) for (t, v), k in zip(traces, knots)])
    plain = np.array([warp(t, v, k[[0, -1]], target[[0, -1]], u) for (t, v), k in zip(traces, knots)])

    def spread(curves):
        return float(np.trapezoid(sum(((curves[level == v] - curves[level == v].mean(0)) ** 2).sum(0) for v in levels) / (len(curves) - len(levels)), u))
    before, after = spread(plain), spread(lined)
    rng = np.random.Generator(np.random.PCG64(r.seed))
    groups = [lined[level == v] for v in levels]
    if r.gaussian_grid:
        if lost or not s.columns[y]["unit"] or not s.columns[s.time]["unit"]:
            raise Refusal("Use complete traces with stated time and outcome units for Gaussian grid inference.")
        centre, low, high, diagnostics = gaussian_band(groups)
        checks = [dict(name="Group size, degrees of freedom, two-tail error per mean and critical t",
                       rows=diagnostics)]
    else:
        centre, low, high, limit, df = band(groups, r.draws, rng)
        checks = [dict(name="Multiplier width in standard errors and degrees of freedom", rows=[[limit, df]])]
    unit, clock = s.columns[y]["unit"] or "units", s.columns[s.time]["unit"] or "units"
    timing = []
    for j, name in enumerate(marks, 1):
        if by:
            a, b = (knots[level == v, j] for v in levels)
            fit = stats.ttest_ind(b, a, equal_var=False) if max(a.std(), b.std()) > 0 else None
            timing.append([name, float(a.mean()), float(b.mean()), float(b.mean() - a.mean()), *(map(float, fit.confidence_interval()) if fit else (None, None)), float(fit.pvalue) if fit else None])
        else:
            timing.append([name, float(knots[:, j].mean()), float(knots[:, j].std(ddof=1)), float(knots[:, j].min()), float(knots[:, j].max())])
    if by and all(row[-1] is not None for row in timing):
        timing = [[*row, v] for row, v in zip(timing, holm(s, [row[-1] for row in timing]))]
    elif by:
        timing = [[*row, None] for row in timing]
    target_name = f"{levels[1]} minus {levels[0]}" if by else f"Mean across {len(people)} people"
    reading = f"{target_name} at {len(u)} aligned times."
    if r.gaussian_grid:
        reading += " Simultaneous 95% Bonferroni t limits on this grid."
        scope = ("Draws and seed affect only the permutation test." if r.exchangeable_people_reviewed
                 else "Draws and seed are unused.")
        caution = ("Assumes independent people and Gaussian measurements within groups at each time. "
                   "Group intervals are subtracted conservatively. " + scope)
    else:
        reading += " Exploratory multiplier band only."
        caution = ("The multiplier band covered only 213 of 256 small independent-grid Gaussian panels. "
                   "Do not interpret exclusions of zero as confirmed differences.")
    cautions = [caution, "Strong skew invalidated both bands in stress testing. Condition on recorded events. "
                "No coverage between grid points or for unknown event errors.",
                "Time is stretched evenly between events. Reduced spread does not establish causation."]
    if after >= before:
        cautions.append("Lining up the events did not reduce spread. The events may mark different phases.")
    result = _done(reading,
                 [_table(f"{f'{levels[1]} minus {levels[0]}' if by else 'Average'} ({unit})", [f"Lined-up time ({clock})", "Difference" if by else "Mean", "Low, grid", "High, grid"],
                         [list(map(float, row)) for row in zip(u, centre, low, high)]),
                  _table(f"Event times ({clock})", ["Event", levels[0], levels[1], "Difference", "Low 95%", "High 95%", "p", "p, adjusted"] if by else ["Event", "Mean", "SD", "Earliest", "Latest"], timing),
                  _table("Spread between persons", ["Same start and end only", "Events lined up", "Change from alignment, % reduction"], [[before, after, 100 * (1 - after / before) if before > 0 else None]])],
                 lost, cautions, checks,
                 persons=len(people), model_version="landmark-grid/1" if r.gaussian_grid else "landmark-supt/1")
    if r.landmark_error_bound is not None:
        if lost or not s.columns[s.time]["unit"] or not s.columns[y]["unit"]:
            raise Refusal("Use complete traces with physical time and outcome units for timing sensitivity.")
        bounds = []
        for i, ((t,v), k) in enumerate(zip(traces,knots)):
            if i % 16 == 0:
                tick(.5*i/len(traces))
            bounds.append(timing_extrema(t,v,k,target,u,r.landmark_error_bound))
        bounds = np.stack(bounds)
        lower, upper = bounds[level == levels[-1]].mean(axis=0)
        if by:
            lo0, hi0 = bounds[level == levels[0]].mean(axis=0)
            lower, upper = lower-hi0, upper-lo0
        if not np.isfinite([lower,upper]).all():
            raise Refusal("Timing sensitivity exceeds numerical range.")
        result["tables"].append(_table(f"Event timing sensitivity ({unit})",
            [f"Aligned time ({clock})","Nominal","Minimum","Maximum"],
            [list(map(float,row)) for row in zip(u,centre,lower,upper)]))
        result["reading"] += (f" At fixed target times, allowing each event to move by up to "
                             f"{r.landmark_error_bound:g} {clock} gives a maximum pointwise range "
                             f"of {max(upper-lower):.4g} {unit}.")
        cautions.append("Timing ranges describe sample means or differences, not confidence limits. "
                        "Each time can have different worst-case event shifts. The target clock and endpoints stay fixed.")
        result["model_version"] = "landmark-grid/2" if r.gaussian_grid else "landmark-supt/2"
    if r.exchangeable_people_reviewed:
        summary, distribution = person_permutation(lined,level==levels[1],r.draws,r.seed,lambda f:tick(.5+.5*f))
        result["tables"].extend([
            _table("Global person permutation", [f"Maximum absolute contrast ({unit})", "Exceedances", "Draws",
                   "Global p", "MC tail low 95%", "MC tail high 95%"], [summary]),
            _table("Permutation maximum distribution", ["Quantile", f"Maximum absolute contrast ({unit})"],distribution)])
        result["global_test"] = "person-label-maximum/1"
        result["reading"] += f" Global whole-person permutation p = {summary[3]:.5g}."
        result["cautions"].append("Requires exchangeable whole records under the null, including landmarks. "
                                  "Only the global maximum was tested. The interval measures Monte Carlo tail "
                                  "uncertainty. It does not locate differences or validate the band.")
    return result


# sensors -----------------------------------------------------------------------------------------------

def walk(rows, mean, var, drift, until):
    """Random-walk filter over (time, value, sd). Returns the state at ``until`` and each prediction error with its variance."""
    last, errors = None, []
    for t, value, sd in rows:
        var += drift ** 2 * (t - last) if last is not None else 0
        total = var + sd ** 2
        errors.append((value - mean, total))
        gain = var / total
        mean, var, last = mean + gain * (value - mean), var * sd ** 2 / total, t
    return mean, var + (drift ** 2 * (until - last) if last is not None else 0), errors


def positive_filter(rows, start, until, mean, sd, drift, count):
    """Finite-volume approximation in log coordinates with additive measurement noise."""
    from scipy.signal import fftconvolve

    if not 1e-8 <= mean <= 1e10 or not (.005 <= sd/mean <= .4 and .001 <= drift/mean <= .25):
        raise Refusal("Check the positive starting mean, initial SD (0.5–40%) and one-unit drift SD (0.1–25%).")
    initial = np.log1p((sd/mean)**2)
    rate = np.log1p((drift/mean)**2)
    maximum = initial + rate*(until-start)
    if not 0 < maximum <= .36:
        raise Refusal("Log-state dispersion exceeds the supported horizon.")
    grid = np.linspace(-10*np.sqrt(maximum), 10*np.sqrt(maximum), count)
    dx = grid[1]-grid[0]
    values = mean*np.exp(grid)
    mass = np.exp(-.5*(grid+initial/2)**2/initial)
    mass /= mass.sum()
    innovations = []

    def advance(prob, elapsed):
        if elapsed == 0:
            return prob
        var = rate*elapsed
        if var < (2*dx)**2:
            raise Refusal("Time steps are too fine for the log-state grid.")
        kernel = np.exp(-.5*(grid+var/2)**2/var)
        moved = np.maximum(0., fftconvolve(prob, kernel/kernel.sum(), mode="same"))
        if abs(moved.sum()-1) > 1e-8:
            raise Refusal("Positive filter lost probability at its boundaries.")
        return moved/moved.sum()

    last = start
    for t, _, channel, value, noise in rows:
        mass = advance(mass, t-last)
        last = t
        if not .001 <= noise/mean <= 2 or abs(value/mean) > 100:
            raise Refusal("Check sensor calibration and scale for the positive filter.")
        pred = mass @ values
        innovation = (value-pred)/np.sqrt(mass @ ((values-pred)**2)+noise**2)
        likelihood = np.exp(-.5*((values-value)/noise)**2)
        evidence = mass @ likelihood
        if evidence < 1e-9 or abs(innovation) > 6:
            raise Refusal("Observation outside predictive support. Check sensor calibration.")
        innovations.append([t, channel, float(pred), float(innovation), float(np.log(evidence/(np.sqrt(2*np.pi)*noise)))])
        mass *= likelihood/evidence
        if mass.max() > .16 or mass[:4].sum()+mass[-4:].sum() > 1e-8:
            raise Refusal("The positive posterior is not resolved on this grid.")
    mass = advance(mass, until-last)
    bounds = np.interp([.025, .975], mass.cumsum()-mass/2, values)
    return np.array([mass @ values, *bounds]), innovations


def positive_fusion(rows, audit, r, unit, clock, lost, tick):
    from .analyse import _done

    start, last = rows[0][0], max(q[1] for q in rows)
    if not unit or not clock or len(rows) > 100 or (last-start)/r.every >= 60:
        raise Refusal("The positive filter needs stated units, at most 100 readings and 60 time steps.")
    output, checks, missing = [], [], 0
    if start+r.every <= start or not np.isfinite(last+r.every):
        raise Refusal("The time step is not resolved. Rebase time at the first reading.")
    times = (cutoff_grid(start, r, 60) if r.fusion_cutoff is not None else
             start + r.every*np.arange(int(np.floor((last-start)/r.every))+2))
    if np.any(np.diff(times) <= 0):
        raise Refusal("The time step is not resolved. Rebase time at the first reading.")
    for i, at in enumerate(times):
        tick(i/len(times))
        past = [q for q in rows if q[0] <= at]
        arrived = [q for q in past if q[1] <= at]
        age = at-arrived[-1][0] if arrived else None

        def resolved(data):
            args = data, start, at, r.start_mean, r.start_sd, r.drift_sd
            coarse, _ = positive_filter(*args, 1025)
            fine, errors = positive_filter(*args, 2049)
            delta = float(max(abs(fine-coarse)))
            if delta > .002*r.start_mean:
                raise Refusal("State or interval changed too much on refinement.")
            return fine.tolist(), errors, delta

        full, innovations, hindsight_error = resolved(past)
        estimate, error = [None]*3, None
        if age is None or age > r.maximum_age:
            missing += 1
        elif len(past) == len(arrived):
            estimate, error = full, hindsight_error
        else:
            estimate, _, error = resolved(arrived)
        output.append([float(at), *estimate, age, len(arrived), len(past)-len(arrived), full[0]])
        checks.append([float(at), error, hindsight_error])
    if missing == len(output):
        raise Refusal("No recent reading available.")
    tick(1.)
    return _done(f"Positive latent state in {unit}. {len(output)-missing} supported time points.",
                 [_table("Positive state", [f"Time ({clock})", "Estimate", "Low 95%", "High 95%", "Age", "Known", "Delayed", "Hindsight"], output),
                  _table("Grid refinement", ["Time", "Maximum absolute change", "Hindsight change"], checks),
                  _table("Event order diagnostics with late readings", ["Time", "Channel", "Prior mean", "Standardized residual", "Log density"], innovations),
                  _table("Channels", ["Channel", "Rows", "Empty", "Rejected", "Longest delay"], [[k, *a[:3], a[4]] for k, a in audit.items()])],
                 lost, ["Exploratory. Requires a positive ratio scale, lognormal starting state and independent multiplicative changes.",
                        "Conditional intervals assume fixed calibration and independent additive Gaussian errors. Informative delays can bias estimates.",
                        "The drift SD refers to one time unit at the starting mean. Hindsight and event order diagnostics use late readings."],
                 unsupported=missing, model_version="as-of-positive/2" if r.fusion_cutoff is not None else "as-of-positive/1")


def cutoff_grid(first, r, maximum):
    """Only times before the requested information boundary plus that exact endpoint."""
    span = (r.fusion_cutoff-first)/r.every
    if not np.isfinite(span) or not 0 <= span < maximum or first+r.every <= first:
        raise Refusal("Cutoff grid is too long or the time step is not resolved.")
    grid = first + np.arange(int(np.floor(span))+1)*r.every
    grid = np.append(grid[grid < r.fusion_cutoff], r.fusion_cutoff)
    if (np.diff(grid) <= 0).any():
        raise Refusal("Rebase the time column before choosing a cutoff.")
    return grid


def sensor_fusion(s, r, tick=lambda f: None):
    from .analyse import _done

    if not r.channels_calibrated_to_one_scale:
        raise Refusal("Confirm that every channel was calibrated to one scale. Otherwise the channels cannot be combined.")
    if r.fusion_cutoff is not None:
        from .analyse import Sheet

        known, who = s.number(r.known), s.person()
        if not s.columns[known]["unit"] or not s.columns[s.number(r.value)]["unit"]:
            raise Refusal("A cutoff requires declared time and outcome units.")
        # Filter before channel counts, quality checks, diagnostics and support checks.
        arrived = s.frame.filter((pl.col(who).cast(pl.String) == r.participant) &
                                 (pl.col(known) <= r.fusion_cutoff) & pl.col(known).is_finite())
        s = Sheet(arrived, s.columns)
    y, who, channel = s.number(r.value), s.person(), s.category(r.channel, 12)
    if not s.time or s.columns[s.time]["type"] not in ("number", "integer") or s.columns[s.number(r.known)]["unit"] != s.columns[s.time]["unit"]:
        raise Refusal("Give the time and the time known as numbers in the same unit.")
    if s.columns[s.number(r.noise_sd)]["unit"] != s.columns[y]["unit"]:
        raise Refusal("The noise must be in the unit of the value.")
    if bool(r.quality) != bool(r.accept):
        raise Refusal("Give a quality column together with the marks that may be used.")
    names = [who, s.time, r.known, channel, y, r.noise_sd, *([s.category(r.quality)] if r.quality else [])]
    if len(set(names)) < len(names):
        raise Refusal("Use each column once.")
    mine = s.frame.select(names).filter(pl.col(who).cast(pl.String) == r.participant)
    if not 1 <= len(mine) <= 5000:
        raise Refusal("Choose a participant with 1 to 5,000 readings.")
    audit = {c: [0, 0, 0, 0, 0.] for c in sorted(map(str, mine[channel].drop_nulls().unique()))}      # rows, empty, rejected, late, longest delay
    rows, seen = [], set()
    for _, t, known, c, v, sd, *mark in mine.iter_rows():
        if t is None or known is None or c is None or not np.isfinite([t, known]).all() or known < t:
            raise Refusal("Every reading needs a channel, a time, and a time known that is not earlier.")
        a = audit[str(c)]
        a[0] += 1
        if mark and str(mark[0]) not in r.accept:
            a[2] += 1
        elif v is None:
            a[1] += 1
        else:
            if sd is None or not np.isfinite([v, sd]).all() or sd <= 0:
                raise Refusal("Every reading needs a finite value and a noise above zero.")
            if (t, c) in seen:
                raise Refusal("A channel has two usable readings at one time.")
            seen.add((t, c))
            a[4] = max(a[4], known - t)
            rows.append((float(t), float(known), str(c), float(v), float(sd)))
    rows.sort()
    if len(rows) < 3:
        raise Refusal("At least 3 usable readings are needed.")
    if r.fusion_cutoff is not None and r.fusion_cutoff-rows[-1][0] > r.maximum_age:
        raise Refusal("The newest available measurement is stale at the requested cutoff.")
    if r.positive_filter_reviewed:
        result = positive_fusion(rows, audit, r, s.columns[y]["unit"], s.columns[s.time]["unit"], len(s.frame)-len(mine), tick)
        if r.fusion_cutoff is not None:
            result["cautions"].append("Only finite availability times through the cutoff are included, even in hindsight.")
        return result
    first, last = rows[0][0], max(q[1] for q in rows)
    if (last - first) / r.every > 500:
        raise Refusal("At most 500 estimates. Use a longer step.")
    out, open_, late = [], 0, 0
    grid = (cutoff_grid(first, r, 500) if r.fusion_cutoff is not None else
            np.arange(first, last + r.every * (1 + 1e-9), r.every))
    for i, at in enumerate(grid):
        tick(i / len(grid))
        past = [q for q in rows if q[0] <= at]
        then = [q for q in past if q[1] <= at]
        full = walk([(q[0], q[3], q[4]) for q in past], r.start_mean, r.start_sd ** 2, r.drift_sd, at)
        age = at - then[-1][0] if then else None
        if age is None or age > r.maximum_age:
            open_ += 1
            out.append([float(at), None, None, None, age, len(then), len(past) - len(then), full[0]])
            continue
        m, v, _ = walk([(q[0], q[3], q[4]) for q in then], r.start_mean, r.start_sd ** 2, r.drift_sd, at)
        late += len(past) > len(then)
        half = 1.959963984540054 * np.sqrt(v)
        out.append([float(at), m, m - half, m + half, float(age), len(then), len(past) - len(then), full[0]])
    errors = walk([(q[0], q[3], q[4]) for q in rows], r.start_mean, r.start_sd ** 2, r.drift_sd, rows[-1][0])[2]
    fit, odd = [], []
    for c, a in audit.items():
        z = np.array([e / np.sqrt(v) for (e, v), q in zip(errors, rows) if q[2] == c])
        p = float(min(1, 2 * min(stats.chi2.sf((z ** 2).sum(), len(z)), stats.chi2.cdf((z ** 2).sum(), len(z))))) if len(z) else None
        fit.append([c, *a[:3], len(z), a[4], float(z.mean()) if len(z) else None, float(np.sqrt((z ** 2).mean())) if len(z) else None, p])
        if p is not None and p < .01 / len(audit):
            odd.append(c)
    unit, clock = s.columns[y]["unit"] or "units", s.columns[s.time]["unit"] or "units"
    cautions = ["Uses the noise and drift that you gave. Nothing here learns them.", "Readings are assumed to have independent errors. A shared fault in several channels is not seen."]
    if odd:
        cautions.insert(0, f"{', '.join(odd)}: the readings do not fit the stated noise and drift. The ranges are not reliable until that is explained.")
    if any(a[1] + a[2] > .2 * a[0] for a in audit.values()):
        cautions.append("A channel misses more than a fifth of its readings. If they are missing when the value is unusual, the estimate is off.")
    settled = [row for row in out if row[1] is not None]
    if not settled:
        raise Refusal("No time has a usable reading that is recent enough.")
    if r.fusion_cutoff is not None:
        cautions.append("Only this participant and finite availability times through the cutoff were included. "
                        "Hindsight includes late arrivals through the cutoff only.")
    end = settled[-1]
    return _done(f"At {end[0]:.4g} {clock}: {end[1]:.4g} {unit}, 95% range {end[2]:.4g} to {end[3]:.4g}. {late} estimates were made before every reading had arrived.",
                 [_table(f"What was known at each time ({unit})", [f"Time ({clock})", "Estimate", "Low 95%", "High 95%", "Age of newest reading", "Readings known", "Readings still to come", "Estimate in hindsight"], out),
                  _table("Channels", ["Channel", "Readings", "Empty", "Rejected", "Used", "Longest delay", "Mean standardized error", "Size of standardized error", "p, fits the stated noise"], fit)],
                 len(s.frame) - len(mine), cautions, unsupported=open_, compatible=not odd, model_version="as-of-walk/2" if r.fusion_cutoff is not None else "as-of-walk/1")


# devices -----------------------------------------------------------------------------------------------

def device_drift(s, r, **_):
    from .analyse import _done, _normal_p

    d, ref = s.number(r.device), s.number(r.reference)
    if not s.time or s.columns[s.time]["type"] not in ("number", "integer") or len({d, ref, s.time}) < 3:
        raise Refusal("Say which number column holds the time, and choose different columns for the device and the reference.")
    if s.columns[d]["unit"] != s.columns[ref]["unit"]:
        raise Refusal("The device and the reference need the same unit.")
    used, lost = s.complete(s.time, d, ref)
    t, y, x = (used[c].to_numpy().astype(float) for c in (s.time, d, ref))
    if not np.isfinite(np.concatenate([t, y, x])).all():
        raise Refusal("Every check must be finite.")
    n = len(t)
    if n < 10 or len(np.unique(t)) < 4 or len(np.unique(x)) < 3:
        raise Refusal("At least 10 checks, on 4 occasions and at 3 levels of the reference, are needed.")
    mt, mx = t.mean(), x.mean()
    X = np.column_stack([np.ones(n), x - mx, t - mt])
    if np.linalg.matrix_rank(X) < 3:
        raise Refusal("The level of the reference moved together with time, so drift and gain cannot be told apart.")
    inv = np.linalg.inv(X.T @ X)
    b = inv @ X.T @ y
    df = n - 3
    s2 = float(((y - X @ b) ** 2).sum() / df)
    if s2 <= 1e-24 * max(1, float((y ** 2).mean())):
        raise Refusal("The checks lie exactly on a plane, so there is no error to judge against.")
    q = float(stats.t.ppf(.975, df))
    se = np.sqrt(s2 * np.diag(inv))
    if abs(b[1]) < 10 * se[1]:
        raise Refusal("The device follows the reference too loosely to be corrected.")
    reach = .1 * np.ptp(t)
    true = mx + (r.device_reading - b[0] - b[2] * (r.correct_at - mt)) / b[1]
    if not t.min() <= r.correct_at <= t.max() + reach:
        raise Refusal("The checks do not cover the time of this reading.")
    if not x.min() - .05 * np.ptp(x) <= true <= x.max() + .05 * np.ptp(x):
        raise Refusal("The corrected reading lies outside the levels that were checked.")
    # Fieller limits for the true value behind one new reading.
    a0 = r.device_reading - b[0] - b[2] * (r.correct_at - mt)
    g = q * q * inv[1, 1] * s2
    dt = r.correct_at - mt
    A = b[1] ** 2 - g
    c_const = s2 * (1 + inv[0, 0] + 2 * dt * inv[0, 2] + dt * dt * inv[2, 2])
    c_lin = s2 * (inv[0, 1] + dt * inv[1, 2])
    B, C = -(a0 * b[1] + q * q * c_lin), a0 ** 2 - q * q * c_const
    root = np.sqrt(max(0., B * B - A * C))
    low, high = mx + (-B - root) / A, mx + (-B + root) / A
    unit, clock = s.columns[d]["unit"] or "units", s.columns[s.time]["unit"] or "units"
    rows = [[f"Offset at the average check ({unit})", b[0] - mx, se[0]], ["Gain (1 is perfect)", b[1], se[1]], [f"Drift ({unit} per {clock})", b[2], se[2]]]
    rows = [[k, float(v), float(v - q * e), float(v + q * e)] for k, v, e in rows]
    wrong = float(r.device_reading - true)
    half = (high - low) / 2
    return _done(f"The reading of {r.device_reading:.4g} {unit} stands for {true:.4g} {unit}, 95% range {low:.4g} to {high:.4g}. "
                 + ("The range is within the allowed error." if half <= r.allowed_error else "The range is wider than the allowed error, so check the device again before using it."),
                 [_table("Device against reference", ["Quantity", "Estimate", "Low 95%", "High 95%"], rows),
                  _table(f"Corrected reading ({unit})", ["Reading", "Corrected", "Low 95%", "High 95%", "Error removed", "Allowed error"], [[r.device_reading, float(true), float(low), float(high), wrong, r.allowed_error]])],
                 lost, ["Assumes a straight drift between checks and a reference without error.", "A knock, repair or new firmware ends this calibration. Start a new series of checks."],
                 [dict(name="Normal spread around the calibration (Shapiro-Wilk p)", rows=[[_normal_p(y - X @ b)]])],
                 usable=bool(half <= r.allowed_error), model_version="linear-drift-fieller/1")


REQUESTS = RegisteredCurves | SensorFusion | DeviceDrift
METHODS = dict(registered_curves=registered_curves, sensor_fusion=sensor_fusion, device_drift=device_drift)
TITLES = dict(registered_curves="Curves lined up at events", sensor_fusion="Several sensors, what was known when", device_drift="Device calibration and drift")
