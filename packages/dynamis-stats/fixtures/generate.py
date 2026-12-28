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


def qualification_rules(method):
    """Bind the exact interval map to the value, including up to C(12,2) contrasts."""
    from dynamis_stats.schema import obj, PAIR, NULL, NUM

    def props(**fields):
        return {"properties": fields}

    def label(key, state):
        return props(qualification=props(intervals=props(**{key: {"const": state}})))

    def branch(test, yes, no):
        return {"if": test, "then": yes, "else": no}

    identity = method["id"]
    outputs = method["result_schema"].get("properties", {})
    fields, rules = {}, []

    def interval(key, test=None, absent=None):
        fields[key] = {"const": "nominal"} if not absent else {"enum": ["nominal", absent]}
        if absent:
            rules.append(branch(test, label(key, absent), label(key, "nominal")))

    if identity.startswith("association.") and identity.endswith("_interval"):
        interval("value")
    if "icc" in outputs:
        point = props(value=props(confidence=NULL))
        restricted = props(value=props(model={"const": "agreement"}, k={"const": 2}))
        fields.update(interval={"enum": ["not_requested", "nominal", "withheld"]},
                      error_interval={"enum": ["not_requested", "nominal"]})
        rules.append(branch(point, {"allOf": [
            props(value=props(interval=NULL, df=NULL, error_interval=NULL)),
            label("interval", "not_requested"), label("error_interval", "not_requested")]},
            {"allOf": [props(value=props(error_interval=PAIR)), label("error_interval", "nominal"),
                       branch(restricted, label("interval", "withheld"),
                              {"allOf": [props(value=props(interval=PAIR, df=PAIR)), label("interval", "nominal")]})]}))
    elif "interval" in outputs:
        interval("interval")
    if "change_interval" in outputs:
        interval("change_interval")
    if "slope_interval" in outputs:
        interval("slope_interval", props(value=props(slope_interval=NULL)), "undefined")
    if "mean_interval" in outputs or "summary" in outputs:
        key = "summary.mean_interval" if "summary" in outputs else "mean_interval"

        def summary(**fields):
            row = props(**fields)
            return props(value=props(summary=row) if "summary" in outputs else row)

        fields[key] = {"enum": ["nominal", "undefined", "withheld"]}
        rules.append(branch(summary(mean_interval=NULL),
                            {"allOf": [summary(interval_reason={"type": "string"}),
                                       branch(summary(mcse={"const": 0}), label(key, "undefined"), label(key, "withheld"))]},
                            {"allOf": [summary(interval_reason=NULL, mcse=NUM), label(key, "nominal")]}))

    def effect(prefix, row):
        interval(prefix + "ci")
        interval(prefix + "g_difference_ci", row(g_difference_ci=NULL), "undefined")
        interval(prefix + "g_rms_ci", row(g_rms_ci=NULL), "withheld")

    dynamic = identity in ("contrast.repeated", "contrast.independent")
    if identity == "contrast.paired":
        effect("", lambda **kw: props(value=props(**kw)))
    if dynamic:
        rules.append(props(value=props(pairs={"maxItems": 66})))
        for i in range(66):
            prefix = f"pairs.{i}."

            def row(**kw):
                return props(value=props(pairs={"prefixItems": [True] * i + [props(**kw)]}))

            if identity == "contrast.repeated":
                effect(prefix, row)
            else:
                interval(prefix + "ci")
                interval(prefix + "g_pooled_ci")
                interval(prefix + "games_howell_ci", row(games_howell_ci=NULL), "not_requested")
            keys = [k for k in fields if k.startswith(prefix)]
            rules.append(branch(props(value=props(pairs={"minItems": i + 1})),
                                props(qualification=props(intervals={"required": keys})),
                                props(qualification=props(intervals={"maxProperties": 3 * i}))))
    mapping = obj(fields, fields if dynamic else ())
    rules.append(props(qualification=props(intervals=mapping)))
    unrestricted = props(qualification=props(intervals={
        "additionalProperties": {"enum": ["nominal", "not_requested"]}}))
    rules.append(branch(unrestricted, props(qualification=props(scientific={"const": "candidate"})),
                        props(qualification=props(scientific={"const": "restricted"}))))
    return {"allOf": rules}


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
                        intervals=dict(type="object", additionalProperties={"enum": ["nominal", "withheld", "not_requested", "undefined"]} if ok else False)))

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
    for rule, method in zip(result["then"]["allOf"], methods):
        rule["then"].update(qualification_rules(method))
    result["then"]["properties"]["provenance"] = {"allOf": [ref("provenance"),
        {"properties": {"method": {"enum": [m["id"] for m in methods]}}}]}
    result["else"] = {"properties": dict(value=NULL, refusal=ref("refusal"), result_sha256=NULL, qualification=state(False))}
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "dynamis-stats/envelope-3",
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
