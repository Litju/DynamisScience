"""Bounded data-sheet adapters for the versioned DynamisStats research registry."""
from typing import Literal

from pydantic import Field

from .response import Refusal
from .sheets import Ref
from .squad import Request


class Decimate(Request):
    """Offline integer rate reduction for one regular trace. Declare the expected grid including gaps."""
    method: Literal["decimate"] = "decimate"
    participant: str = Field(min_length=1, max_length=120)
    trial_column: Ref
    trial_value: str = Field(min_length=1, max_length=120)
    known_seconds: Ref
    signal: Ref
    grid_start_seconds: float = Field(ge=0, le=1e6)
    sample_rate_hz: float = Field(gt=0, le=100000)
    expected_samples: int = Field(ge=129, le=100000)
    factor: int = Field(ge=2, le=16)
    cutoff_seconds: float = Field(gt=0)
    acquisition_record: str = Field(min_length=8, max_length=400)


def decimation_kernel(factor):
    import numpy as np
    radius = 32*factor
    taps = np.sinc(np.arange(-radius, radius+1)*(.9/factor))*np.kaiser(2*radius+1, 8.6)
    return taps/taps.sum()


def decimate(s, r, tick):
    import numpy as np
    import polars as pl
    from math import isfinite

    if not s.time or not r.acquisition_record.strip():
        raise Refusal("Declare a time axis and the acquisition record.")
    names = [s.person(), s.category(r.trial_column, 100000), s.number(s.time),
             s.number(r.known_seconds), s.number(r.signal)]
    unit = s.columns[r.signal]["unit"]
    if not unit or any(s.columns[c]["unit"] != "s" for c in names[2:4]):
        raise Refusal("Use seconds for both clocks and specify signal units.")
    if len(set(names)) != len(names) or len(s.frame) > 100000:
        raise Refusal("Select distinct columns and at most 100000 input rows.")
    selected = s.frame.select(names).filter(
        (pl.col(names[0]).cast(pl.String) == r.participant) &
        (pl.col(names[1]).cast(pl.String) == r.trial_value))
    n, d, rate = r.expected_samples, r.factor, r.sample_rate_hz
    if n < 64*d+1 or (n-1)//d >= 10000 or not isfinite((n-1)/rate):
        raise Refusal("Require a complete filter window and at most 10000 output times.")
    if r.grid_start_seconds + (n-1)/rate > r.cutoff_seconds:
        raise Refusal("End the requested grid at or before the cutoff.")
    signal = np.full(n, np.nan)
    availability = np.full(n, np.nan)
    for i, (_, _, t, known, value) in enumerate(selected.iter_rows()):
        if i % 1024 == 0:
            tick(.4*i/len(selected))
        if known is None or not isfinite(known):
            raise Refusal("Declare each sample availability.")
        if known > r.cutoff_seconds:
            continue
        if t is None or not isfinite(t) or known < t:
            raise Refusal("Availability cannot precede acquisition.")
        index = (t-r.grid_start_seconds)*rate
        if not isfinite(index) or abs(index-round(index)) > 1e-5 or not 0 <= round(index) < n:
            raise Refusal("Sample off the declared grid. Resolve drift before rate reduction.")
        j = round(index)
        if isfinite(availability[j]):
            raise Refusal("Duplicate acquisition time.")
        availability[j] = known
        if value is not None:
            if not isfinite(value):
                raise Refusal("Signal must be finite.")
            signal[j] = value
    taps = decimation_kernel(d)
    radius = len(taps)//2
    samples, excluded = [], []
    for j in range(0, n, d):
        if j % (128*d) == 0:
            tick(.4+.6*j/n)
        time = r.grid_start_seconds+j/rate
        if j < radius or j+radius >= n:
            excluded.append([j, time, "edge"])
            continue
        window = slice(j-radius, j+radius+1)
        if np.isnan(signal[window]).any():
            excluded.append([j, time, "gap or unavailable"])
            continue
        filtered = float(taps @ signal[window])
        if not isfinite(filtered):
            raise Refusal("Filtered signal exceeds numerical range.")
        samples.append([j, time, filtered, float(availability[window].max()), j-radius, j+radius])
    if not samples:
        raise Refusal("No fully observed filter window at cutoff.")
    return report(f"{len(samples)} filtered readings at {rate/d:g} Hz. {len(excluded)} masked times.",
                  [("Derived trace", ["Index", "Time (s)", f"Value ({unit})", "Known (s)",
                                      "First index", "Last index"], samples),
                   ("Excluded times", ["Index", "Time (s)", "Reason"], excluded),
                   ("Symmetric FIR", ["Taps", "Cutoff (Hz)", "Look-ahead (s)", "Kaiser beta"],
                    [[len(taps), .45*rate/d, radius/rate, 8.6]])],
                  ["Zero-based indices on the declared input grid. No padding or gap filling.",
                   "Offline smoothing uses future samples. Use the known time for subsequent analysis.",
                   "Filtering cannot undo aliasing already present in the source."])


class Alignment(Request):
    """Align two sampled signals within one participant and trial. Enter the signed correction added to channel B times."""
    method: Literal["alignment"] = "alignment"
    participant: str = Field(min_length=1,max_length=120)
    trial_column: Ref
    trial_value: str = Field(min_length=1,max_length=120)
    known_seconds: Ref
    reference_signal: Ref
    second_signal: Ref
    reference_source: str = Field(min_length=3,max_length=200)
    second_source: str = Field(min_length=3,max_length=200)
    frame_and_sign: str = Field(min_length=3,max_length=200)
    synchronization_record: str = Field(min_length=5,max_length=300)
    correction_seconds: float = Field(ge=-3600,le=3600)
    cutoff_seconds: float = Field(gt=0)
    maximum_gap_seconds: float = Field(gt=0)
    continuous_channels: bool = False


class DriftAlignment(Alignment):
    """Fit affine clock bounds from synchronization rows. On these rows enter device time in the time
    column and reference time in the marker column, leaving both signals empty. Known times use reference seconds."""
    method: Literal["drift_alignment"] = "drift_alignment"
    correction_seconds: Literal[0] = 0
    marker_reference: Ref
    marker_error_seconds: float = Field(gt=0, le=10)
    maximum_drift_ppm: float = Field(gt=0, le=100000)
    maximum_clock_uncertainty_seconds: float = Field(gt=0, le=10)


def clock_region(markers, error, ppm):
    """Clip the (rate, reference time at first marker) polygon to every calibration strip."""
    from math import isfinite

    if not 3 <= len(markers) <= 64:
        raise Refusal("Require 3 to 64 available synchronization markers.")
    if any(not isfinite(x) or not isfinite(y) or min(x, y) < 0 or max(x, y) > 1e8 for x, y in markers):
        raise Refusal("Use finite elapsed marker times in seconds.")
    if any(x2 <= x or y2 <= y for (x, y), (x2, y2) in zip(markers, markers[1:])):
        raise Refusal("Resolve duplicate or reversed synchronization markers.")
    start, ref = markers[0]
    drift = ppm * 1e-6
    vertices = [(1-drift, ref-error), (1+drift, ref-error), (1+drift, ref+error), (1-drift, ref+error)]
    for x, y in markers[1:]:
        for sign in (-1, 1):
            clipped = []
            for u, v in zip(vertices, vertices[1:] + vertices[:1]):
                du = sign * (u[0]*(x-start) + u[1] - y) - error
                dv = sign * (v[0]*(x-start) + v[1] - y) - error
                if du <= 0:
                    clipped.append(u)
                if (du <= 0) != (dv <= 0):
                    t = du / (du-dv)
                    clipped.append((u[0]+t*(v[0]-u[0]), u[1]+t*(v[1]-u[1])))
            if not clipped:
                raise Refusal("Inconsistent clock markers for the supplied drift and error bounds.")
            vertices = clipped
    return vertices


