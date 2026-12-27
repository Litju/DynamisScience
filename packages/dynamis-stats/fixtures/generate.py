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
    return envelope


def documents():
    vectors = {}
    for group, cases in VECTORS.items():
        vectors[group] = [dict(name=name, request=r, **({} if group == "runtime_unavailable" else {"expected": stable(contracts.evaluate(r))}))
                          for name, r in cases.items()]
    for case in vectors["runtime_unavailable"]:
        case["expected_code_without_inference"] = "RUNTIME_UNAVAILABLE"
    return {"catalogue-0.1.0.json": registry.historical("0.1.0"), f"catalogue-{registry.REVISION}.json": registry.REGISTRY.catalogue(),
            f"contracts-{registry.REVISION}.json": contracts.contracts(), "vectors.json": vectors}


if __name__ == "__main__":
    for name, body in documents().items():
        (ROOT / name).write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
