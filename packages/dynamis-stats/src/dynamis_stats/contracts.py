"""Machine-readable method contracts and a strict JSON request/result boundary.

Four states stay separate for every method: runtime availability, numerical
verification, scientific qualification and empirical validity. None implies another.
"""
from __future__ import annotations

from dataclasses import asdict, is_dataclass
from importlib import import_module
import inspect
import platform

from . import schema
from .canonical import PROFILE, digest

from ._checks import CODES, Refusal
from .registry import CORE_POINT, INFERENCE, OPTIONAL_OUTPUT, REGISTRY, REVISION, fixed_arguments

CONTRACT_SCHEMA = "dynamis-stats/contract-3"
REQUEST_SCHEMA = "dynamis-stats/request-1"
RESULT_SCHEMA = "dynamis-stats/result-3"
IN_PROCESS = frozenset({"uncertainty.normal_mc"})
RUN_FIELDS = {"design_id", "model_revision", "replicate_id", "seed", "value", "sampling", "status"}
LEVEL_FIELDS = {"step", "value", "event", "model_revision"}

DESCRIPTION, MEASUREMENT, TRAINING, SIMULATION, EXPERIMENT = (
    "description", "measurement_error", "training_variability", "simulation_uncertainty", "experimental_inference")

# kernel: (category, independent unit, minimum, assumptions, uncertainty, diagnostics, outputs, reference)
_PAIR = "one uniquely identified reference/candidate pair"
_ERRORS = "version errors bias mae rmse unit"
_ICC = "version model n k icc interval df confidence ms_subject ms_occasion ms_error sem typical_error error_interval error_interval_measure"
_K = {
"descriptive.describe": (DESCRIPTION, "observation", "1 value; 2 for spread",
    "The caller declares the eligible sample. A total is reported only for additive quantities.",
    "none", "n, excluded", "n excluded total minimum maximum mean median variance sd quartiles iqr mad", "Sample moments; Hyndman and Fan (1996) type 7"),
"descriptive.quantile": (DESCRIPTION, "observation", "1 value", "The empirical type 7 definition is wanted.", "none", "none", None, "Hyndman and Fan (1996) type 7"),
"descriptive.mean_interval": (EXPERIMENT, "independent observation", "3 values", "Observations are independent and approximately normal. Serial data from one person are not independent.",
    "Student t interval for the mean, not for a new observation", "n, df, se", "n mean se df confidence interval", "Student (1908)"),
"descriptive.standing": (DESCRIPTION, "reference observation", "1 reference value; spread for scores",
    "The caller selects comparable references and excludes the index value. Direction changes rank, never the z sign.",
    "none", "null score when the reference has no resolved spread", "n rank percentile z robust_z t_score", "Midrank percentile; Iglewicz and Hoaglin (1993) for the MAD scale"),
"descriptive.coefficient_of_variation": (DESCRIPTION, "observation", "2 values", "Ratio scale with the named denominator policy.", "none", "none", None, "Sample SD over the declared denominator"),
"descriptive.paired_correlation": (DESCRIPTION, "pair", "2 pairs with variation in both series", "Pairs are aligned. The line is second on first and is not a measurement-error model.",
    "none; use the registered interval methods", "n", "n pearson spearman r_squared slope intercept", "Pearson product moment; Spearman on midranks"),
"descriptive.correlation_interval": (EXPERIMENT, "independent pair", "5 pairs (Pearson); 8 pairs (Spearman)", "Pairs are independent. Pearson assumes bivariate normality. Repeated pairs from one person overstate n.",
    "approximate Fisher z interval; null at a coefficient of exactly 1 or -1", "none", None, "Fisher (1921); Bonett and Wright (2000) variance for Spearman"),
"descriptive.trend": (DESCRIPTION, "time point", "2 distinct increasing times; at most 1000", "Order and spacing are meaningful. No serial-correlation model is applied.",
    "none", "null tau when every value is tied", "n sen_slope kendall_tau_b", "Sen (1968); Kendall tau-b (1945)"),
"descriptive.linear_trend": (EXPERIMENT, "time point", "4 distinct increasing times; at most 1000", "The trend is linear with independent, equal-variance normal residuals. Serial dependence makes the interval too narrow.",
    "Student t interval with n-2 df", "residual_sd, df", "n slope intercept se df residual_sd confidence interval", "Ordinary least squares"),
"reliability.between_person_share": (TRAINING, "person", "4 people with 3 observations each", "One-way random effects. Within-person variance mixes training change and error and is not a reliability coefficient.",
    "none", "negative_component, k0", "version people n k0 ms_between ms_within between_variance_raw between_share negative_component", "Unbalanced one-way ANOVA estimator; Searle, Casella and McCulloch (1992)"),
"reliability.repeatability": (MEASUREMENT, "person", "3 people by 2 complete occasions", "Balanced, stable people under one protocol, with normal effects for intervals.",
    "F interval for ICC, not truncated at the parameter bound; chi-square interval for the error SD. The agreement interval uses Satterthwaite df and is withheld for two occasions", "mean squares, df. sem is the residual SEM; under agreement it leaves out occasion variance", _ICC, "Shrout and Fleiss (1979); McGraw and Wong (1996)"),
"reliability.rater_reliability": (MEASUREMENT, "person", "3 people by 2 identified columns", "Fully crossed inter-rater columns at one occasion, or one rater at distinct occasions.",
    "as reliability.repeatability", "mean squares, df. sem is the residual SEM; under agreement it leaves out variance between raters or occasions", _ICC + " design rater_ids occasion_ids", "Shrout and Fleiss (1979); McGraw and Wong (1996)"),
"reliability.log_error": (MEASUREMENT, "person", "3 people with 2 positive measurements", "Error is multiplicative and approximately normal on the log scale.",
    "descriptive 95% ratio limits, without an interval for the limits", "magnitude_error_correlation", "log_bias log_sd log_te error_cv ratio_limits magnitude_error_correlation", "Bland and Altman (1986, 1999); Hopkins (2000)"),
"reliability.error_cv": (MEASUREMENT, "caller-supplied estimate", "1 SEM and mean", "Ratio scale, with SEM and mean from the same study.", "none", "none", None, "SEM over the grand mean"),
"reliability.detectable_change": (MEASUREMENT, "caller-supplied estimate", "1 SEM", "The two errors are independent and normal, and SEM is treated as known.", "normal bound; SEM uncertainty is not included", "none", None, "Weir (2005)"),
"reliability.meaningful_change": (DESCRIPTION, "caller-supplied estimate", "1 threshold input", "SWC is 0.2 between-person SD, a convention. SESOI is a separate declared practical threshold.", "none", "none", "swc sesoi", "Hopkins (2004) for SWC; Lakens (2018) for SESOI"),
"reliability.scoped_change": (MEASUREMENT, "one person's change", "1 change and SEM", "SEM comes from the same outcome, unit, protocol, population and schedule. Exceeding noise is not exceeding a practical threshold.",
    "MDC-based change interval with SEM treated as known", "exceeds_noise, exceeds_practical", "change mdc exceeds_noise change_interval sesoi exceeds_practical", "Weir (2005)"),
"reliability.personal_variation": (TRAINING, "successive difference in one person", "3 ordered values", "Estimates pure error only if the true value is stable and errors are independent.", "none; effective_df supports a later interval", "effective_df",
    "scope n differences effective_df half_mean_squared_difference", "von Neumann (1941)"),
"reliability.shrink_change": (MEASUREMENT, "one person's change", "1 change with its variance", "The caller justifies a normal prior and known variances for this scope.", "none; the point is a posterior mean", "weight, unshrunk",
    "scope unshrunk shrunk weight measurement_variance prior_mean prior_variance", "Normal-normal conjugate posterior"),
"reliability.empirical_shrink_changes": (MEASUREMENT, "person", "3 independent changes", "People are exchangeable with known measurement variances. Prior uncertainty is ignored.", "none", "prior_variance truncated at zero, weight, unshrunk",
    "scope prior_mean prior_variance estimates", "Efron and Morris (1975), moment prior"),
"agreement.ordered_errors": (MEASUREMENT, _PAIR, "3 pairs", "Difference is candidate minus reference in one unit.", "none", "errors", _ERRORS, "Mean, mean absolute and root mean square error"),
"agreement.prescription_errors": (TRAINING, "one linked session", "5 linked sessions", "Performed minus prescribed. Compliance is not measurement error.", "descriptive mean ± 1.96 SD for this window", "n, errors", _ERRORS + " n descriptive_limits", "Mean and SD of linked differences"),
"agreement.limits_of_agreement": (MEASUREMENT, _PAIR + " per independent unit", "3 pairs", "Differences are approximately normal with constant bias and spread. Limits do not establish interchangeability.",
    "two named approximate standard errors for each limit; limit_se_core is defined for 95% limits only", "bias_se, limit_se_core, limit_se_normal", _ERRORS + " n difference_sd confidence limits bias_se limit_se_core limit_se_normal", "Bland and Altman (1986, 1999)"),
"agreement.heteroscedasticity": (DESCRIPTION, _PAIR, "4 pairs with varying means", "Slope and rank association are descriptive and share the same pairs.", "none", "null association when residual size does not vary",
    "n slope intercept rank_association unit", "Bland and Altman (1999), section 3.2"),
"agreement.repeated_limits": (MEASUREMENT, "person", "3 people with repeated pairs; at most 1000 pairs", "Random person effect in the differences, with the true value allowed to vary.", "none for the limits; unavailable here",
    "between_variance_raw, negative_component", "version n subjects weighting bias within_variance between_variance_raw negative_component difference_sd confidence limits unit", "Bland and Altman (2007)"),
"agreement.deming": (MEASUREMENT, _PAIR, "3 pairs with resolved covariance", "Linear relation with a known constant error variance ratio, candidate over reference.", "none; unavailable here", "none",
    "version slope intercept variance_ratio reference_unit candidate_unit", "Deming (1943); Linnet (1993)"),
"agreement.passing_bablok": (MEASUREMENT, _PAIR, "3 pairs, positive association; at most 1000", "Linear relation with positive slope and similar error distributions. Pairs with equal reference values are left out, not counted as infinite slopes.", "normal-approximation rank interval; null with ties or out-of-range ranks",
    "slope_count, shift, ties", "version slope intercept slope_interval confidence slope_count shift ties reference_unit candidate_unit", "Passing and Bablok (1983)"),
"agreement.window_statistics": (DESCRIPTION, "sample in one trace", "2 increasing times within the declared gap", "The signal is linear between samples.", "none", "n, duration",
    "n duration minimum maximum sample_mean sample_rms time_mean time_rms time_integral", "Exact integral of a piecewise-linear signal"),
"contrasts.paired_change": (EXPERIMENT, "person", "3 complete people; 5 for the average-variance effect", "People are independent and differences approximately normal. Incomplete people are excluded and listed.",
    "95% t interval; noncentral t inversion for difference SD, withheld if unresolved or |t| >= 10000. RMS delta approximation withheld below 12 complete pairs", "excluded, df", "n df difference ci p signed_rank_p difference_sd rms_sd correction g_difference g_difference_ci g_rms g_rms_ci subjects excluded direction effect_intervals",
    "Student t; Wilcoxon (1945); Hedges (1981); Cumming (2012) for the average-variance effect"),
"contrasts.compare_groups": (EXPERIMENT, "person", "3 people in each of 2 to 12 groups", "People are independent and appear in one group. Rank tests concern distributions, not means.",
    "95% Welch interval; approximate normal interval for g_pooled; Games-Howell simultaneous interval for 3 or more groups", "excluded, omnibus, df", "groups pairs omnibus excluded rank_family rank_holm direction intervals", "Welch (1947, 1951); Games and Howell (1976); Mann and Whitney (1947); Kruskal and Wallis (1952)"),
"contrasts.repeated_measures": (EXPERIMENT, "person", "3 people complete in 2 to 12 conditions", "People are independent. Complete-case analysis assumes missingness is unrelated to outcome.",
    "pointwise 95% t intervals with Holm-adjusted p values; effect intervals as contrasts.paired_change", "epsilon, excluded", "n subjects excluded conditions pairs omnibus family p_holm rank_holm intervals", "Greenhouse and Geisser (1959); Friedman (1937); Holm (1979)"),
"contrasts.holm": (EXPERIMENT, "test in one declared family", "0 to 10000 tests", "The family is complete and declared before looking at results. Any dependence is allowed.", "familywise error control", "none", None, "Holm (1979)"),
"ensemble.precision_replicates": (SIMULATION, "independent replicate", "a planning SD and target half-width", "The planning SD is prespecified and replicates are independent. The width is planned, not guaranteed.", "expected half-width", "expected_half_width",
    "replicates expected_half_width confidence", "Student t half-width"),
"ensemble.additive_sobol": (SIMULATION, "model input", "1 to 32 inputs", "The model is linear and additive with independent uniform inputs.", "exact", "variance", "variance first total", "Sobol (1993)"),
"ensemble.summarize_ensemble": (SIMULATION, "independent replicate", "1 run; 2 successful IID runs for MCSE", "Only declared IID replicates with distinct seeds support MCSE. MCSE does not describe people or model error.",
    "t interval for the replicate mean; withheld after a failed run", "failed_replicates, interval_reason", "design_id model_revision sampling count successful failed_replicates mean sd quantiles mcse mean_interval interval_reason", "Monte Carlo standard error"),
"ensemble.compare_designs": (SIMULATION, "matched replicate", "matching replicate IDs and seeds", "Common random numbers with one model revision. The contrast is not a trial effect.",
    "as ensemble.summarize_ensemble", "pairs, summary", "left_design right_design pairs summary", "Paired differences under common random numbers"),
"ensemble.linear_covariance": (SIMULATION, "model input", "1 to 32 inputs", "The local linearization is adequate over the input uncertainty.", "first-order covariance", "none", None, "JCGM 102:2011, linear propagation"),
"ensemble.propagate_normal": (SIMULATION, "seeded draw", "2 to 100000 draws", "Inputs are jointly normal and the mapping is deterministic and trusted.", "sample covariance and quantiles; model error is excluded", "seed, draws", "seed draws mean covariance quantiles", "JCGM 101:2008, Monte Carlo propagation"),
"ensemble.refinement_order": (SIMULATION, "refinement level", "3 levels with one refinement ratio", "The response is in the asymptotic, monotone range.", "none", "ratio, differences", "order ratio differences event model_revision", "Roache (1994)"),
}