def clock_bounds(vertices, elapsed):
    from math import fsum
    mapped = [a*elapsed + b for a, b in vertices]
    return min(mapped), fsum(mapped)/len(mapped), max(mapped)


def drift_alignment(s, r, tick):
    import polars as pl
    from math import isfinite

    if not r.continuous_channels or r.reference_source.strip() == r.second_source.strip():
        raise Refusal("Confirm continuous signals and distinct clock sources.")
    if not all(v.strip() for v in (r.synchronization_record, r.reference_source, r.second_source, r.frame_and_sign)):
        raise Refusal("Describe synchronization, sources and coordinate conventions.")
    person = s.person()
    names = [person, r.trial_column, s.time, r.known_seconds, r.reference_signal, r.second_signal, r.marker_reference]
    if not s.time or len(set(names)) != 7 or "__ordinal" in names or len(s.frame) > 100000:
        raise Refusal("Select distinct columns, a time role and at most 100000 rows.")
    s.category(r.trial_column, 100000)
    units = [s.columns[s.number(c)]["unit"] for c in names[2:]]
    if units[:2] != ["s", "s"] or units[-1] != "s" or not all(units):
        raise Refusal("Use seconds for every clock and specify both signal units.")
    data = s.frame.select(names).with_row_index("__ordinal").filter(
        (pl.col(person).cast(pl.String) == r.participant) & (pl.col(r.trial_column).cast(pl.String) == r.trial_value)
    ).select(["__ordinal", *names[2:]])
    if not 1 <= len(data) <= 20000:
        raise Refusal("Select one trial with up to 20000 rows.")
    markers, ref, device = [], [], []
    delayed = 0
    for i, (ordinal, t, known, x, y, marker) in enumerate(data.iter_rows()):
        if i % 256 == 0:
            tick(.2*i/len(data))
        if known is None or not isfinite(known) or known < 0:
            raise Refusal("Each row needs a reference-clock availability time.")
        if known > r.cutoff_seconds:
            delayed += 1
            continue
        if t is None or not isfinite(t) or t < 0 or sum(v is not None for v in (x, y, marker)) != 1:
            raise Refusal("Use a nonnegative timestamp and exactly one signal or marker per row.")
        series, value = (markers, marker) if marker is not None else (ref, x) if x is not None else (device, y)
        if not isfinite(value) or (series and t <= series[-1][0]):
            raise Refusal("Resolve nonfinite values, duplicates or acquisition clock resets.")
        if (series is ref and t > known) or (series is markers and marker > known):
            raise Refusal("A reference reading cannot be available before acquisition.")
        series.append((t, value, known, ordinal+1))
    if min(len(ref), len(device)) < 2:
        raise Refusal("Require two available readings per signal.")
    vertices = clock_region([(t, y) for t, y, _, _ in markers], r.marker_error_seconds, r.maximum_drift_ppm)
    start = markers[0][0]
    ready = max(m[2] for m in markers)
    mapped = []
    for t, y, known, ordinal in device:
        if not start <= t <= markers[-1][0]:
            raise Refusal("No clock extrapolation beyond synchronization markers.")
        low, centre, high = clock_bounds(vertices, t-start)
        if low < 0 or high > known:
            raise Refusal("Clock uncertainty conflicts with the recorded availability time.")
        if max(high-centre, centre-low) > r.maximum_clock_uncertainty_seconds:
            raise Refusal("Clock uncertainty exceeds the specified tolerance.")
        mapped.append((low, centre, high, y, known, ordinal, t))
    rows, j = [], 0
    for i, (t, x, known, ordinal) in enumerate(ref):
        if i % 128 == 0:
            tick(.2 + .8*i/len(ref))
        while j+1 < len(mapped) and mapped[j+1][1] < t:
            j += 1
        if j+1 == len(mapped) or mapped[j][2] > t or mapped[j+1][0] < t:
            raise Refusal("No stable bracket across all feasible clock corrections.")
        left, right = mapped[j], mapped[j+1]
        gap = (right[6]-left[6]) * max(v[0] for v in vertices)
        if gap > r.maximum_gap_seconds or right[1] <= left[1]:
            raise Refusal("The clock-adjusted sampling gap is unsupported.")
        fraction = (t-left[1])/(right[1]-left[1])
        value = (1-fraction)*left[3] + fraction*right[3]
        if not isfinite(value):
            raise Refusal("Interpolation exceeds numerical range.")
        rows.append([t, x, value, max(known, left[4], right[4], ready), ordinal, left[5], right[5], gap])
    tick(1.)
    result = report(f"{len(rows)} robustly bracketed readings from {len(markers)} synchronization markers.",
        [("Clock calibration", ["Markers", "Available by (s)", "Min rate", "Max rate", "Delayed"],
          [[len(markers), ready, min(v[0] for v in vertices), max(v[0] for v in vertices), delayed]]),
         ("Reference clock", ["Seconds", s.label(r.reference_signal), s.label(r.second_signal), "Known by (s)",
                              "Reference row", "Left row", "Right row", "Max gap (s)"], rows),
         ("Device clock bounds", ["Source row", "Device s", "Earliest s", "Nominal s", "Latest s"],
          [[m[5], m[6], *m[:3]] for m in mapped]),
         ("Synchronization markers", ["Source row", "Device s", "Reference s", "Known by (s)"],
          [[idx, t, y, known] for t, y, known, idx in markers])],
        ["One positive affine clock over this trial. Bounds are conditional on the supplied marker errors and drift.",
         "Nominal interpolation uses the mean of feasible vertices. Timing bounds are not signal confidence limits.",
         "No event interpolation, filtering or causal interpretation. Check bandwidth and device calibration."],
        alignment_version="affine-bounded/1")
    result["left_out"] = delayed
    return result


