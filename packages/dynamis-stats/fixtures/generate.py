"""Write the consumer fixtures from the installed contract. Run: python generate.py (then review the diff)."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "src"))
from dynamis_stats import contracts, registry  # noqa: E402

# Platform and runtime details that legitimately differ between hosts.
VOLATILE = ("python", "inference")


def reference(method, units=("kg",), **overrides):
    policy = registry.REGISTRY.methods[method].policy if method in registry.REGISTRY.methods else "default/v1"
    return dict(schema_version=registry.SCHEMA_VERSION, method=method, method_version="1.0.0", policy=policy, units=list(units)) | overrides


def request(method, inputs, units=("kg",), **overrides):
    return dict(schema_version=contracts.REQUEST_SCHEMA, reference=reference(method, units, **overrides), inputs=inputs)


PAIRS = dict(reference=[50, 60, 70, 80], candidate=[51, 60, 72, 79], pair_ids=["a", "b", "c", "d"], candidate_ids=["a", "b", "c", "d"],
             reference_unit="kg", candidate_unit="kg")
ICC = dict(values=[[50, 52], [60, 59], [71, 73], [80, 82]])
SAMPLE = dict(values=[1, 2, 2, 5])
VECTORS = {
    "positive": {
        "describe": request("descriptive.sample", SAMPLE),
        "ordered errors": request("agreement.errors", PAIRS),
        "WorkoutPal standing": request("standing.workoutpal", dict(value=3, reference=[1, 2, 2, 5])),
        "SportsAgentsLab standing": request("standing.sportsagentslab", dict(value=3, reference=[1, 2, 2, 5])),
        "SimBench fixed": request("simulation.ensemble", dict(runs=[
            dict(design_id="a", model_revision="v1", replicate_id=str(i), seed=i, value=i) for i in range(3)])),
        "core-only ICC": request("reliability.icc.agreement.point", ICC),
        "Holm family": request("multiplicity.holm", dict(p_values=[.01, .04, .03], family=["a", "b", "c"]), ("1",)),
    },
    "refusal": {
        "text is not a number": request("descriptive.sample", dict(values=["5"])),
        "missing cell": request("descriptive.sample", dict(values=[1, None])),
        "too few people": request("reliability.icc.agreement.point", dict(values=[[1, 2], [2, 3]])),
        "no spread": request("association.pearson_spearman", dict(first=[1, 1, 1], second=[1, 2, 3]), ("kg", "kg")),
        "unpaired identities": request("agreement.errors", PAIRS | dict(candidate_ids=["b", "a", "c", "d"])),
        "overflow": request("descriptive.sample", dict(values=[1e200, -1e200])),
        "mixed units": request("agreement.errors", PAIRS, ("kg", "lb")),
        "units contradict the reference": request("agreement.errors", PAIRS | dict(reference_unit="lb", candidate_unit="lb")),
        "trusted callable": request("uncertainty.normal_mc", dict(means=[0], covariance=[[1]], seed=1)),
        "unknown input": request("descriptive.sample", SAMPLE | dict(trim=.1)),
        "too many values": request("trend.sen_kendall", dict(times=list(range(1001)), values=list(range(1001))), ("d", "kg")),
    },
    "incompatible": {
        "unknown method": request("descriptive.mode", SAMPLE),
        "experimental method is not in the stable catalogue": request("research.synthesis", {}),
        "newer method version": request("descriptive.sample", SAMPLE, method_version="2.0.0"),
        "other policy": request("descriptive.sample", SAMPLE, policy="trimmed/v1"),
        "other reference schema": request("descriptive.sample", SAMPLE, schema_version="dynamis-stats/local-2"),
        "other request schema": request("descriptive.sample", SAMPLE) | dict(schema_version="dynamis-stats/request-2"),
        "extra envelope field": request("descriptive.sample", SAMPLE) | dict(trusted=True),
    },
    "runtime_unavailable": {
        "ICC interval": request("reliability.icc.agreement", ICC),
        "paired contrast": request("contrast.paired", dict(before=[1, 2, 3], after=[2, 4, 3], subjects=["a", "b", "c"])),
    },
}


def stable(envelope):
    """Drop host details so that one fixture serves every platform and both runtimes."""
    envelope = json.loads(json.dumps(envelope))
    for name in VOLATILE if envelope["provenance"] else ():
        del envelope["provenance"][name]
    del envelope["result_sha256"]  # The digest covers exact floats, and libm may differ in the last bit.
    del envelope["evidence_sha256"]
    return envelope


def envelope_schema():
    from dynamis_stats.schema import obj, array, TEXT, nullable, NULL
    ref = lambda key: {"$ref": "#/$defs/" + key}
    hash_type = dict(type="string", minLength=64, maxLength=64, pattern="^[0-9a-f]{64}$")
    units = array(TEXT | {"maxLength": 48}, maxItems=32)
    methods = [m for m in contracts.contracts()["methods"] if m["serialized"]]

    def identity(m):
        return {k: {"const": m[src]} for k, src in (("method", "id"), ("policy", "policy"), ("method_version", "method_version"))}

    def condition(field, m, payload):
        return {"if": {"properties": {field: {"properties": {"method": {"const": m["id"]}}}}},
                "then": {"properties": {field: {"properties": identity(m)}, **payload}}}
    reference = obj(dict(schema_version={"const": registry.SCHEMA_VERSION}, method={"enum": [m["id"] for m in methods]},
                         method_version=TEXT, policy=TEXT, units=units))
    request_schema = obj(dict(schema_version={"const": contracts.REQUEST_SCHEMA}, reference=ref("reference"), inputs={"type": "object"}))
    request_schema["allOf"] = [condition("reference", m, {"inputs": m["input_schema"]}) for m in methods]
    refusal = obj(dict(code={"enum": sorted(contracts.CODES)}, message=TEXT))
    provenance = obj(dict(package={"const": "dynamis-stats"}, revision={"const": registry.REVISION},
                          catalogue_sha256={"const": registry.REGISTRY.catalogue()["catalogue_sha256"]},
                          method={"enum": list(registry.REGISTRY.methods)}, method_version=TEXT, policy=TEXT, units=units,
                          request_sha256=hash_type, python=TEXT, inference=nullable({"const": dict(registry.INFERENCE)}),
                          canonicalization={"const": contracts.PROFILE}))

    def state(ok):
        return obj(dict(execution={"const": "succeeded" if ok else "refused"},
                        scientific={"enum": ["candidate", "restricted"] if ok else ["refused"]},
                        inference={"const": "not_validated"}, empirical={"const": "not_established"},
                        intervals=dict(type="object", additionalProperties={"enum": ["nominal", "withheld"]} if ok else False)))

    for m in methods:
        if m["unit_policy"] in ("time-and-outcome", "paired"):
            rules = {"minItems": 2, "maxItems": 2}
        elif m["unit_policy"] == "dimensionless":
            rules = {"items": {"const": "1"}}
        else:
            continue
        request_schema["allOf"].append(condition("reference", m, {"reference": {"properties": {"units": rules}}}))
    result = obj(dict(schema_version={"const": contracts.RESULT_SCHEMA}, status={"enum": ["ok", "refused"]},
                      value={}, refusal=nullable(ref("refusal")), provenance=nullable(ref("provenance")),
                      result_sha256=nullable(hash_type), qualification={}, evidence_sha256=hash_type))
    result["if"] = {"properties": {"status": {"const": "ok"}}}
    result["then"] = {"properties": dict(value={"not": NULL}, refusal=NULL, provenance=ref("provenance"),
                                        result_sha256=hash_type, qualification=state(True)),
                      "allOf": [condition("provenance", m, {"value": m["result_schema"]}) for m in methods]}
    result["then"]["properties"]["provenance"] = {"allOf": [ref("provenance"),
        {"properties": {"method": {"enum": [m["id"] for m in methods]}}}]}
    result["else"] = {"properties": dict(value=NULL, refusal=ref("refusal"), result_sha256=NULL, qualification=state(False))}
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "dynamis-stats/envelope-2",
            "$defs": dict(reference=reference, request=request_schema, refusal=refusal, provenance=provenance, result=result),
            "oneOf": [ref("request"), ref("result")]}



def documents():
    vectors = {}
    for group, cases in VECTORS.items():
        vectors[group] = [dict(name=name, request=r, **({} if group == "runtime_unavailable" else {"expected": stable(contracts.evaluate(r))}))
                          for name, r in cases.items()]
    for case in vectors["runtime_unavailable"]:
        case["expected_code_without_inference"] = "RUNTIME_UNAVAILABLE"
    return {"envelope.schema.json": envelope_schema(), "catalogue-0.1.0.json": registry.historical("0.1.0"), f"catalogue-{registry.REVISION}.json": registry.REGISTRY.catalogue(),
            f"contracts-{registry.REVISION}.json": contracts.contracts(), "vectors.json": vectors}


if __name__ == "__main__":
    for name, body in documents().items():
        (ROOT / name).write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
