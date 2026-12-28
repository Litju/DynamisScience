"""Boundary witnesses and independent mutation checks for result-3."""
from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from dynamis_stats import canonical, contracts, ensemble, registry
from test_acceptance import VALIDATOR
from test_contracts import read, generate
from test_references import HAS_SCIPY


CASES = {c["request"]["reference"]["method"]: c for c in read("eligibility-0.3.1.json")}


def test_inventory():
    assert set(CASES) | contracts.IN_PROCESS == set(registry.REGISTRY.methods)
    assert not set(CASES) & contracts.IN_PROCESS


@pytest.mark.parametrize("identity", CASES)
def test_eligibility(identity):
    case = CASES[identity]
    request = case["request"]
    assert canonical.digest(request) == case["sha256"]
    VALIDATOR.validate(request)
    out = contracts.evaluate(request)
    VALIDATOR.validate(out)
    if not HAS_SCIPY and registry.REGISTRY.methods[identity].runtime:
        assert out["refusal"]["code"] == "RUNTIME_UNAVAILABLE"
    else:
        assert out["status"] == "ok"
    assert contracts.verify_evidence(request, out)
    inputs = request["inputs"]
    schema = contracts.contract(registry.REGISTRY.methods[identity])["input_schema"]
    validator = Draft202012Validator(schema)
    for key, value in inputs.items():
        rule = schema["properties"][key]
        variants = [False] if type(value) is not bool else [1]
        if rule.get("type") == "array":
            if rule["minItems"]:
                assert len(value) == rule["minItems"]
                variants.append(value[:-1])
            if "maxItems" in rule:
                limit = rule["maxItems"]
                if limit <= 1000:
                    variants.append([value[0]] * (limit + 1))
                else:
                    assert limit in (10000, 100000, 200000)
        if rule.get("type") == "integer":
            variants.extend([value - 1, value + .5, 2**53])
        for bad in variants:
            changed = inputs | {key: bad}
            assert not validator.is_valid(changed), key
            assert contracts.evaluate(request | {"inputs": changed})["status"] == "refused", key


@pytest.mark.parametrize("identity", CASES)
def test_numeric_representations(identity):
    request = deepcopy(CASES[identity]["request"])
    inputs = request["inputs"]
    for key in ("pair_ids", "candidate_ids", "subjects", "rater_ids", "occasion_ids"):
        if key in inputs:
            ids = list(dict.fromkeys(inputs[key]))
            inputs[key] = [ids.index(v) for v in inputs[key]]
    expected = contracts.evaluate(request)
    assert expected["status"] == "ok" or not HAS_SCIPY and expected["refusal"]["code"] == "RUNTIME_UNAVAILABLE"

    def decimal(v):
        if isinstance(v, dict):
            return {k: decimal(x) for k, x in v.items()}
        if isinstance(v, list):
            return list(map(decimal, v))
        return float(v) if type(v) is int else v

    other = decimal(request)
    assert canonical.digest(other) == canonical.digest(request)
    assert contracts.evaluate(other) == expected


def test_pearson_spellings():
    req = deepcopy(CASES["association.pearson_interval"]["request"])
    req["inputs"]["n"] = 10
    doc = canonical.canonical(req)
    results = [contracts.evaluate(canonical.parse(doc.replace('"n":10', '"n":' + x)))
               for x in ("10", "10.0", "1e1")]
    assert results[0]["status"] == "ok" and results[0] == results[1] == results[2]


def test_in_process_only():
    args = dict(function=lambda x: x, means=[0], covariance=[[1]])
    kernel = ensemble.propagate_normal
    assert kernel(**args, seed=1, draws=2) == kernel(**args, seed=1., draws=2.)
    for key in ("seed", "draws"):
        for value in (True, .5, 2**53):
            with pytest.raises(ValueError):
                kernel(**args, **(dict(seed=1, draws=2) | {key: value}))


def test_rehashed_forgery():
    request = generate.VECTORS["positive"]["describe"]
    out = contracts.evaluate(request)
    out["value"]["mean"] += 1
    out["result_sha256"] = canonical.digest(out["value"])
    del out["evidence_sha256"]
    out["evidence_sha256"] = canonical.digest(out)
    VALIDATOR.validate(out)
    with pytest.raises(ValueError):
        contracts.verify_evidence(request, out)


@pytest.mark.parametrize("identity", ["reliability.icc.agreement.point", "reliability.rater",
    "descriptive.mean_interval", "agreement.passing_bablok", "simulation.paired_designs",
    "contrast.paired", "contrast.repeated", "contrast.independent", "association.pearson_interval"])
def test_qualification_mutations(identity):
    req = CASES[identity]["request"]
    out = contracts.evaluate(req)
    if out["status"] != "ok":
        assert not HAS_SCIPY and out["refusal"]["code"] == "RUNTIME_UNAVAILABLE"
        return
    q = out["qualification"]
    labels = q["intervals"]
    assert labels
    for replacement in [dict(scientific="candidate" if q["scientific"] == "restricted" else "restricted"),
                        dict(intervals={}), dict(intervals=labels | {"extra": "nominal"})]:
        assert not VALIDATOR.is_valid(out | dict(qualification=q | replacement))
    for key, state in labels.items():
        for other in ("nominal", "withheld", "not_requested", "undefined"):
            if state != other:
                bad = out | dict(qualification=q | dict(intervals=labels | {key: other}))
                assert not VALIDATOR.is_valid(bad)
                with pytest.raises(ValueError):
                    contracts.verify_evidence(req, bad)


def test_coverage_receipts():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "references"
    old, current = [json.loads((root / name).read_text()) for name in ("coverage-0.2.0.json", "coverage.json")]
    assert old["target"] == current["target"] == [.93, .97]
    assert sum(c["within_target"] is False for c in old["cases"].values()) == 5
    assert len(current["cases"]) == 24
    assert sum(c["within_target"] is True for c in current["cases"].values()) == 20
    assert sum(c["withheld"] == c["replicates"] for c in current["cases"].values()) == 4