def alignment(s, r, tick):
    from bisect import bisect_left
    from math import isfinite
    import polars as pl
    if not r.continuous_channels:
        raise Refusal("Confirm continuous signals. Never interpolate events, categories or counts.")
    person = s.person()
    names = [person,r.trial_column,s.time,r.known_seconds,r.reference_signal,r.second_signal]
    if "__source_ordinal" in names or not s.time or len(set(names)) != 6 or len(s.frame)>100000:
        raise Refusal("Choose distinct channels and a time role on at most 100000 rows.")
    s.category(r.trial_column,100000)
    units = [s.columns[s.number(name)]["unit"] for name in names[2:]]
    if units[:2]!=["s","s"] or not all(units):
        raise Refusal("Use seconds for both clocks and specify both signal units.")
    selected = s.frame.select(names).with_row_index("__source_ordinal").filter(
        (pl.col(person).cast(pl.String)==r.participant) &
        (pl.col(r.trial_column).cast(pl.String)==r.trial_value)
    ).select(["__source_ordinal",*names[2:]])
    if not 1 <= len(selected) <= 20000:
        raise Refusal("Select a single trial with 1 to 20000 source rows.")
    a, b = [], []
    delayed = 0
    for i,(index,t,known,x,y) in enumerate(selected.iter_rows()):
        if i%256==0:
            tick(.4*i/len(selected))
        if known is None or not isfinite(known) or known<0:
            raise Refusal("Every selected row needs a knowledge time on the reference clock.")
        if known>r.cutoff_seconds:
            delayed+=1
            continue
        if t is None or not isfinite(t) or (x is None)==(y is None):
            raise Refusal("Enter an event time and exactly one measurement per source row.")
        dest, value, event = (a,x,t) if x is not None else (b,y,t+r.correction_seconds)
        if not isfinite(value) or not 0<=event<=known or (dest and event<=dest[-1][0]):
            raise Refusal("Check clock correction, knowledge times, duplicates and acquisition order.")
        dest.append((event,value,known,index+1))
    if min(len(a),len(b))<2:
        raise Refusal("Require two available samples per channel.")
    times = [row[0] for row in b]
    rows, interpolated = [], 0
    for i,(event,x,known,index) in enumerate(a):
        if i%256==0:
            tick(.4+.6*i/len(a))
        j = bisect_left(times,event)
        if j==len(b) or (j==0 and times[j]!=event):
            raise Refusal("No extrapolation. Every reference sample needs support from the second channel.")
        lo = hi = b[j]
        if times[j]!=event:
            lo=b[j-1]
            gap=hi[0]-lo[0]
            if gap>r.maximum_gap_seconds:
                raise Refusal("Interpolation would cross the specified gap limit.")
            fraction=(event-lo[0])/gap
            y=(1-fraction)*lo[1]+fraction*hi[1]
            interpolated+=1
        else:
            y=hi[1]
        if not isfinite(y):
            raise Refusal("Interpolation is outside the numerical range.")
        rows.append([event,x,y,max(known,lo[2],hi[2]),index,lo[3],hi[3],hi[0]-lo[0]])
    tick(1.)
    return report(f"{len(a)} aligned samples, {interpolated} interpolated. {delayed} rows unavailable at cutoff.",
        [("Alignment audit",["Reference","Second","Interpolated","Unavailable"],[[len(a),len(b),interpolated,delayed]]),
         ("Reference clock",["Seconds",s.label(r.reference_signal),s.label(r.second_signal),"Known by (s)",
          "Reference row","Left row","Right row","Gap (s)"],rows)],
        ["Single trial with a constant clock offset. Verify calibration, drift, bandwidth and frame independently.",
         "Linear interpolation uses both brackets. Use the latest knowledge time for downstream decisions.",
         "Rows are one-based on the selected sheet revision. No filtering, causal inference or independence assumed."],
        alignment_version="linear-as-of/1")


class MeasurementValue(Request):
    """Compare fixed counts of independent binary measurements under a reviewed finite decision model."""
    method: Literal["measurement_value"] = "measurement_value"
    state: Ref
    alternative: Ref
    prior_probability: Ref
    positive_probability: Ref
    utility: Ref
    cost_per_reading: float = Field(ge=0, le=1e9)
    maximum_readings: int = Field(ge=1, le=12)
    draws: int = Field(ge=2048, le=100000, default=16384)
    seed: int = Field(ge=0, le=2147483647)
    decision_model_reference: str = Field(min_length=8, max_length=400)
    measurement_reference: str = Field(min_length=8, max_length=400)
    independent_given_fixed_state: bool = False
    model_qualification_reviewed: bool = False


def measurement_value(s, r, tick):
    from math import comb, fsum, isfinite
    import numpy as np

    if not (r.model_qualification_reviewed and r.independent_given_fixed_state and
            min(len(r.decision_model_reference.strip()), len(r.measurement_reference.strip())) >= 8):
        raise Refusal("Require a reviewed decision model and independent calibrated readings in a fixed state.")
    names = [s.category(r.state, 128), s.category(r.alternative, 32), s.number(r.prior_probability),
             s.number(r.positive_probability), s.number(r.utility)]
    if len(set(names)) != 5 or not 4 <= len(s.frame) <= 4096:
        raise Refusal("Select five distinct columns and one row per state and alternative.")
    unit = s.columns[r.utility]["unit"]
    if not unit or not unit.strip() or any(s.columns[c]["unit"] not in (None, "", "1") for c in names[2:4]):
        raise Refusal("Specify utility units. Enter probabilities as unitless fractions.")
    data, missing = s.complete(*names)
    if missing:
        raise Refusal("No missing state, probability or utility entries are allowed.")
    state_info, payoffs, alternatives = {}, {}, set()
    for state, action, p, q, u in data.iter_rows():
        state, action = str(state).strip(), str(action).strip()
        if not state or not action or (state, action) in payoffs:
            raise Refusal("Use distinct nonempty state and alternative pairs.")
        if not all(map(isfinite, (p, q, u))) or not (0 < p <= 1 and 0 <= q <= 1 and abs(u) <= 1e9):
            raise Refusal("Use positive prior weights, valid reading probabilities and bounded utilities.")
        if state_info.setdefault(state, (p, q)) != (p, q):
            raise Refusal("Probabilities must agree across alternatives in each state.")
        alternatives.add(action)
        payoffs[state, action] = u
    states, actions = sorted(state_info), sorted(alternatives)
    if min(len(states), len(actions)) < 2 or len(payoffs) != len(states)*len(actions):
        raise Refusal("Supply a complete utility grid for at least two states and two alternatives.")
    prior, positive = map(np.array, zip(*(state_info[k] for k in states)))
    if abs(fsum(prior)-1) > 1e-12:
        raise Refusal("Prior probabilities must sum to one across states.")
    prior = prior/prior.sum()
    utility = np.array([[payoffs[k, a] for a in actions] for k in states], dtype=float)
    expected = prior @ utility
    baseline = int(expected.argmax())
    opportunity = utility-utility[:, baseline, None]
    perfect = float(prior @ opportunity.max(axis=1))
    rng = np.random.Generator(np.random.PCG64(r.seed))
    sampled = rng.choice(len(states), size=r.draws, p=prior)
    count = np.zeros(r.draws, dtype=int)
    schedules = [[0, 0., 0., 0., 0., 0.]]
    for n in range(1, r.maximum_readings+1):
        tick(n/(r.maximum_readings+1))
        count += rng.random(r.draws) < positive[sampled]
        policy, gains = [], []
        for k in range(n+1):
            mass = prior*comb(n, k)*positive**k*(1-positive)**(n-k)
            weighted = mass @ opportunity
            policy.append(int(weighted.argmax()))
            gains.append(float(weighted.max()))
        gross = fsum(gains)
        cost = n*r.cost_per_reading
        simulated = opportunity[sampled, np.asarray(policy)[count]]
        schedules.append([n, gross, cost, gross-cost, float(simulated.mean()),
                          float(simulated.std(ddof=1)/np.sqrt(r.draws))])
    return report(f"Fixed measurement schedules under a supplied utility model ({unit}).",
        [(f"Value relative to no measurements ({unit})",
          ["Readings", "Gross value", "Cost", "Net value", "Simulated gross", "Paired MCSE"], schedules),
         (f"Information limits ({unit})", ["No-test expected utility", "Perfect information gain", "Draws", "Seed"],
          [[float(expected[baseline]), perfect, r.draws, r.seed]])],
        ["Assumes fixed states, conditional independence, risk neutrality and the supplied calibration.",
         "Independent simulation checks integration only. It does not verify the decision model or justify action.",
         "Costs use the utility scale. Monte Carlo uncertainty excludes model and calibration error."],
        model_version="finite-binary-information/1")