# Outputs compared with references/r.tsv: another implementation | the published formula rewritten.
# Outputs that are not listed are covered only by package tests.
_CHECKED = {
"agreement.deming": "intercept slope | ",
"agreement.errors": "bias | mae rmse",
"agreement.heteroscedasticity": "intercept rank_association slope | ",
"agreement.limits.repeated": "within_variance | between_variance_raw limits",
"agreement.limits.single": "bias | limit_se_core limit_se_normal limits mae rmse",
"agreement.passing_bablok": " | intercept slope slope_interval",
"agreement.prescription": "bias | descriptive_limits mae rmse",
"association.pearson_interval": "value | ",
"association.pearson_spearman": "intercept pearson r_squared slope spearman | ",
"association.spearman_interval": " | value",
"change.detectable": " | value",
"change.meaningful": " | swc",
"change.personal_variation": " | effective_df half_mean_squared_difference",
"change.scoped": " | change_interval mdc",
"change.shrink": " | shrunk weight",
"change.shrink_empirical": " | estimates.shrunk prior_variance",
"contrast.independent": "omnibus.kruskal.p omnibus.kruskal.statistic omnibus.welch.p omnibus.welch.statistic pairs.ci pairs.df pairs.p pairs.rank_p rank_holm | pairs.g_pooled pairs.g_pooled_ci pairs.games_howell_ci pairs.games_howell_p",
"contrast.paired": "ci difference p signed_rank_p | g_difference g_difference_ci g_rms g_rms_ci",
"contrast.repeated": "omnibus.friedman.p omnibus.friedman.statistic omnibus.gg.p omnibus.gg.statistic p_holm pairs.ci pairs.difference | omnibus.gg.epsilon",
"descriptive.cv.absolute_mean": " | value",
"descriptive.cv.positive_mean": " | value",
"descriptive.cv.positive_values": " | value",
"descriptive.mean_interval": "interval | se",
"descriptive.quantile.type7": "value | ",
"descriptive.sample": "iqr mad mean median quartiles sd total variance | ",
"multiplicity.holm": "value | ",
"reliability.error_cv": " | value",
"reliability.icc.agreement": "icc ms_error ms_occasion ms_subject | error_interval icc interval sem",
"reliability.icc.agreement.point": "icc ms_error ms_occasion ms_subject | icc sem",
"reliability.icc.consistency": "icc ms_error ms_occasion ms_subject | error_interval icc interval sem",
"reliability.icc.consistency.point": "icc ms_error ms_occasion ms_subject | icc sem",
"reliability.icc.one_way": "icc ms_error ms_occasion ms_subject | error_interval icc interval sem",
"reliability.icc.one_way.point": "icc ms_error ms_occasion ms_subject | icc sem",
"reliability.log_error": "log_bias log_sd magnitude_error_correlation | error_cv ratio_limits",
"reliability.rater": "icc | icc interval",
"reliability.rater.point": "icc | icc",
"reliability.repeatability": "icc | error_interval icc typical_error",
"reliability.repeatability.point": "icc | icc typical_error",
"reliability.training_share": "ms_within | between_share between_variance_raw",
"simulation.additive_sobol": " | first variance",
"simulation.ensemble": "mcse mean_interval | ",
"simulation.paired_designs": "summary.mean summary.mean_interval | ",
"simulation.precision": " | replicates",
"simulation.refinement": " | order",
"simulation.window": "time_integral time_mean time_rms | sample_rms",
"standing.sportsagentslab": "rank z | percentile robust_z",
"standing.workoutpal": "rank z | percentile robust_z",
"trend.ols": "intercept interval residual_sd se slope | ",
"trend.sen_kendall": "kendall_tau_b | sen_slope",
"uncertainty.linear": " | value",
"uncertainty.normal_mc": "covariance | ",
}


