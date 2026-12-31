"""Sport models: load against velocity, work capacity between efforts, and beat-to-beat heart-rate variability."""
from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field, model_validator
from scipy import stats

from .response import Refusal
from .sheets import QUANTITY, UNITS, Ref
from .squad import Request


# Stress findings in docs/lab/{recovery-speed-stress,nn-spectrum-sensitivity}.md.
RECOVERY_SHIFT = ("Do not transfer the fitted speed across changes in recovery dynamics. "
                  "After a simulated slowing, the prediction limits covered only 1 of 800 later observations.")
SPECTRAL_LEAKAGE = ("Near 0.15 Hz, spectral leakage can put most power in the opposite band. "
                    "Interpolation can attenuate power. These bands cannot identify a physiological mechanism.")


def historical_context(body: dict) -> dict:
    """Display current restrictions alongside exact historical records without altering them."""
    messages = {"conditional-recovery/1": RECOVERY_SHIFT, "rr-welch/1": SPECTRAL_LEAKAGE}
    warnings = list(body.get("cautions", []))
    for node in [body, *body.get("nodes", [])]:
        if isinstance(node, dict) and (message := messages.get(node.get("model_version"))):
            if not any(message in caution for caution in warnings):
                warnings.append(message)
    return body if warnings == body.get("cautions", []) else body | dict(cautions=warnings)


class LoadVelocity(Request):
    """The heaviest load each person could lift once, from the speed of lighter lifts. The speed of a true maximum, and how much it varies between persons, must come from you."""
    method: Literal["load_velocity"] = "load_velocity"
    load: Ref
    velocity: Ref
    velocity_at_max: float = Field(gt=0, le=2)               # in the unit of the velocity column
    velocity_at_max_sd: float = Field(ge=0, le=.5)


class WorkBalance(Request):
    """How much work above the critical power or speed is left during an intermittent session, and how fast it comes back (differential W′ balance). For individual recovery, use one row per independent trial. Set time to trial chronology, intensity to recovery W, duration in s and recovered work in J. Use separately calibrated fixed CP and W′ with SEs set to zero. Session gap and simulation settings apply only to continuous sessions."""
    method: Literal["work_balance"] = "work_balance"
    intensity: Ref
    time: Ref
    critical: float = Field(gt=0)                           # in the unit of the intensity column
    critical_se: float = Field(ge=0)
    capacity: float = Field(gt=0)                           # J for W, J/kg for W/kg, m for speeds
    capacity_se: float = Field(ge=0)
    correlation: float = Field(default=0., ge=-.99, le=.99)   # of the two errors; usually negative when both come from one fit
    recovery_duration: Ref | None = None
    recovered_work: Ref | None = None
    independent_depletion_trials_reviewed: bool = Field(default=False, strict=True)
    later_trials: int = Field(default=2, ge=2, le=30)
    maximum_gap: float = Field(default=5., gt=0, le=60)      # s
    draws: int = Field(default=2000, ge=1000, le=10000)
    seed: int = Field(default=1, ge=0, le=2147483647)

    @model_validator(mode="after")
    def _known(self):
        if self.critical_se > self.critical / 4 or self.capacity_se > self.capacity / 2:
            raise ValueError("The critical intensity or the capacity is known too poorly to follow a balance.")
        return self


class HeartVariability(Request):
    """RMSSD and SDNN. Optional Welch spectrum requires one stationary resting NN series, contiguous beats, a protocol column and 300 seconds of coverage. Confirm rhythm, device, posture, breathing and artifact review."""
    method: Literal["heart_variability"] = "heart_variability"
    interval: Ref
    recording: Ref
    beat: Ref
    welch_spectrum: bool = Field(default=False, strict=True)
    stationary_resting_nn_reviewed: bool = Field(default=False, strict=True)
    largest_jump: float = Field(default=20., ge=5, le=50)    # % from the median of the beats around it


def _table(title, head, rows):
    return dict(title=title, head=head, rows=rows)