class RandomSlopes(Request):
    """One future observation per test person. Calibrate scales independently before reviewing outcomes."""
    method: Literal["random_slopes"] = "random_slopes"
    outcome: Ref
    measurement_sd: Ref
    known_day: Ref
    cutoff_day: float = Field(ge=0, le=36500)
    intercept_mean: float
    slope_mean: float
    intercept_prior_sd: float = Field(gt=0, le=1e8)
    slope_prior_sd: float = Field(gt=0, le=1e8)
    person_intercept_sd: float = Field(gt=0, le=1e8)
    person_slope_sd: float = Field(gt=0, le=1e8)
    intercept_slope_correlation: float = Field(gt=-1, lt=1)
    residual_sd: float = Field(gt=0, le=1e8)
    decay_days: float = Field(gt=0, le=36500)
    calibration_record: str = Field(min_length=8, max_length=400)
    design_and_missingness_reviewed: bool = False
    measurement_calibration_verified: bool = False


def random_slopes(s, r, tick):
    from collections import Counter
    from math import isfinite
    from .slopes import fit

    if not r.measurement_calibration_verified:
        raise Refusal("Verify measurement SDs independently for training and future visits. "
                      "Underestimated noise caused severe undercoverage in simulation.")
    if not r.design_and_missingness_reviewed or not r.calibration_record.strip():
        raise Refusal("Review acquisition timing, ignorable missingness and independent calibration.")
    if not s.time or any(s.columns[s.number(c)]["unit"] != "day" for c in (s.time, r.known_day)):
        raise Refusal("Use event and availability days from one common origin.")
    data, unit = inputs(s, [s.person(), s.time, r.known_day], [r.outcome, r.measurement_sd], 256)
    train, test, seen = [], [], set()
    for person, t, known, y, sd in data.iter_rows():
        who = str(person).strip()
        if not who or (who, t) in seen or not all(map(isfinite, (t, known, y, sd))):
            raise Refusal("Require one finite reading per person and time.")
        if not 0 <= t <= 36500 or known < t or not 0 < sd <= 1e8 or abs(y) > 1e12:
            raise Refusal("Check elapsed days, measurement scale and availability.")
        seen.add((who, t))
        if t <= r.cutoff_day < known:
            raise Refusal("Remove delayed training readings unavailable at cutoff.")
        (train if t <= r.cutoff_day else test).append((who, t, y, sd))
    counts = Counter(row[0] for row in train)
    if len(counts) < 8 or min(counts.values()) < 3:
        raise Refusal("Require at least eight training participants with three distinct visits each.")
    if not test or len({row[0] for row in test}) != len(test):
        raise Refusal("Supply one future observation per evaluation participant.")
    tick(.2)
    estimates, scores, tails = fit(sorted(train), sorted(test), [r.intercept_mean, r.slope_mean],
        [r.intercept_prior_sd, r.slope_prior_sd], [r.person_intercept_sd, r.person_slope_sd],
        r.intercept_slope_correlation, r.residual_sd, r.decay_days)
    tick(.95)
    warnings = ["Conditional Gaussian intervals assume externally fixed covariance and independent measurement errors.",
                "Test timing and measurement uncertainty must be known in advance. Higher log score is better.",
                "No causal or treatment-response interpretation. Individual intervals are marginal."]
    if any(not .005 <= p <= .995 for p in tails):
        raise Refusal(f"Predictive diagnostic outside [.005, .995]. Prior tail {tails[0]:.6g}, "
                      f"replicated residual tail {tails[1]:.6g}. Predictions withheld. "
                      "Review independent calibration and model assumptions.")
    warnings.append("Diagnostic checks miss some calibration errors. Triple measurement noise reduced "
                    "returning-participant coverage to 74.95% in the registered stress test.")
    if estimates[0][-1] < .05:
        warnings.append("Less than 5% slope variance reduction. The prior dominates this fit.")
    return report(f"{len(counts)} training participants and {len(test)} future readings. Conditional random slopes.",
        [(f"Coefficients ({unit}, slopes per day)", ["Level", "Person", "Intercept", "Slope", "Slope SD",
          "Low 95%", "High 95%", "Slope contraction"], estimates),
         (f"Future observations ({unit})", ["Group", "Person", "Day", "Actual", "Mean", "Low 95%", "High 95%",
          "Log score", "Shared mean", "Shared low", "Shared high", "Shared log score"], scores),
         ("Predictive checks", ["Prior tail", "Replicated residual tail"], [tails])], warnings)


class Growth(Request):
    """Estimate a shared smooth over study days with random participant intercepts using R and mgcv. Optional posterior sampling conditions on fitted REML scales and masks one central visit per person for interpolation."""
    method: Literal["growth"] = "growth"
    outcome: Ref
    common_time_origin: bool = False
    conditional_posterior: bool = Field(default=False, strict=True)
    chain_seed: int = Field(default=70217, ge=1, le=2147483646)


def growth(s, r, tick):
    import numpy as np
    from . import methods
    if not r.common_time_origin or not s.time or s.columns[s.number(s.time)]["unit"]!="day":
        raise Refusal("Declare study days from a common time origin.")
    who = s.person()
    data, unit = inputs(s, [who,s.time], [r.outcome], 10000)
    people, groups = np.unique(data[who].to_numpy(), return_inverse=True)
    job = "growth_posterior" if r.conditional_posterior else "growth"
    out, proof = methods.call(job, {}, dict(group=groups.astype(float),
        time=data[s.time].to_numpy().astype(float),outcome=data[r.outcome].to_numpy().astype(float)),
        seed=r.chain_seed if r.conditional_posterior else 1, tick=tick)
    if out["curve"].shape != (41,4) or out["diagnostics"].shape != (4,) or np.any(out["curve"][:,2] <= 0):
        raise Refusal("The growth worker returned an invalid grid or uncertainty.")
    proof["mgcv"] = ".".join(str(int(x)) for x in out["mgcv"])
    if r.conditional_posterior:
        from .inference import growth_summary
        return growth_summary(out, proof, people, unit)
    edf, residual, lag, shift = out["diagnostics"].tolist()
    rows = [[day, mean, mean-1.959964*se, mean+1.959964*se, alternate]
            for day,mean,se,alternate in out["curve"].tolist()]
    cautions = ["Gaussian random intercepts and independent equal-variance errors conditional on person.",
                "Pointwise approximate 95% intervals for the population mean within shared time support.",
                "No individual prediction or causal inference. Inspect spacing, residuals and basis sensitivity."]
    if abs(lag)>.3 or shift>.25:
        cautions.insert(0,"Residual dependence or basis sensitivity flagged. Withhold interval interpretation.")
        for row in rows:
            row[2:4] = [None,None]
    return report(f"Shared trajectory over {len(set(groups))} people. Residual SD {residual:.4g} {unit}.",
        [("Growth diagnostics",["Smooth EDF","Residual SD","Adjacent residual correlation","Basis shift in SD"],
          [[edf,residual,lag,shift]]),
         (f"Shared mean ({unit})",["Day","Mean (k=6)","Low","High","Mean (k=10)"],rows)],
        cautions,worker=proof)