def _callable(method):
    module, name = method.kernel.split(".")
    return getattr(import_module(f".{module}", __package__), name)


def contract(method) -> dict:
    """The full contract of one stable method."""
    category, unit, minimum, assumptions, uncertainty, diagnostics, outputs, reference = _K[method.kernel]
    parameters = inspect.signature(_callable(method)).parameters
    arguments = {}
    for name, p in parameters.items():
        if p.kind is p.VAR_KEYWORD:  # rater_reliability forwards these to repeatability.
            arguments |= {"confidence": {"required": False, "default": 0.95}, "interval": {"required": False, "default": True}}
        else:
            required = p.default is p.empty
            arguments[name] = {"required": required} | ({} if required else {"default": _plain(p.default)})
    for name in fixed_arguments(method):
        del arguments[name]
    for key, spec in arguments.items():
        spec["schema"] = schema.argument(method.id, key)
    input_schema = schema.obj({k: a["schema"] for k, a in arguments.items()},
                              {k for k, a in arguments.items() if not a["required"]})
    if method.id == "change.shrink":
        input_schema["anyOf"] = [dict(properties={k: {"exclusiveMinimum": 0}})
                                 for k in ("measurement_variance", "prior_variance")]
    if method.id == "change.meaningful":
        input_schema["anyOf"] = [dict(required=[k], properties={k: schema.NUM}) for k in arguments]
    if method.id == "descriptive.sample":
        input_schema["properties"]["values"] = schema.argument(method.id, "values") | {"contains": schema.NUM}
        input_schema["if"] = dict(required=["omit_missing"], properties={"omit_missing": {"const": True}})
        input_schema["else"] = dict(properties={"values": {"items": schema.NUM}})
    point = method.id.endswith(".point")
    core = method.runtime is None and method.id not in OPTIONAL_OUTPUT
    return asdict(method) | dict(
        input_schema=input_schema, result_schema=schema.result(method.id, outputs),
        restrictions=dict(claim="candidate", validated_inference=False, empirical=False,
                          uncertainty="point only" if point else uncertainty),
        category=category, independent_unit=unit, minimum=minimum, assumptions=assumptions,
        uncertainty="none; this reference returns the point estimate only" if point else uncertainty,
        diagnostics=diagnostics, arguments=arguments, outputs=outputs.split() if outputs else "single value or list",
        reference=reference, serialized=method.id not in IN_PROCESS,
        missing="null rows are excluded and reported" if method.kernel.startswith("contrasts.") and method.kernel != "contrasts.holm"
        else "null cells are excluded only with omit_missing" if method.kernel == "descriptive.describe" else "refused",
        states=dict(
            runtime="core" if core else "core point estimate, optional interval" if method.runtime is None or method.kernel in CORE_POINT else "inference",
            numerical=dict(zip(("separate", "formula"), (part.split() for part in _CHECKED[method.id].split("|")))),
            scientific="candidate; independent scientific approval pending",
            empirical="not established"))