def load_velocity(s, r, **_):
    from .analyse import _done, _fmt

    who, load, speed = s.person(), s.number(r.load), s.number(r.velocity)
    unit, pace = s.columns[load]["unit"], s.columns[speed]["unit"]
    if QUANTITY.get(unit) not in ("mass", "force") or QUANTITY.get(pace) != "speed":
        raise Refusal("The load needs a unit of mass or force, and the velocity a unit of speed.")
    if load == speed:
        raise Refusal("Choose different columns for the load and the velocity.")
    used, lost = s.complete(who, load, speed)
    if (used[load] <= 0).any() or (used[speed] <= 0).any():
        raise Refusal("Loads and velocities must be above zero.")
    fits, skipped = [], []
    for (p,), g in sorted(used.partition_by(who, as_dict=True).items(), key=lambda q: str(q[0])):
        # The fastest lift at each load: slower repetitions show tiredness or less effort, not the relation.
        best = g.group_by(load).agg(pl.col(speed).max()).sort(load)
        x, y = (best[c].to_numpy().astype(float) for c in (load, speed))
        if len(x) < 4:
            skipped.append([str(p), f"{len(x)} different loads; 4 are needed"])
        elif x[-1] < 1.5 * x[0]:
            skipped.append([str(p), "the heaviest load is less than 1.5 times the lightest"])
        else:
            X = np.c_[np.ones(len(x)), x - x.mean()]
            b = np.linalg.lstsq(X, y, rcond=None)[0]
            fits.append((str(p), b, x, y, y - X @ b))
    if not fits:
        raise Refusal(f"Nobody has usable lifts. {skipped[0][0]}: {skipped[0][1]}.")
    df = sum(len(f[2]) - 2 for f in fits)
    var = sum(f[4] @ f[4] for f in fits) / df                # scatter taken as the same for everybody
    if var <= 1e-20:
        raise Refusal("The lifts lie exactly on the lines, so there is no error to judge against.")
    q, rows, lines = stats.t.ppf(.975, df), [], []
    for p, b, x, y, _ in fits:
        # Fieller: every load whose line speed could equal the speed of a true maximum.
        gap, sxx = b[0] - r.velocity_at_max, ((x - x.mean()) ** 2).sum()
        a = b[1] ** 2 - q * q * var / sxx
        if b[1] >= 0 or a <= 0:
            skipped.append([p, "velocity does not fall clearly with load"])
            continue
        spread = q * q * (var / len(x) + r.velocity_at_max_sd ** 2)
        middle, half = -gap * b[1] / a, np.sqrt(max(0., (gap * b[1]) ** 2 - a * (gap * gap - spread))) / a
        top = -gap / b[1] + x.mean()
        low, high = x.mean() + middle - half, x.mean() + middle + half
        if top <= x[0]:
            skipped.append([p, "every lift was slower than the stated speed of a maximum"])
            continue
        if x[-1] < .6 * top:
            skipped.append([p, f"the heaviest lift is only {100 * x[-1] / top:.0f}% of the estimated maximum; lift at least 60%"])
            continue
        rows.append([p, len(x), float(top), float(low), float(high), float(100 * x[-1] / top)])
        lines.append([p, float(b[0] - b[1] * x.mean()), float(b[1])])
    if not rows:
        raise Refusal(f"Nobody has a usable line. {skipped[0][0]}: {skipped[0][1]}.")
    tables = [_table("Estimated heaviest single lift", ["Person", "Loads", f"Maximum ({unit})", "Low 95%", "High 95%", "Heaviest lift, % of it"], rows),
              _table("Line of each person", ["Person", f"Velocity at no load ({pace})", f"Change per {unit}"], lines)]
    if skipped:
        tables.append(_table("Persons left out", ["Person", "Why"], skipped))
    cautions = ["Every lift must be done as fast as possible. The sheet cannot show that.",
                f"The answer rests on a maximum moving at {_fmt(r.velocity_at_max)} {pace}. That speed belongs to one exercise and one technique.",
                "A straight line is assumed. This is an estimate, not a tested maximum, and no reason to load a person with it."]
    if r.velocity_at_max_sd == 0:
        cautions.insert(0, "You stated that everybody reaches a maximum at exactly the same speed. That is hardly ever true, so these ranges are too narrow.")
    if any(row[5] < 80 for row in rows):
        cautions.insert(0, "For some persons the heaviest lift was under 80% of the estimate. A small bend in the line would move it.")
    if skipped:
        cautions.append(f"{len(skipped)} persons were left out; the reasons are in a table.")
    c = rows[0]
    reading = (f"{c[0]} could lift about {_fmt(c[2])} {unit} once, 95% range {_fmt(c[3])} to {_fmt(c[4])}." if len(rows) == 1 else
               f"The estimated maximum runs from {_fmt(min(x[2] for x in rows))} to {_fmt(max(x[2] for x in rows))} {unit} in {len(rows)} persons.")
    return _done(reading, tables, lost, cautions, [dict(name=f"Scatter of one lift around the line ({pace})", rows=[[float(var ** .5)]])],
                 dict(kind="points", x=load, y=speed, subject=who), persons=len(rows), model_version="load-velocity-fieller/1")