class Agreement(Request):
    """Compare two readings taken together at each visit. Differences are second minus first."""
    method: Literal["paired_agreement"] = "paired_agreement"
    first_reading: Ref
    second_reading: Ref
    visit: Ref


class Synthesis(Request):
    """Combine independent estimates with known standard errors. Prespecify heterogeneity in outcome units."""
    method: Literal["synthesis"] = "synthesis"
    study: Ref
    estimate: Ref
    standard_error: Ref
    heterogeneity: float = Field(default=0, ge=0, le=1e12)
    independent_studies: bool = False


def inputs(sheet, keys, measures, limit):
    names = [*keys, *measures]
    if len(names) != len(set(names)) or not set(names) <= sheet.columns.keys():
        raise Refusal("Choose distinct existing columns.")
    if len(sheet.frame) > limit:
        raise Refusal(f"This calculation accepts up to {limit} rows.")
    units = {sheet.columns[sheet.number(c)]["unit"] for c in measures}
    if len(units) != 1 or not all(units):
        raise Refusal("Declare matching units before analysis.")
    used, omitted = sheet.complete(*names)
    if omitted:
        raise Refusal("Incomplete rows. Resolve missingness before analysis.")
    return used, units.pop()


def report(reading, tables, cautions, **details):
    return dict(reading=reading, tables=[dict(title=name, head=head, rows=rows) for name, head, rows in tables],
                left_out=0, checks=[], cautions=cautions, figure=None, status="EXPLORATORY", **details)


def agreement(s, r, **_):
    data, unit = inputs(s, [s.person(), r.visit], [r.first_reading, r.second_reading], 50000)
    rows = [(str(person), str(visit), a, b) for person, visit, a, b in data.iter_rows()]
    result = s.statistic("research.paired_agreement", [unit], rows, policy="balanced-pairs/v1")
    return report(f"Average paired difference {result['bias']:.4g} {unit} across {result['people']} people.",
                  [(f"Second minus first ({unit})", ["Bias", "Low 95% CI", "High 95% CI", "Lower limit", "Upper limit"],
                    [[result["bias"], *result["bias_ci"], *result["limits"]]]),
                   ("Variance components", ["People", "Visits", "Within", "Between"],
                    [[result[k] for k in ("people", "visits", "within", "between")]])],
                  ["Assumes independent people, exchangeable normal errors and constant bias and scatter.",
                   "Limits describe single paired differences. They are estimates without confidence bands."])


def synthesis(s, r, **_):
    if not r.independent_studies:
        raise Refusal("Confirm independent studies after checking samples for overlap.")
    data, unit = inputs(s, [r.study], [r.estimate, r.standard_error], 4096)
    rows = [(str(key), y, se) for key, y, se in data.iter_rows()]
    fit = s.statistic("research.synthesis", [unit], rows, heterogeneity=r.heterogeneity, policy="known-tau/v1")
    return report(f"Combined estimate {fit['estimate']:.4g} {unit} across {len(rows)} studies.",
                  [(f"Normal synthesis ({unit})", ["Estimate", "SE", "Low 95%", "High 95%", "New true effect low", "High"],
                    [[fit["estimate"], fit["se"], *fit["interval"], *fit["true_effect95"]]]),
                   ("Heterogeneity", ["Prespecified SD", "Residual Q", "Degrees of freedom"],
                    [[fit["tau"], fit["residual_q"], fit["df"]]])],
                  ["Assumes independent estimates, known standard errors and fixed heterogeneity.",
                   "The prediction interval excludes sampling error in a new study. Assess study bias separately."])


class TargetTrial(Request):
    question: str = Field(min_length=5, max_length=500)
    eligibility: str = Field(min_length=3, max_length=500)
    time_zero: str = Field(min_length=3, max_length=200)
    follow_up: str = Field(min_length=3, max_length=200)
    adjustment_rationale: str = Field(min_length=10, max_length=500)
    baseline_stratum: Ref
    treatment: Ref
    outcome: Ref
    bias_bound: float = Field(ge=0)
    baseline_precedes_treatment: bool = False


class Standardize(TargetTrial):
    """Fixed-population standardization. Use one row per person, exposure 0 or 1 and baseline strata."""
    method: Literal["standardize"] = "standardize"
    adjustment_graph: str | None = Field(default=None, min_length=4, max_length=2048)


class Augmented(Standardize):
    """Two-fold population contrast under a fixed baseline adjustment set."""
    method: Literal["aipw"] = "aipw"
    assignment_mechanism: str = Field(min_length=8, max_length=500)
    bias_rationale: str = Field(min_length=8, max_length=500)
    split_seed: int = Field(ge=1, le=1000000, strict=True)


def standardize(s, r, **_):
    from .backdoor import adjustment
    graph = (adjustment(r.adjustment_graph, r.treatment, r.outcome, r.baseline_stratum)
             if r.adjustment_graph is not None else None)
    result = _contrast(s, r)
    if graph:
        result["adjustment_graph"] = graph
        result["tables"].insert(-1, dict(title="Assumed causal arrows", head=["From", "To"], rows=graph["edges"]))
        result["cautions"].append(
            "Z blocks back-door paths in the declared graph only. The data cannot verify missing causes.")
    return result


def _contrast(s, r):
    if not r.baseline_precedes_treatment:
        raise Refusal("Confirm the adjustment stratum was measured before treatment.")
    if s.columns.get(r.treatment, {}).get("type") != "integer":
        raise Refusal("Code treatment as an integer, 0 or 1.")
    data, unit = inputs(s, [s.person(), r.baseline_stratum, r.treatment], [r.outcome], 50000)
    rows = [(str(p), str(g), a, y) for p,g,a,y in data.iter_rows()]
    if isinstance(r, Augmented):
        fit = s.statistic("research.aipw", [unit], rows, policy="two-fold-strata/v1",
                          bias_bound=r.bias_bound, seed=r.split_seed)
        return report(f"Adjusted association, 1 minus 0: {fit['estimate']:.4g} {unit}.",
                      [(f"Population contrast ({unit})", ["Difference","SE","Low 95%","High 95%"],
                        [[fit["estimate"],fit["se"],*fit["interval"]]]),
                       ("Training overlap", ["Held-out fold","Stratum","Controls","Treated","Propensity"],fit["overlap"]),
                       ("Weighted effective sample sizes", ["Control","Treated"],[fit["ess"]]),
                       ("Absolute additive bias sensitivity", ["Bound","Lower","Upper"],[[r.bias_bound,*fit["sensitivity"]]])],
                      ["Two-fold AIPW with stratum means and frequencies. Approximate large-sample interval.",
                       "A causal reading requires consistency, no interference, positivity and exchangeability.",
                       "Hidden confounding remains possible. The supplied bound is an assumption."])
    fit = s.statistic("research.standardize", [unit], rows, policy="fixed-strata/v1", bias_bound=r.bias_bound)
    return report(f"Standardized difference for 1 versus 0 is {fit['estimate']:.4g} {unit}.",
                  [(f"Fixed stratum weights ({unit})", ["Difference","SE","Welch df","Low 95%","High 95%"],
                    [[fit["estimate"],fit["se"],fit["df"],*fit["interval"]]]),
                   ("Overlap", ["Stratum","Controls","Treated","Treated fraction","Weight","Difference"],fit["strata"]),
                   ("Absolute additive bias sensitivity", ["Bound","Lower","Upper"], [[r.bias_bound,*fit["sensitivity"]]])],
                  ["A causal reading requires consistency, no interference, positivity and no unmeasured confounding.",
                   "The interval conditions on observed stratum sizes. The bias bound is supplied by the researcher.",
                   "Verify eligibility, temporal ordering and the adjustment rationale independently."])


