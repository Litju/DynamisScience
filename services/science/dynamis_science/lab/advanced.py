"""Bounded data-sheet adapters for the versioned DynamisStats research registry."""
from typing import Literal

from pydantic import Field

from .response import Refusal
from .sheets import Ref
from .squad import Request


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


METHODS = dict(random_slopes=random_slopes, sequential=sequential, aipw=standardize, growth=growth, standardize=standardize, paired_agreement=agreement, synthesis=synthesis)