def contracts() -> dict:
    """Every stable contract, the refusal vocabulary and the package identity, with a digest."""
    body = dict(schema_version=CONTRACT_SCHEMA, revision=REVISION, inference=dict(INFERENCE), refusals=dict(CODES),
                catalogue_sha256=REGISTRY.catalogue()["catalogue_sha256"],
                methods=[contract(REGISTRY.methods[identity]) for identity in sorted(REGISTRY.methods)])
    return body | {"contract_sha256": digest(body)}


def _plain(value):
    """Convert a kernel result to strict JSON values."""
    if is_dataclass(value):
        return _plain(asdict(value))
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _records(items, fields, optional, cls):
    if not isinstance(items, list) or any(not isinstance(i, dict) or not fields - optional <= i.keys() <= fields for i in items):
        raise Refusal("INVALID_INPUT", f"Supply {cls.__name__} records with the declared fields.")
    return [cls(**item) for item in items]


def _inputs(method, inputs):
    from .ensemble import RefinementLevel, RunSummary
    records = {"ensemble.summarize_ensemble": ("runs",), "ensemble.compare_designs": ("left", "right"), "ensemble.refinement_order": ("levels",)}
    inputs = dict(inputs)
    for name in records.get(method.kernel, ()):
        if name in inputs:
            level = name == "levels"
            inputs[name] = _records(inputs[name], LEVEL_FIELDS if level else RUN_FIELDS,
                                    set() if level else {"sampling", "status"}, RefinementLevel if level else RunSummary)
    return inputs