def balance(step, work, critical, capacity, speed=1.):
    """Work left after each step of constant intensity. Exact within a step: linear loss above the critical intensity, exponential return below it."""
    left, out = np.broadcast_to(np.asarray(capacity, float), np.broadcast_shapes(np.shape(critical), np.shape(capacity))).copy(), []
    for dt, p in zip(step, work):
        over = p - critical
        back = capacity - (capacity - left) * np.exp(np.minimum(over, 0) * speed * dt / capacity)
        left = np.where(over > 0, left - over * dt, back)
        out.append(left)
    return np.array(out)


def _recovery_trials(s, r):
    from .analyse import _done

    if not r.independent_depletion_trials_reviewed or not r.recovery_duration or not r.recovered_work:
        raise Refusal("Confirm independent complete-depletion trials and select duration and recovered work.")
    if r.critical_se or r.capacity_se or r.correlation:
        raise Refusal("This conditional model requires fixed, independently calibrated CP and W′.")
    person = s.person()
    names = [r.time, r.intensity, r.recovery_duration, r.recovered_work]
    if len(set([person, *names])) != 5:
        raise Refusal("Choose separate columns for trial chronology, power, duration and work.")
    units = [s.columns[s.number(k)]["unit"] for k in names]
    if QUANTITY.get(units[0]) != "time" or units[1:] != ["W", "s", "J"]:
        raise Refusal("Use a trial clock with units, recovery power in W, duration in s and work in J.")
    frame = s.frame
    n = len(frame) - r.later_trials
    if n < 6 or len(frame) > 100:
        raise Refusal("Use at least six earlier trials plus later trials, up to 100 in total.")
    protocols = [k for k, v in s.columns.items() if v.get("role") == "protocol"]
    if not protocols or set(protocols).intersection(names) or any(
            frame[k].null_count() or frame[k].n_unique() != 1 or not str(frame[k][0]).strip()
            for k in [person, *protocols]):
        raise Refusal("Choose one person and one complete depletion and recovery protocol.")
    clock, power, duration, work = frame.select(names).to_numpy().astype(float).T
    if not np.isfinite([clock, power, duration, work]).all() or np.any(np.diff(clock) <= 0):
        raise Refusal("Supply complete trials in strictly increasing chronological order.")
    if np.ptp(power) or not 0 <= power[0] < r.critical or np.any(duration <= 0):
        raise Refusal("Use one constant subcritical recovery power and positive durations.")
    earlier = duration[:n]
    if len(np.unique(earlier)) < 3 or earlier.max() < 2*earlier.min():
        raise Refusal("Require three training durations spanning at least a factor of two.")
    if duration.min() < earlier.min() or duration.max() > earlier.max():
        raise Refusal("Do not extrapolate beyond the earlier recovery durations.")
    if np.any(work <= 0) or np.any(work >= r.capacity):
        raise Refusal("Observed work must lie strictly between zero and calibrated capacity.")
    x = duration*(r.critical-power)/r.capacity
    y = -np.log1p(-work[:n]/r.capacity)
    info = x[:n] @ x[:n]
    if not np.isfinite(info) or info <= 0:
        raise Refusal("No usable recovery exposure.")
    rate = (x[:n] @ y)/info
    residual = y-rate*x[:n]
    sd = np.sqrt(residual @ residual/(n-1))
    width = stats.t.ppf(.975, n-1)*sd
    half = width/np.sqrt(info)
    if not np.isfinite(rate+half) or rate <= half or sd <= np.finfo(float).eps:
        raise Refusal("Recovery speed or residual uncertainty is unresolved.")
    center = rate*x[n:]
    radius = width*np.sqrt(1+x[n:]**2/info)
    if np.any(center <= radius):
        raise Refusal("Prediction limits extend outside positive recovery.")
    def recovered(z):
        return -r.capacity*np.expm1(-z)
    prediction, baseline = recovered(center), recovered(x[n:])
    actual = work[n:]
    limits = recovered(center+np.array([[-1], [1]])*radius)
    if np.any(limits >= r.capacity):
        raise Refusal("Prediction saturates at capacity.")
    rows = np.column_stack((clock[n:], prediction, *limits, actual, baseline, duration[n:])).tolist()
    errors = [float(np.median(np.abs(actual-v))) for v in (prediction, baseline)]
    return _done(f"Conditional recovery speed for {frame[person][0]} at {power[0]:g} W, {rate:.3g} times the reference.",
                 [_table("Individual recovery", ["Speed", "Low 95%", "High 95%", "Residual SD (log deficit)", "Earlier trials"],
                         [[float(rate), float(rate-half), float(rate+half), float(sd), n]]),
                  _table("Later trials", [f"Clock ({units[0]})", "Median (J)", "Low 95%", "High 95%", "Observed (J)",
                                          "Unit speed (J)", "Duration (s)"], rows),
                  _table("Median absolute error", ["Individual (J)", "Unit speed (J)", "Later trials"],
                         [[*errors, r.later_trials]])], 0,
                 ["Exploratory single-rate model with independent Gaussian errors on log remaining deficit.",
                  RECOVERY_SHIFT,
                  "Prediction limits condition on fixed CP and capacity. They exclude calibration uncertainty.",
                  "Only this power and tested duration range apply. Later errors do not establish superiority or readiness."],
                 model_version="conditional-recovery/1")


