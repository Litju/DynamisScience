"""Bounded data-sheet adapters for the versioned DynamisStats research registry."""
from typing import Literal

from pydantic import Field

from .response import Refusal
from .sheets import Ref
from .squad import Request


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


METHODS = dict(aipw=standardize, growth=growth, standardize=standardize, paired_agreement=agreement, synthesis=synthesis)
