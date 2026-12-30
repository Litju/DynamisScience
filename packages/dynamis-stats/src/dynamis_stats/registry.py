"""Versioned local method metadata. Product adapters establish data eligibility and rights."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from importlib import import_module
from importlib.util import find_spec
import json
from types import MappingProxyType

from ._checks import Refusal

SCHEMA_VERSION = "dynamis-stats/local-1"
REVISION = "0.3.1"
# Point estimates of these kernels run in the core, so binding never needs the runtime.
CORE_POINT = frozenset({"reliability.repeatability", "reliability.rater_reliability"})
# Core methods that withhold only this output, with a reason, when the runtime is absent.
OPTIONAL_OUTPUT = MappingProxyType({"simulation.ensemble": "mean_interval", "simulation.paired_designs": "mean_interval"})
INFERENCE = MappingProxyType({"numpy": "2.5.3", "scipy": "1.18.1"})


def require_inference():
    """Check the actual imported providers, including in a frozen application."""
    for name, pin in INFERENCE.items():
        try:
            if find_spec(name) is None:
                raise ImportError
            found = import_module(name).__version__
        except (AttributeError, ImportError, OSError, ValueError) as exc:
            raise ImportError(f"The pinned {name} {pin} runtime is unavailable.") from exc
        if found != pin:
            raise ImportError(f"Expected {name} {pin}, found {found}.")
    try:
        import_module("scipy.stats")
    except (ImportError, OSError, ValueError) as exc:
        raise ImportError("The pinned scipy.stats provider is unavailable.") from exc


@dataclass(frozen=True, slots=True)
class Method:
    id: str
    row: int
    estimand: str
    unit_policy: str
    design: str
    kernel: str
    policy: str = "default/v1"
    runtime: str | None = None
    evidence: str = "candidate"
    method_version: str = "1.0.0"
    implementation_version: str = REVISION


def digest(value) -> str:
    """Historical Python JSON identity. Use canonical.digest for result-2 evidence."""
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _signed(entries):
    body = {"schema_version": SCHEMA_VERSION, "methods": entries}
    return body | {"catalogue_sha256": digest(body)}


def fixed_arguments(method: Method) -> dict:
    """Arguments decided by the method reference, which a caller may not repeat."""
    parameter = {"descriptive.standing": "mad_policy", "descriptive.coefficient_of_variation": "policy",
                 "descriptive.correlation_interval": "policy", "reliability.repeatability": "model"}.get(method.kernel)
    fixed = {} if not parameter or method.policy == "default/v1" else {parameter: method.policy}
    return fixed | ({"interval": False} if method.id.endswith(".point") else {})


class Registry:
    """Read-only exact resolution. Nothing is installed, imported, or executed here."""

    def __init__(self, methods):
        entries = {}
        for method in methods:
            if method.id in entries:
                raise ValueError(f"Duplicate provider for {method.id}.")
            entries[method.id] = method
        self.methods = MappingProxyType(entries)

    def resolve(self, request: dict) -> Method:
        fields = {"schema_version", "method", "method_version", "policy", "units"}
        if not isinstance(request, dict) or request.keys() != fields:
            raise Refusal("MALFORMED_REQUEST", "A method reference must contain exactly the registered reference fields.")
        if request["schema_version"] != SCHEMA_VERSION:
            raise Refusal("UNSUPPORTED_SCHEMA", "Unsupported statistical reference schema version.")
        identity = request["method"]
        if not isinstance(identity, str) or identity not in self.methods:
            raise Refusal("UNKNOWN_METHOD", "Unknown statistical method.")
        method = self.methods[identity]
        if (request["method_version"], request["policy"]) != (method.method_version, method.policy):
            raise Refusal("INCOMPATIBLE_VERSION", "Incompatible method version or statistical policy.")
        units = request["units"]
        if not isinstance(units, list) or not units or len(units) > 32 or any(
            not isinstance(unit, str) or not unit.strip() or len(unit) > 48 for unit in units
        ):
            raise Refusal("UNIT_MISMATCH", "Declare the units of the aligned inputs.")
        if method.unit_policy == "same" and len(set(units)) != 1:
            raise Refusal("UNIT_MISMATCH", "Convert compatible inputs to the same unit before comparison.")
        if method.unit_policy in ("paired", "time-and-outcome") and len(units) != 2:
            raise Refusal("UNIT_MISMATCH", "Declare one unit for each of the two input roles.")
        if method.unit_policy == "dimensionless" and any(unit != "1" for unit in units):
            raise Refusal("UNIT_MISMATCH", "This method requires dimensionless inputs (unit 1).")
        return method

    def capability(self, request: dict) -> dict:
        method = self.resolve(request)
        output = OPTIONAL_OUTPUT.get(method.id)
        result = {"method": asdict(method), "status": "available", "reason": None, "withheld": []}
        try:
            if method.runtime or output:
                require_inference()
        except ImportError as error:
            result["reason"] = str(error)
            if method.runtime:
                result["status"] = "unavailable"
            else:
                result["withheld"] = [output]
        return result

    def catalogue(self) -> dict:
        entries = [asdict(self.methods[identity]) for identity in sorted(self.methods)]
        return _signed(entries)

    def bind(self, request: dict):
        """Resolve an approved combination for a trusted in-process adapter."""
        method = self.resolve(request)
        if method.runtime and method.kernel not in CORE_POINT:
            require_inference()
        module, name = method.kernel.split(".")
        if module not in {"descriptive", "reliability", "agreement", "contrasts", "ensemble", "research"} or name.startswith("_"):
            raise Refusal("UNKNOWN_METHOD", "No local binding is registered for this kernel.")
        function = getattr(import_module(f".{module}", __package__), name)
        fixed = fixed_arguments(method)
        if not fixed:
            return function

        def bound(*args, **kwargs):
            if fixed.keys() & kwargs.keys():
                raise Refusal("MALFORMED_REQUEST", "The selected method reference already fixes this policy.")
            return function(*args, **kwargs, **fixed)

        return bound


REGISTRY = Registry((
    Method("descriptive.sample", 1, "Sample summaries and type 7 quartiles", "same", "A declared eligible univariate sample", "descriptive.describe"),
    Method("descriptive.quantile.type7", 2, "Linearly interpolated empirical quantile", "same", "A declared eligible univariate sample", "descriptive.quantile"),
    Method("standing.workoutpal", 4, "Standing in a declared reference set", "same", "Reference window selected and index observation excluded upstream", "descriptive.standing", "workoutpal/v1"),
    Method("standing.sportsagentslab", 5, "Standing in a declared reference set", "same", "Measurement-compatible reference set selected upstream", "descriptive.standing", "sportsagentslab/v1"),
    Method("descriptive.cv.positive_mean", 6, "Sample SD relative to a positive mean", "same", "Ratio scale; approved positive denominator", "descriptive.coefficient_of_variation", "positive-mean/v1"),
    Method("descriptive.cv.positive_values", 6, "Sample SD relative to a mean of positive values", "same", "Strictly positive ratio-scale sample", "descriptive.coefficient_of_variation", "positive-values/v1"),
    Method("descriptive.cv.absolute_mean", 6, "Sample SD relative to the absolute mean", "same", "Declared ratio scale and nonzero mean", "descriptive.coefficient_of_variation", "absolute-mean/v1"),
    Method("trend.sen_kendall", 11, "Sen slope and Kendall tau-b", "time-and-outcome", "Ordered distinct elapsed times", "descriptive.trend"),
    Method("association.pearson_spearman", 12, "Pearson, midrank Spearman and second-on-first line", "paired", "Aligned finite pairs with variation in both quantities", "descriptive.paired_correlation"),
    Method("association.pearson_interval", 12, "Approximate Fisher interval for Pearson r", "dimensionless", "At least five independent pairs", "descriptive.correlation_interval", "pearson-fisher/v1"),
    Method("association.spearman_interval", 12, "Approximate WorkoutPal interval for Spearman rho", "dimensionless", "At least eight independent pairs", "descriptive.correlation_interval", "spearman-workoutpal/v1"),
    Method("reliability.training_share", 10, "Unequal one-way between-person training share", "same", "Four or more athletes with at least three observations each", "reliability.between_person_share"),
    Method("reliability.repeatability", 13, "Residual SEM and paired typical error", "same", "Complete balanced people by occasion", "reliability.repeatability", runtime="scipy"),
    Method("reliability.repeatability.point", 13, "Residual SEM and paired typical error", "same", "Complete balanced people by occasion", "reliability.repeatability"),
    Method("reliability.icc.one_way", 14, "Single-measure one-way random ICC", "same", "Balanced interchangeable occasions", "reliability.repeatability", "one_way", runtime="scipy"),
    Method("reliability.icc.one_way.point", 14, "Single-measure one-way random ICC", "same", "Balanced interchangeable occasions", "reliability.repeatability", "one_way"),
    Method("reliability.icc.consistency", 14, "Single-measure two-way mixed consistency ICC", "same", "Complete crossed people by fixed occasion", "reliability.repeatability", "consistency", runtime="scipy"),
    Method("reliability.icc.consistency.point", 14, "Single-measure two-way mixed consistency ICC", "same", "Complete crossed people by fixed occasion", "reliability.repeatability", "consistency"),
    Method("reliability.icc.agreement", 14, "Single-measure two-way random absolute agreement ICC", "same", "Complete crossed people by random occasion", "reliability.repeatability", "agreement", runtime="scipy"),
    Method("reliability.icc.agreement.point", 14, "Single-measure two-way random absolute agreement ICC", "same", "Complete crossed people by random occasion", "reliability.repeatability", "agreement"),
    Method("reliability.rater", 15, "Balanced single-measure rater reliability", "same", "Explicit crossed inter-rater or repeated intra-rater design", "reliability.rater_reliability", runtime="scipy"),
    Method("reliability.rater.point", 15, "Balanced single-measure rater reliability", "same", "Explicit crossed inter-rater or repeated intra-rater design", "reliability.rater_reliability"),
    Method("reliability.log_error", 16, "Multiplicative error of positive paired outcomes", "same", "Strictly positive comparable pairs", "reliability.log_error"),
    Method("reliability.error_cv", 6, "SEM as a percentage of the grand mean", "same", "Ratio-scale outcome and positive denominator", "reliability.error_cv"),
    Method("change.detectable", 17, "Detectable change for independent measurement errors", "same", "Comparable measurement errors with known SEM", "reliability.detectable_change"),
    Method("change.meaningful", 17, "Declared SESOI or descriptive cohort SWC", "same", "Declared reference population or threshold", "reliability.meaningful_change"),
    Method("change.scoped", 17, "Observed change versus measurement error and practical threshold", "same", "The same reference and comparison scope", "reliability.scoped_change"),
    Method("agreement.prescription", 8, "Performed minus prescribed error in the declared window", "same", "At least five uniquely linked eligible sessions", "agreement.prescription_errors"),
    Method("agreement.limits.single", 19, "Normal limits of agreement with separately named SE variants", "same", "One stable pair per independent unit", "agreement.limits_of_agreement"),
    Method("agreement.limits.repeated", 20, "Limits for repeated paired measurements", "same", "At least three clusters with within-cluster repetition", "agreement.repeated_limits"),
    Method("agreement.deming", 21, "Candidate-on-reference errors-in-variables slope", "paired", "Aligned pairs and declared candidate/reference error variance ratio", "agreement.deming"),
    Method("agreement.passing_bablok", 21, "Shifted median slope on aligned method pairs", "paired", "Positive association and identifiable slope", "agreement.passing_bablok"),
    Method("agreement.errors", 22, "Candidate minus reference errors, bias, MAE and RMSE", "same", "Uniquely paired and aligned measurements", "agreement.ordered_errors"),
    Method("contrast.paired", 23, "After minus before with separately named standardized effects", "same", "Independent complete person pairs", "contrasts.paired_change", runtime="scipy"),
    Method("contrast.independent", 24, "Welch and rank comparisons of distinct groups", "same", "Declared independent people and nonconstant group spread", "contrasts.compare_groups", runtime="scipy"),
    Method("contrast.repeated", 25, "Complete-case within-person condition comparisons", "same", "Complete independent people by crossed conditions", "contrasts.repeated_measures", runtime="scipy"),
    Method("multiplicity.holm", 36, "Holm step-down adjusted probabilities", "dimensionless", "Explicit complete family of test IDs", "contrasts.holm"),
    Method("simulation.precision", 34, "Replicates planned for a requested confidence interval half-width", "same", "Prespecified spread and upper bound for independent replicates", "ensemble.precision_replicates", runtime="scipy"),
    Method("simulation.additive_sobol", 40, "First and total Sobol fractions of a linear additive model", "declared", "Independent uniformly distributed inputs", "ensemble.additive_sobol"),
    Method("simulation.ensemble", 41, "Replicate mean, quantiles and independent-replicate MCSE", "same", "Fixed or declared IID replicates of the same model revision", "ensemble.summarize_ensemble"),
    Method("simulation.paired_designs", 41, "Right minus left on matched design replicates", "same", "Same model revision and aligned replicate IDs and seeds", "ensemble.compare_designs"),
    Method("simulation.refinement", 42, "Observed refinement order for one response", "declared", "Three equally refined levels with matched event and model revision", "ensemble.refinement_order"),
    Method("simulation.window", 43, "Separate sample summaries and time-weighted linear window statistics", "time-and-outcome", "Aligned finite window and explicit maximum gap", "agreement.window_statistics"),
    Method("uncertainty.linear", 44, "Linear propagation of covariance JΣJᵀ", "declared", "Finite local Jacobian and valid covariance", "ensemble.linear_covariance"),
    Method("uncertainty.normal_mc", 44, "Seeded propagation of joint normal inputs", "declared", "Trusted local deterministic mapping and valid covariance", "ensemble.propagate_normal"),
    Method("descriptive.mean_interval", 1, "Mean of independent observations with a Student t interval", "same", "Independent, approximately normal observations of one quantity", "descriptive.mean_interval", "student-t/v1", runtime="scipy"),
    Method("trend.ols", 11, "Least-squares slope per elapsed time unit with a Student t interval", "time-and-outcome", "Independent, equal-variance normal residuals around a straight line", "descriptive.linear_trend", "student-t/v1", runtime="scipy"),
    Method("change.personal_variation", 18, "Half the mean squared successive difference in one ordered series", "same", "One person under one declared scope; true change stays in the estimate", "reliability.personal_variation"),
    Method("change.shrink", 18, "Normal posterior mean of a change under a supplied prior", "declared", "Independent normal error with supplied measurement and prior variances", "reliability.shrink_change", "supplied-prior/v1"),
    Method("change.shrink_empirical", 18, "Changes shrunk toward their mean with a moment-estimated prior", "declared", "Independent comparable people with known measurement variances", "reliability.empirical_shrink_changes", "moment-prior/v1"),
    Method("agreement.heteroscedasticity", 16, "Dependence of difference and residual size on the pair mean", "same", "One stable pair per independent unit", "agreement.heteroscedasticity"),
))


def historical(revision: str) -> dict:
    """Rebuild the published catalogue of an earlier revision, for consumers pinned to its digest."""
    if revision in ("0.2.0", "0.3.0"):
        return _signed([asdict(REGISTRY.methods[key]) | {"implementation_version": revision}
                        for key in sorted(REGISTRY.methods)])
    if revision != "0.1.0":
        raise Refusal("INCOMPATIBLE_VERSION", "No historical catalogue is recorded for this revision.")
    added = {"descriptive.mean_interval", "trend.ols", "change.personal_variation", "change.shrink",
             "change.shrink_empirical", "agreement.heteroscedasticity"}
    entries = []
    for identity in sorted(REGISTRY.methods):
        if identity in added or identity.endswith(".point"):
            continue
        method = asdict(REGISTRY.methods[identity]) | {"implementation_version": revision}
        if method["kernel"] in CORE_POINT:
            method["runtime"] = None
        entries.append(method)
    return _signed(entries)