def work_balance(s, r, tick=lambda f: None):
    from .analyse import _done, _fmt

    if r.recovery_duration or r.recovered_work or r.independent_depletion_trials_reviewed or r.later_trials != 2:
        return _recovery_trials(s, r)
    s.number(r.intensity), s.number(r.time)
    pu, tu = s.columns[r.intensity]["unit"], s.columns[r.time]["unit"]
    kinds = {"W": (1, "W′", "J"), "W/kg": (1, "W′", "J/kg"), "m/s": (1, "D′", "m"), "km/h": (1 / 3.6, "D′", "m")}
    if pu not in kinds or QUANTITY.get(tu) != "time":
        raise Refusal("The intensity needs W, W/kg, m/s or km/h, and the time a unit such as s or min.")
    if r.intensity == r.time:
        raise Refusal("Choose different columns for the intensity and the time.")
    size, name, wu = kinds[pu]
    names = [r.time, r.intensity, *([s.subject] if s.subject else [])]
    used, lost = s.complete(*names)
    if s.subject and used[s.subject].n_unique() > 1:
        raise Refusal("This method follows one person in one session. Filter the sheet to one first.")
    used = used.sort(r.time)
    t, p = used[r.time].to_numpy().astype(float) * UNITS["time"][tu], used[r.intensity].to_numpy().astype(float) * size
    if not (np.isfinite(t).all() and np.isfinite(p).all()) or (p < 0).any():
        raise Refusal("Times and intensities must be finite, and intensities not below zero.")
    if len(t) < 10 or len(t) > 20000:
        raise Refusal("Give 10 to 20,000 samples of one session.")
    dt = np.diff(t)
    if (dt <= 0).any():
        raise Refusal("Every time may appear once.")
    if dt.max() > r.maximum_gap * (1 + 1e-9):
        raise Refusal(f"There is a gap of {dt.max():.3g} s. The balance during it is unknown.")
    cp, w, cs, ws = r.critical * size, r.capacity, r.critical_se * size, r.capacity_se
    if not (p > cp).any():
        raise Refusal("No sample lies above the critical intensity, so nothing is used up.")
    level = p[:-1]                                           # a sample holds until the next one
    main = balance(dt, level, cp, w)
    rng = np.random.Generator(np.random.PCG64(r.seed))
    a, b = rng.normal(size=(2, r.draws))
    c, k = cp + cs * a, w + ws * (r.correlation * a + np.sqrt(1 - r.correlation ** 2) * b)
    fine = (c > 0) & (k > .05 * w)
    if fine.mean() < .99:
        raise Refusal("The critical intensity or the capacity is known too poorly to follow a balance.")
    c, k = c[fine], k[fine]
    drawn = balance(dt, level, c, k)
    tick(1.)
    low, high = np.quantile(drawn, [.025, .975], axis=1)
    lowest, i = drawn.min(0), int(main.argmin())
    speeds = [[f"{v} times", float(m.min()), float(m[-1])] for v in (.5, 1, 2) for m in [balance(dt, level, cp, w, v)]]
    keep = np.unique(np.r_[np.linspace(0, len(main) - 1, min(len(main), 400)).astype(int), i])
    clock = t[1:] / UNITS["time"][tu]
    cautions = ["Recovery follows the published differential model. Real recovery differs between persons, with the intensity of the rest and with repetition; see the table of other speeds.",
                "The range covers only the stated errors of the critical intensity and the capacity.",
                "This describes one session. It is no measure of health or readiness."]
    if main[i] < 0:
        cautions.insert(0, f"The balance falls below zero, which cannot happen. The critical intensity or {name} is set too low for this person, or the recovery is faster than assumed.")
    if r.critical_se == 0 or r.capacity_se == 0:
        cautions.insert(0, "You stated an error of zero for the critical intensity or the capacity, so the range is too narrow.")
    if cs and ws and r.correlation == 0:
        cautions.append("The two errors were taken as unrelated. When both come from one fit they usually pull in opposite directions.")
    return _done(f"The lowest balance is {_fmt(main[i])} {wu}, {100 * main[i] / w:.0f}% of {name}, at {_fmt(clock[i])} {tu}.",
                 [_table("Balance", ["Point", f"{name} left ({wu})", "Low 95%", "High 95%"],
                         [["Lowest", float(main[i]), *(float(v) for v in np.quantile(lowest, [.025, .975]))], ["End", float(main[-1]), float(low[-1]), float(high[-1])]]),
                  _table("If recovery is slower or faster", ["Recovery speed", f"Lowest ({wu})", f"End ({wu})"], speeds),
                  _table("Session", [f"Time ({tu})", f"{name} left ({wu})", "Low 95%", "High 95%"], [[float(clock[j]), float(main[j]), float(low[j]), float(high[j])] for j in keep])],
                 lost, cautions, [dict(name="Draws and seed", rows=[[r.draws, r.seed]])], values=len(t), model_version="differential-balance/1")