class Functional(Request):
    """Compare aligned traces on the original physical grid. Use one trial per subject and a time column."""
    method: Literal["functional"] = "functional"
    outcome: Ref
    maximum_gap_seconds: float = Field(gt=0)


class TraceProjection(Functional):
    """Project entire test traces on a training mode. Assign each person to train or test before fitting."""
    method: Literal["trace_projection"] = "trace_projection"
    partition: Ref


def trace_projection(s, r, **_):
    from math import fsum, isfinite

    if not s.time or s.columns[s.time]["unit"] not in ("s", "ms"):
        raise Refusal("Require a physical grid in seconds or milliseconds.")
    keys = [s.person(), s.number(s.time), s.category(r.partition, 2)]
    data, unit = inputs(s, keys, [r.outcome], 100000)
    if unit not in ("N", "m/s", "m", "mm"):
        raise Refusal("Use force, velocity or displacement with supported physical units.")
    scale = 1000 if s.columns[s.time]["unit"] == "ms" else 1
    train, test, groups = [], {}, {}
    for person, time, label, value in data.iter_rows():
        who, t = str(person).strip(), time/scale
        if not who or label not in ("train", "test") or not all(map(isfinite, (value, t))):
            raise Refusal("Use train or test, named people and finite observations.")
        if groups.setdefault(who, label) != label:
            raise Refusal("A person cannot occur in both partitions.")
        if label == "train":
            train.append((who, t, value))
        else:
            trace = test.setdefault(who, {})
            if t in trace:
                raise Refusal("Duplicate evaluation time.")
            trace[t] = value
    if not 1 <= len(test) <= 128 or not train:
        raise Refusal("Require training traces and 1 to 128 held-out people.")
    fit = s.statistic("research.fpca", ["s", unit], train, policy="trapezoid/v1",
                      maximum_gap=r.maximum_gap_seconds)
    grid, mean, mode = (fit[k] for k in ("grid", "mean", "mode"))
    weights = [(grid[min(i+1, len(grid)-1)]-grid[max(i-1, 0)])/2 for i in range(len(grid))]
    results = []
    try:
        for who, trace in sorted(test.items()):
            if sorted(trace) != grid:
                raise Refusal("Test times must exactly match the training grid.")
            delta = [trace[t]-m for t, m in zip(grid, mean)]
            score = fsum(w*d*f for w, d, f in zip(weights, delta, mode))
            baseline = fsum(w*d*d for w, d in zip(weights, delta))
            error = fsum(w*(d-score*f)**2 for w, d, f in zip(weights, delta, mode))
            if not all(map(isfinite, (score, baseline, error))):
                raise ArithmeticError
            results.append([who, score, baseline, error])
    except ArithmeticError as exc:
        raise Refusal("Projection exceeds numerical range.") from exc
    return report(f"First mode trained on {len(fit['people'])} people. Evaluated on {len(test)} others.",
                  [("Training profile", ["Time (s)", f"Mean ({unit})", "Mode (1/√s)"],
                    list(map(list, zip(grid, mean, mode)))),
                   ("Training scores", ["Person", f"Score ({unit}·√s)"],
                    list(map(list, zip(fit["people"], fit["scores"])))),
                   (f"Integrated squared errors (({unit})²·s)",
                    ["Test person", f"Score ({unit}·√s)", "Mean alone", "One mode"], results)],
                  ["Scores use the full held-out trace. This measures reconstruction, not forecasting.",
                   "Confirm the split preceded model selection and identities are unique across partitions."])


class PairedCurve(Functional):
    """Compare paired registered traces on the same physical grid for each independent person."""
    method: Literal["paired_curve"] = "paired_curve"
    baseline: Ref
    registration_record: str = Field(min_length=8, max_length=400)


def functional(s, r, **_):
    if not s.time or s.columns[s.time]["unit"] not in ("s","ms"):
        raise Refusal("Use a numeric time column in seconds or milliseconds.")
    if isinstance(r, PairedCurve):
        data, unit = inputs(s, [s.person(),s.number(s.time)], [r.baseline,r.outcome], 100000)
        if unit not in ("N","m/s","m","mm"):
            raise Refusal("Require comparable force, velocity or displacement units.")
        scale = 1000 if s.columns[s.time]["unit"] == "ms" else 1
        pairs = [(str(p),time/scale,x,y) for p,time,x,y in data.iter_rows()]
        fit = s.statistic("research.paired_curve", ["s",unit], pairs, policy="bonferroni-t/v1",
                          maximum_gap=r.maximum_gap_seconds)
        return report(f"Outcome minus baseline across {fit['people']} people. Simultaneous 95% intervals.",
                      [(f"Paired difference ({unit})", ["Time (s)","Mean","SE","Lower","Upper"],fit["band"])],
                      ["Bonferroni adjustment covers the prespecified grid only, without interpolation.",
                       "Requires independent people, paired protocols and Gaussian differences at each time."])
    data, unit = inputs(s, [s.person(),s.number(s.time)], [r.outcome], 100000)
    if unit not in ("N","m/s","m","mm"):
        raise Refusal("Use force, velocity or displacement with supported physical units.")
    scale = 1000 if s.columns[s.time]["unit"] == "ms" else 1
    rows = [(str(person), time/scale, y) for person,time,y in data.iter_rows()]
    fit = s.statistic("research.fpca", ["s",unit], rows, policy="trapezoid/v1", maximum_gap=r.maximum_gap_seconds)
    return report(f"First functional component explains {100*fit['fraction']:.2f}% of integrated variation.",
                  [("Trace profile", ["Time (s)",f"Mean ({unit})","First mode (1/√s)"],
                    list(map(list,zip(fit["grid"],fit["mean"],fit["mode"])))),
                   ("First component", ["Person",f"Score ({unit}·√s)"],list(map(list,zip(fit["people"],fit["scores"])))),
                   ("Reconstruction", ["Explained share","Residual integrated variance"],
                    [[fit["fraction"],fit["residual_energy"]]])],
                  ["Trapezoidal weights preserve physical timing. No interpolation, warping or smoothing.",
                   "Descriptive modes only. No pointwise significance or causal interpretation."])


