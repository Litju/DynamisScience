"""Versioned local method metadata. Product adapters establish data eligibility and rights."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from importlib.util import find_spec
import json
from types import MappingProxyType

SCHEMA_VERSION = "dynamis-stats/local-1"
REVISION = "0.1.0"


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
            raise ValueError("A method reference must contain exactly the registered reference fields.")
        if request["schema_version"] != SCHEMA_VERSION:
            raise ValueError("Unsupported statistical reference schema version.")
        identity = request["method"]
        if not isinstance(identity, str) or identity not in self.methods:
            raise ValueError("Unknown statistical method.")
        method = self.methods[identity]
        if (request["method_version"], request["policy"]) != (method.method_version, method.policy):
            raise ValueError("Incompatible method version or statistical policy.")
        units = request["units"]
        if not isinstance(units, list) or not units or len(units) > 32 or any(
            not isinstance(unit, str) or not unit.strip() or len(unit) > 48 for unit in units
        ):
            raise ValueError("Declare the units of the aligned inputs.")
        if method.unit_policy == "same" and len(set(units)) != 1:
            raise ValueError("Convert compatible inputs to the same unit before comparison.")
        if method.unit_policy == "dimensionless" and any(unit != "1" for unit in units):
            raise ValueError("This method requires dimensionless inputs (unit 1).")
        return method

    def capability(self, request: dict) -> dict:
        method = self.resolve(request)
        available = method.runtime is None or find_spec(method.runtime) is not None
        return {"method": asdict(method), "status": "available" if available else "unavailable",
                "reason": None if available else f"The pinned {method.runtime} runtime is not installed."}

    def catalogue(self) -> dict:
        entries = [asdict(self.methods[identity]) for identity in sorted(self.methods)]
        body = {"schema_version": SCHEMA_VERSION, "methods": entries}
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        return body | {"catalogue_sha256": sha256(canonical).hexdigest()}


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
))