def beats(x, jump):
    """Which beats count: inside 300 to 2000 ms, and close to the median of the five beats on each side."""
    pad = np.pad(x, 5, mode="reflect")
    around = np.median(np.delete(np.lib.stride_tricks.sliding_window_view(pad, 11), 5, axis=1), axis=1)
    return (x >= 300) & (x <= 2000) & (np.abs(x / around - 1) <= jump / 100)


def _nn_spectrum(intervals):
    """Intervals in ms at their ending beats. No imputation or extrapolation."""
    from scipy.signal import periodogram

    if np.any(intervals >= 1250):
        raise Refusal("The beat spacing is too long for the full high-frequency band.")
    end = np.cumsum(intervals) / 1000
    if end[-1] - end[0] < 300:
        raise Refusal("Supply at least 300 seconds between the first and last interval anchors.")
    signal = np.interp(np.arange(1200) / 4, end - end[0], intervals)
    segments = np.stack([signal[i:i+480] for i in range(0, 721, 240)])
    hz, density = periodogram(segments, fs=4, window="hann", detrend="constant", scaling="density")
    lf = (hz >= .04) & (hz < .15)
    hf = (hz >= .15) & (hz <= .4)
    powers = np.column_stack([density[:, band].sum(axis=1) / 120 for band in (lf, hf)])
    if not np.isfinite(powers).all() or np.any(np.ptp(segments, axis=1) == 0):
        raise Refusal("Every spectral segment must contain finite variation.")
    spectrum = np.column_stack([hz, density.mean(axis=0)])[lf | hf]
    return [_table("Welch band power", ["Band", "Mean (ms²)", "Segment minimum (ms²)", "Segment maximum (ms²)"],
                   [[label, float(v.mean()), float(v.min()), float(v.max())]
                    for label, v in zip(("LF [0.04, 0.15) Hz", "HF [0.15, 0.40] Hz"), powers.T)]),
            _table("NN spectral density", ["Frequency (Hz)", "Density (ms²/Hz)"], spectrum.tolist()),
            _table("Overlapping segments", ["Start (s)", "LF (ms²)", "HF (ms²)"],
                   [[i*60, *v] for i, v in enumerate(powers.tolist())])]