class ExposureTwin(Request):
    """Filter one participant through a cutoff day. Use one reading per row, days since origin, normalized daily doses and externally calibrated channel scales."""
    method: Literal["exposure_twin"] = "exposure_twin"
    participant: str = Field(min_length=1, max_length=100)
    known_day: Ref
    daily_dose: Ref
    force_n: Ref
    velocity_m_s: Ref
    cutoff_day: int = Field(ge=8,le=3650)
    decay_days: float = Field(ge=.5,le=90)
    coefficient_prior_sd: float = Field(ge=.01,le=10)
    force_reference: float
    force_per_latent_unit: float = Field(gt=0)
    force_noise_sd: float = Field(gt=0)
    velocity_reference: float
    velocity_per_latent_unit: float = Field(gt=0)
    velocity_noise_sd: float = Field(gt=0)
    calibration_record: str = Field(min_length=8,max_length=400)


class CheckedExposure(ExposureTwin):
    """Screen normalized innovations under the supplied Gaussian calibration before interpretation."""
    method: Literal["checked_exposure"] = "checked_exposure"


class CohortForecast(ExposureTwin):
    """Predict a held-out participant reading at cutoff. Other participants estimate the shared response.
    Coefficient prior SD is between-person variation. Population SD scales the prior on the shared mean."""
    method: Literal["cohort_forecast"] = "cohort_forecast"
    population_sd: float = Field(ge=.01, le=10)


class NewParticipant(CohortForecast):
    """Compare saturating and linear responses using only peers to learn the dose relationship."""
    method: Literal["new_participant"] = "new_participant"


def _exposure_records(selected, r):
    records = []
    for event,known,dose,force,velocity in selected.iter_rows():
        if known > r.cutoff_day:
            continue
        if sum(x is not None for x in (dose,force,velocity)) != 1:
            raise Refusal("Enter exactly one recorded dose or measurement per row.")
        if dose is not None:
            records.append((event,known,"dose",dose,None))
        elif force is not None:
            records.append((event,known,"force",(force-r.force_reference)/r.force_per_latent_unit,
                            r.force_noise_sd/r.force_per_latent_unit))
        else:
            records.append((event,known,"velocity",(velocity-r.velocity_reference)/r.velocity_per_latent_unit,
                            r.velocity_noise_sd/r.velocity_per_latent_unit))
    return records


def _cohort_report(frame, who, names, r, tick):
    import polars as pl
    from .dynamic import cohort_forecast
    if len(r.calibration_record.strip()) < 8:
        raise Refusal("Supply the external calibration record.")
    if frame[r.known_day].null_count() or not frame[r.known_day].is_finite().all():
        raise Refusal("Missing knowledge time.")
    before = frame.filter((pl.col(r.known_day) < r.cutoff_day) |
                          ((pl.col(who).cast(pl.String) == r.participant) &
                           (pl.col(r.known_day) == r.cutoff_day) & (pl.col(names[0]) == r.cutoff_day)))
    if before[who].null_count() or not 9 <= before[who].n_unique() <= 128:
        raise Refusal("Require identified readings for 9 to 128 participants.")
    panel = {}
    for part in before.partition_by(who):
        participant = str(part[who][0])
        if not participant.strip() or participant.strip() != participant or participant in panel:
            raise Refusal("Resolve ambiguous participant identifiers.")
        panel[participant] = _exposure_records(part.select(names), r)
    if isinstance(r, NewParticipant):
        from .saturation import compare
        try:
            shapes, scores = compare(panel, r.participant, r.cutoff_day, r.decay_days,
                                     r.coefficient_prior_sd, r.population_sd, tick)
        except ValueError as error:
            raise Refusal(str(error)) from error
        result = report(f"Day {r.cutoff_day} for {r.participant}. {len(panel)-1} peers supplied all fitted outcomes.",
                        [("Peer evidence", ["Curvature", "Log evidence", "Slope mean", "Slope variance",
                                            "Latent mean", "Latent variance", "Weight"], shapes),
                         ("New participant", ["Channel", "Model", "Observed", "Forecast", "Variance",
                                              "Squared error", "Log loss"], scores)],
                        ["Equal prior mass on k = 0, 0.25 and 1 for dose x/(1+kx). The linear model has k = 0.",
                         "All target outcomes are excluded from fitting. Only target doses before cutoff inform predictions.",
                         "Log loss uses the mixture density per standardized reading. The peer mean is a point baseline.",
                         "Fixed calibrated noise, independent errors and common decay are assumed. Noise shifts can invalidate intervals.",
                         "Exploratory comparison only. Shape weights do not identify a physiological law or treatment effect."],
                        model_version="new-participant-dose-mixture/1", score_method="research.logscore/normal/v1")
        used = sum(len(rows) for person, rows in panel.items() if person != r.participant)
        result["left_out"] = len(frame) - used - r.cutoff_day - len(scores)//3
        return result
    try:
        fit = cohort_forecast(panel, r.participant, r.cutoff_day, r.decay_days,
                              r.coefficient_prior_sd, r.population_sd, tick)
    except ValueError as error:
        raise Refusal(str(error)) from error
    population = fit["population"]
    result = report(f"Day {r.cutoff_day} for {r.participant}. The shared slope uses {fit['peers']} other participants.",
                  [("Peer population", ["Other participants", "Slope mean", "Slope SD", "Target history"],
                    [[fit["peers"], population["mean"], population["variance"]**.5, fit["observations"]]]),
                   ("Before cutoff", ["Model", "Latent mean", "Latent variance", "Slope", "Slope variance", "Covariance"],
                    [[name, model["latent"]["mean"], model["latent"]["variance"], model["coefficient"]["mean"],
                      model["coefficient"]["variance"], model["covariance"]] for name, model in fit["models"].items()]),
                   ("Held-out readings", ["Channel", "Model", "Observed", "Forecast", "Variance", "Squared error", "Log loss"],
                    fit["scores"])],
                  ["Standardized channel units. Only records known strictly before cutoff train the model.",
                   "Fixed Gaussian scales, independent errors and common decay. No causal or empirical validation.",
                   "Tripling measurement noise at prediction time caused undercoverage in synthetic testing. "
                   "Do not interpret predictive variance as calibrated if device noise or protocol changed.",
                   "Log loss is in nats per reading. Point baselines have no predictive distribution.",
                   "One cutoff is a diagnostic. It cannot establish a preferred model."],
                  model_version="cohort-dose-ou/1", score_method="research.logscore/normal/v1")
    result["left_out"] = len(frame) - len(before) + int(before[r.daily_dose].filter(
        before[r.known_day] == r.cutoff_day).is_not_null().sum())
    result["cautions"].append("Excluded rows were unavailable before cutoff or outside the target scoring window.")
    return result