def qualification(identity=None, value=None):
    """Only positive evidence may raise an inference or empirical claim."""
    if identity is None:
        return dict(execution="refused", scientific="refused", inference="not_validated",
                    empirical="not_established", intervals={})
    intervals = {}
    if identity.startswith("association.") and identity.endswith("_interval"):
        intervals["value"] = "nominal"

    def inspect_fields(row, path=""):
        if not isinstance(row, dict):
            return
        for key, v in row.items():
            if key in ("ci", "interval") or key.endswith(("_interval", "_ci")):
                if v is not None:
                    state = "nominal"
                elif key == "games_howell_ci" or ("icc" in row and row["confidence"] is None):
                    state = "not_requested"
                elif key in ("slope_interval", "g_difference_ci") or (
                        key == "mean_interval" and row["mcse"] == 0):
                    state = "undefined"
                else:
                    state = "withheld"
                intervals[path + key] = state
            elif key == "summary":
                inspect_fields(v, path + key + ".")
            elif key == "pairs":
                for i, pair in enumerate(v):
                    inspect_fields(pair, f"pairs.{i}.")

    inspect_fields(value)
    return dict(execution="succeeded", scientific="restricted" if set(intervals.values()) & {"withheld", "undefined"} else "candidate",
                inference="not_validated", empirical="not_established", intervals=intervals)



