"""Bounded data-sheet adapters for the versioned DynamisStats research registry."""
from typing import Literal

from pydantic import Field

from .response import Refusal
from .sheets import Ref
from .squad import Request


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


def standardize(s, r, **_):
    if not r.baseline_precedes_treatment:
        raise Refusal("Confirm the adjustment stratum was measured before treatment.")
    if s.columns.get(r.treatment, {}).get("type") != "integer":
        raise Refusal("Code treatment as an integer, 0 or 1.")
    data, unit = inputs(s, [s.person(), r.baseline_stratum, r.treatment], [r.outcome], 50000)
    rows = [(str(p), str(g), a, y) for p,g,a,y in data.iter_rows()]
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


def functional(s, r, **_):
    if not s.time or s.columns[s.time]["unit"] not in ("s","ms"):
        raise Refusal("Use a numeric time column in seconds or milliseconds.")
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


METHODS = dict(functional=functional, standardize=standardize, paired_agreement=agreement, synthesis=synthesis)
