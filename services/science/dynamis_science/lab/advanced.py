"""Bounded data-sheet adapters for the versioned DynamisStats research registry."""
from typing import Literal

from pydantic import Field

from .response import Refusal
from .sheets import Ref
from .squad import Request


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


class Growth(Request):
    """Estimate a shared smooth over study days with random participant intercepts using R and mgcv."""
    method: Literal["growth"] = "growth"
    outcome: Ref
    common_time_origin: bool = False


def growth(s, r, tick):
    import numpy as np
    from . import methods
    if not r.common_time_origin or not s.time or s.columns[s.number(s.time)]["unit"]!="day":
        raise Refusal("Declare study days from a common time origin.")
    who = s.person()
    data, unit = inputs(s, [who,s.time], [r.outcome], 10000)
    _, groups = np.unique(data[who].to_numpy(), return_inverse=True)
    out, proof = methods.call("growth", {}, dict(group=groups.astype(float),
        time=data[s.time].to_numpy().astype(float),outcome=data[r.outcome].to_numpy().astype(float)), tick=tick)
    if out["curve"].shape != (41,4) or out["diagnostics"].shape != (4,) or np.any(out["curve"][:,2] <= 0):
        raise Refusal("The growth worker returned an invalid grid or uncertainty.")
    proof["mgcv"] = ".".join(str(int(x)) for x in out["mgcv"])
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


class Standardize(Request):
    """Fixed-population standardization. Use one row per person, exposure 0 or 1 and baseline strata."""
    method: Literal["standardize"] = "standardize"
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


class Augmented(Standardize):
    """Two-fold population contrast under a fixed baseline adjustment set."""
    method: Literal["aipw"] = "aipw"
    assignment_mechanism: str = Field(min_length=8, max_length=500)
    bias_rationale: str = Field(min_length=8, max_length=500)
    split_seed: int = Field(ge=1, le=1000000, strict=True)


def standardize(s, r, **_):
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


class Sequential(Standardize):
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
                   "The nominal interval uses participant influence functions. Sparse histories can impair coverage.",
                   "Saturated inverse weighting and g-computation agree algebraically. Neither tests hidden bias.",
                   "Sensitivity expands the interval by the assumed cellwise missing mean shift and contrast bias."],
                  model_version="sequential-gformula/1")


METHODS = dict(sequential=sequential, paired_curve=functional, aipw=standardize, growth=growth, alignment=alignment, functional=functional, standardize=standardize, paired_agreement=agreement, synthesis=synthesis)