def heart_variability(s, r, **_):
    from .analyse import _done, _fmt

    who, rr, rec, beat = s.person(), s.number(r.interval), r.recording, s.number(r.beat)
    if rec not in s.columns:
        raise Refusal(f"There is no column {rec!r}.")
    if len({who, rr, rec, beat}) < 4:
        raise Refusal("Use each column once.")
    unit = s.columns[rr]["unit"]
    if QUANTITY.get(unit) != "time":
        raise Refusal("State the unit of the intervals first, ms or s.")
    size = 1000 * UNITS["time"][unit]
    used = s.frame.select(who, rec, beat, rr)
    if used.select(who, rec, beat).null_count().sum_horizontal()[0]:
        raise Refusal("Every row needs its person, recording and beat number, also when the interval is missing.")
    spectral = []
    if r.welch_spectrum:
        if not r.stationary_resting_nn_reviewed:
            raise Refusal("Confirm stationary resting NN intervals and review artifacts and acquisition conditions.")
        if unit not in ("ms", "s") or used.select(who, rec).n_unique() != 1:
            raise Refusal("Choose a single recording with intervals in ms or s.")
        protocols = [k for k, field in s.columns.items() if field.get("role") == "protocol"]
        if not protocols or any(s.frame[k].n_unique() != 1 or s.frame[k].null_count()
                                or not str(s.frame[k][0]).strip() for k in protocols):
            raise Refusal("Identify one complete protocol including device, posture and breathing conditions.")
        index = used[beat].cast(pl.Float64).to_numpy()
        if not np.isfinite(index).all() or np.any(index % 1) or np.any(np.diff(index) != 1):
            raise Refusal("Provide contiguous integer beat numbers in acquisition order.")
    rows, skipped, lost = [], [], used[rr].null_count()
    for (p, n), g in sorted(used.partition_by(who, rec, as_dict=True).items(), key=lambda q: (str(q[0][0]), q[0][1])):
        g = g.sort(beat)
        order, x = g[beat].to_numpy().astype(float), g[rr].cast(pl.Float64).fill_null(float("nan")).to_numpy() * size
        if (np.diff(order) <= 0).any():
            raise Refusal(f"{p}, {n}: every beat may appear once.")
        known = np.isfinite(x)
        good = known.copy()
        if known.sum() >= 11:
            good[known] = beats(x[known], r.largest_jump)
        if r.welch_spectrum:
            if len(x) < 11 or not good.all():
                raise Refusal("Spectral analysis requires complete NN intervals without rejected beats.")
            spectral = _nn_spectrum(x)
        out = 1 - good.mean()
        next_to = good[1:] & good[:-1] & (np.diff(order) == 1)          # a difference over a lost beat is no difference of neighbours
        d = np.diff(x)[next_to]
        if good.sum() < 120 or len(d) < 100:
            skipped.append([str(p), str(n), f"{int(good.sum())} usable beats; 120 are needed"])
        elif out > .05:
            skipped.append([str(p), str(n), f"{100 * out:.0f}% of the beats are missing or jump; the limit is 5%"])
        elif np.ptp(d) == 0:
            skipped.append([str(p), str(n), "the intervals do not vary"])
        else:
            # Neighbouring differences are linked, so the error comes from the means of ten stretches.
            power = np.array([v.mean() for v in np.array_split(d * d, 10)])
            m, e = (d * d).mean(), power.std(ddof=1) / np.sqrt(10) * stats.t.ppf(.975, 9)
            rows.append([str(p), n if isinstance(n, (int, float)) else str(n), int(good.sum()), float(100 * out), float(60000 / x[good].mean()), float(np.sqrt(m)),
                         *(float(np.sqrt(m) * np.exp(k * e / (2 * m))) for k in (-1, 1)), float(x[good].std(ddof=1)), float(np.log(np.sqrt(m)))])
    if not rows:
        raise Refusal(f"No recording can be used. {skipped[0][0]}, {skipped[0][1]}: {skipped[0][2]}.")
    tables = [_table("Each recording", ["Person", "Recording", "Beats", "Left out, %", "Heart rate (bpm)", "RMSSD (ms)", "Low 95%", "High 95%", "SDNN (ms)", "ln RMSSD"], rows)]
    if skipped:
        tables.append(_table("Recordings left out", ["Person", "Recording", "Why"], skipped))
    cautions = ["Compare recordings only of the same length, posture, time of day and device. Breathing alone changes these numbers.",
                "The range covers beat-to-beat variation inside one recording. Two recordings of one person differ by more than that.",
                "These numbers do not show a state of health, stress or readiness."]
    if skipped:
        cautions.append(f"{len(skipped)} recordings were left out; the reasons are in a table.")
    c = rows[0]
    reading = (f"{c[0]}: RMSSD {_fmt(c[5])} ms, 95% range {_fmt(c[6])} to {_fmt(c[7])}, at {_fmt(c[4])} beats per minute." if len(rows) == 1 else
               f"RMSSD runs from {_fmt(min(x[5] for x in rows))} to {_fmt(max(x[5] for x in rows))} ms over {len(rows)} recordings.")
    if spectral:
        tables.extend(spectral)
        cautions.extend(["First 300 s from the first interval endpoint. Linear interpolation at 4 Hz. "
                         "Welch density with four mean-centered 120 s Hann segments, 60 s overlap.",
                         "Segment ranges describe variation, not confidence limits. Time summaries use all beats.", SPECTRAL_LEAKAGE])
    return _done(reading, tables, lost, cautions, [dict(name="Largest jump kept, %", rows=[[r.largest_jump]])], recordings=len(rows), model_version="rr-welch/1" if spectral else "rr-time-domain/1")


REQUESTS = LoadVelocity | WorkBalance | HeartVariability
METHODS = dict(load_velocity=load_velocity, work_balance=work_balance, heart_variability=heart_variability)
TITLES = dict(load_velocity="Heaviest lift from bar speed", work_balance="Work left between efforts", heart_variability="Heart-rate variability")