def evaluate(request: dict) -> dict:
    """Run one JSON request against a stable method. Refusals are returned with a stable code, never as a partial result."""
    envelope = dict(schema_version=RESULT_SCHEMA, status="refused", value=None, refusal=None, provenance=None, result_sha256=None)
    try:
        if not isinstance(request, dict) or request.keys() != {"schema_version", "reference", "inputs"} or not isinstance(request["inputs"], dict):
            raise Refusal("MALFORMED_REQUEST", "A request contains exactly schema_version, reference and inputs.")
        if request["schema_version"] != REQUEST_SCHEMA:
            raise Refusal("UNSUPPORTED_SCHEMA", "Unsupported request schema version.")
        try:
            identity = digest(request)
        except (TypeError, ValueError, RecursionError, OverflowError) as error:
            raise Refusal("MALFORMED_REQUEST", "A request must be strict finite JSON.") from error
        method = REGISTRY.resolve(request["reference"])
        envelope["provenance"] = dict(package="dynamis-stats", revision=REVISION, catalogue_sha256=REGISTRY.catalogue()["catalogue_sha256"],
                                      method=method.id, method_version=method.method_version, policy=method.policy,
                                      units=list(request["reference"]["units"]), request_sha256=identity,
                                      python=platform.python_version(), inference=None, canonicalization=PROFILE)
        if method.id in IN_PROCESS:
            raise Refusal("IN_PROCESS_ONLY", "This method needs a trusted local callable. Bind it in process.")
        kernel = REGISTRY.bind(request["reference"])
        arguments, inputs = contract(method)["arguments"], _inputs(method, request["inputs"])
        missing = {name for name, a in arguments.items() if a["required"]} - inputs.keys()
        if missing or inputs.keys() - arguments.keys():
            raise Refusal("INVALID_INPUT", f"Missing inputs {sorted(missing)}; unknown inputs {sorted(inputs.keys() - arguments.keys())}.")
        units = request["reference"]["units"]
        if "reference_unit" in inputs and [inputs["reference_unit"], inputs["candidate_unit"]] != [units[0], units[-1]]:
            raise Refusal("UNIT_MISMATCH", "Input units must match the units of the method reference.")
        for name, arg in inputs.items():
            if (name == "scope" or name.endswith("_scope")) and (not isinstance(arg, str) or not arg.strip()):
                raise Refusal("INVALID_INPUT", "Scopes must be nonblank strings.")
        value = _plain(kernel(**inputs))
        if value is None:
            raise Refusal("INTERVAL_UNDEFINED", "No finite interval is available at this boundary.")
        summary = value.get("summary", value) if isinstance(value, dict) else {}
        # A withheld ICC may still have consumed SciPy for the TE interval.
        point_only = method.kernel in CORE_POINT and value["error_interval"] is None
        if (method.runtime and not point_only) or summary.get("mean_interval"):
            envelope["provenance"]["inference"] = dict(INFERENCE)
        envelope |= dict(status="ok", value=value, result_sha256=digest(value))
    except Refusal as error:
        envelope["refusal"] = dict(code=error.code, message=str(error))
    except ImportError as error:
        envelope["refusal"] = dict(code="RUNTIME_UNAVAILABLE", message=str(error))
    envelope["qualification"] = qualification(method.id, value) if envelope["status"] == "ok" else qualification()
    envelope["evidence_sha256"] = digest(envelope)
    return envelope


def verify_evidence(request, envelope):
    """Require exact same-profile replay, including all interval paths and digests.

    Validate the published schema first. Replay is deliberately host-specific.
    """
    from .canonical import canonical
    expected = evaluate(request)
    if canonical(expected) != canonical(envelope):
        raise ValueError("Evidence does not match the request and local execution.")
    return True