def exposure_twin(s, r, tick):
    import polars as pl
    from .dynamic import exposure_filter
    who = s.person()
    names = [s.time, r.known_day, r.daily_dose, r.force_n, r.velocity_m_s]
    if len(set([who,*names])) != 6 or not s.time or len(s.frame) > 100000:
        raise Refusal("Select a subject, time and distinct channels within the 100000-row limit.")
    for name, unit in zip(names, ["day","day","ratio","N","m/s"]):
        if s.columns[s.number(name)]["unit"] != unit:
            raise Refusal(f"Require {unit} for {name}.")
    if isinstance(r, CohortForecast):
        return _cohort_report(s.frame, who, names, r, tick)
    selected = s.frame.filter(pl.col(who).cast(pl.String)==r.participant).select(names)
    if selected[r.known_day].null_count() or not selected[r.known_day].is_finite().all():
        raise Refusal("Missing knowledge time.")
    records = _exposure_records(selected, r)
    try:
        fit = exposure_filter(records,r.cutoff_day,r.decay_days,r.coefficient_prior_sd,tick)
    except ValueError as error:
        raise Refusal(str(error)) from error
    if isinstance(r, CheckedExposure):
        from .dynamic import innovation_check
        diagnostics = innovation_check(fit["history"])
        ok = diagnostics["compatible"]
        tables = [("Prior predictive check", ["Readings","Sum of squared innovations","Low 99%","High 99%","Lag one"],
                   [[diagnostics[k] for k in ("n","nis","low","high","lag_one")]]),
                  ("One-step predictions", ["Event","Known","Channel","Innovation z","PIT"],
                   [[*row[:3],row[4],pit] for row,pit in zip(fit["history"],diagnostics["pit"])])]
        if ok:
            tables.append(("Conditional estimates", ["Quantity","Mean","Low 95%","High 95%"],
                           [[key,*[fit[key][k] for k in ("mean","low","high")]] for key in ("latent","coefficient")]))
        return report("Within the prior predictive screen. Conditional estimates only." if ok else
                      "Calibration mismatch. State and exposure estimates withheld.", tables,
                      ["Fixed observation schedule, Gaussian prior, known decay and independent channel errors.",
                       "A 99% chi-square screen cannot validate calibration or identify the source of a mismatch.",
                       "Event order uses data known at cutoff. No causal interpretation or training advice."],
                      model_version="dose-ou/1+innovation/1", estimates_withheld=not ok)
    def interval(key):
        return [fit[key][name] for name in ("mean","low","high")]
    return report(f"Day {r.cutoff_day}. Estimated latent deviation {fit['latent']['mean']:.3g} for {r.participant}.",
                  [("Conditional estimates", ["Quantity","Mean","Low 95%","High 95%"],
                    [["State",*interval("latent")],["Coefficient per dose",*interval("coefficient")]]),
                   ("Information", ["Slope variance reduction","State and slope covariance"],
                    [[fit["contraction"],fit["covariance"]]]),
                   ("As of cutoff", ["Event","Known","Channel","Standardized value","Innovation z","Filtered state","SD"],
                    fit["history"])],
                  ["Days start at zero. Dose follows same-time readings. History is reconstructed using knowledge at cutoff.",
                   "Assumes fixed calibration, decay and independent Gaussian errors. Variance reduction is a screening diagnostic.",
                   "Model-conditional association only. No empirical calibration, treatment effect or prescription."],
                  model_version="dose-ou/1")


class Sequential(TargetTrial):
    """Always versus never over two decisions. One row per person, with numeric times in a common unit.
    Treatment is the first decision. Retention equals one when the final outcome is observed."""
    method: Literal["sequential"] = "sequential"
    intermediate_stratum: Ref
    second_treatment: Ref
    retention: Ref
    first_time: Ref
    intermediate_time: Ref
    second_time: Ref
    follow_up_time: Ref
    intervention_definition: str = Field(min_length=5, max_length=500)
    causal_graph: str = Field(min_length=5, max_length=1000)
    missing_outcome_bound: float = Field(ge=0, le=1e12)
    sequential_assumptions_reviewed: bool = False


def sequential(s, r, tick):
    from math import isfinite
    from .sequential import estimate

    if not r.baseline_precedes_treatment or not r.sequential_assumptions_reviewed:
        raise Refusal("Confirm baseline ordering and review treatment and censoring assumptions.")
    if any(not text.strip() for text in (r.question, r.eligibility, r.time_zero, r.follow_up,
                                         r.intervention_definition, r.adjustment_rationale, r.causal_graph)):
        raise Refusal("Describe the target trial, causal graph and adjustment rationale.")
    times = [r.first_time, r.intermediate_time, r.second_time, r.follow_up_time]
    names = [s.person(), r.baseline_stratum, r.treatment, r.intermediate_stratum,
             r.second_treatment, r.retention, r.outcome, *times]
    if len(set(names)) != len(names) or not set(names) <= s.columns.keys():
        raise Refusal("Choose distinct existing columns for the longitudinal design.")
    if len(s.frame) > 50000:
        raise Refusal("Use at most 50000 participants.")
    if any(s.columns[c]["type"] != "integer" for c in (r.treatment, r.second_treatment, r.retention)):
        raise Refusal("Both decisions and retention must use integer columns.")
    s.category(r.baseline_stratum)
    s.category(r.intermediate_stratum)
    units = {s.columns[s.number(t)]["unit"] for t in times}
    if len(units) != 1 or not units <= {"day", "s", "ms", "h", "min"}:
        raise Refusal("Use one declared time unit across all four times.")
    unit = s.columns[s.number(r.outcome)]["unit"]
    if not unit or not unit.strip():
        raise Refusal("Declare a physical unit for the outcome.")
    rows = []
    for person, x, a, l, b, retained, y, t0, t1, t2, t3 in s.frame.select(names).iter_rows():
        if any(t is None or not isfinite(t) for t in (t0, t1, t2, t3)) or not t0 < t1 < t2 < t3:
            raise Refusal("Require ordered decision, intermediate, second decision and follow-up times.")
        if person is None or x is None or l is None:
            raise Refusal("Missing identifier or confounder. Do not impute a history implicitly.")
        rows.append((str(person), str(x), a, str(l), b, retained, y))
    fit = estimate(rows, r.missing_outcome_bound, r.bias_bound, tick)
    return report(f"Always versus never, adjusted difference {fit['estimate']:.4g} {unit} "
                  f"across {fit['n']} people. {fit['missing']} final outcomes missing.",
                  [(f"Two-decision difference ({unit})", ["Estimate", "SE", "Low 95%", "High 95%"],
                    [[fit["estimate"], fit["se"], *fit["interval"]]]),
                   ("Static regimes", ["Both decisions", "G-formula", "Inverse weighted", "Missing fraction",
                                       "Retained on regime", "Effective sample size", "Largest weight"], fit["regimes"]),
                   ("Overlap by history", ["Baseline", "First", "Intermediate", "Second", "People", "Retained",
                                           "P(first)", "P(second)", "P(retained)", "Weight"], fit["overlap"]),
                   (f"Sensitivity envelope ({unit})", ["Missing mean shift", "Contrast bias", "Lower", "Upper"],
                    [[r.missing_outcome_bound, r.bias_bound, *fit["sensitivity"]]])],
                  ["A causal interpretation requires consistency, no interference and sequential exchangeability.",
                   "Assumes independent people and conditionally independent censoring in measured histories.",
                   "Participant jackknife intervals are exploratory. Sparse histories can impair coverage.",
                   "Saturated inverse weighting and g-computation agree algebraically. Neither tests hidden bias.",
                   "Each sensitivity endpoint includes uncertainty from the estimated missing fractions."],
                  model_version="sequential-gformula/2")


METHODS = dict(measurement_value=measurement_value, random_slopes=random_slopes, decimate=decimate, drift_alignment=drift_alignment, sequential=sequential, cohort_forecast=exposure_twin, new_participant=exposure_twin, checked_exposure=exposure_twin, aipw=standardize, paired_curve=functional, growth=growth, alignment=alignment, exposure_twin=exposure_twin, functional=functional, trace_projection=trace_projection, standardize=standardize, paired_agreement=agreement, synthesis=synthesis)
