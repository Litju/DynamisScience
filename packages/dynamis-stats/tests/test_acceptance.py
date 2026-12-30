"""Wire contracts for both runtime profiles and adversarial evidence."""

from jsonschema import Draft202012Validator
import pytest

from dynamis_stats import canonical, contracts, registry
from test_contracts import read, generate
from test_references import INPUTS, results, run

SCHEMA = read("envelope.schema.json")
VALIDATOR = Draft202012Validator(SCHEMA)


def test_status_invariants():
    Draft202012Validator.check_schema(SCHEMA)
    req = generate.VECTORS["positive"]["describe"]
    good = contracts.evaluate(req)
    bad = contracts.evaluate({})
    VALIDATOR.validate(req)
    VALIDATOR.validate(good)
    VALIDATOR.validate(bad)
    for obj in [good | dict(refusal=bad["refusal"]), good | dict(value=None), good | dict(value=bad["refusal"]),
                good | dict(provenance=None), bad | dict(value=3), bad | dict(refusal=None),
                bad | dict(result_sha256="1"*64), bad | dict(refusal=dict(code="INVALID_INPUT", message=" ")),
                good | dict(qualification=bad["qualification"]), req | dict(inputs={"values": ["3"]}),
                req | dict(inputs={"values": [True]}), req | dict(inputs={"values": [1], "extra": True})]:
        assert not VALIDATOR.is_valid(obj)
    for key in ("result_sha256", "evidence_sha256"):
        for invalid in ("f"*63, "F"*64, "a"*64+"\n", None, 5):
            assert not VALIDATOR.is_valid(good | {key: invalid})
    for key in good["provenance"]:
        assert not VALIDATOR.is_valid(good | dict(provenance={k: v for k, v in good["provenance"].items() if k != key}))


def test_all_shapes(results):
    for identity, envelope in results.items():
        method = contracts.contract(registry.REGISTRY.methods[identity])
        if identity in INPUTS:
            Draft202012Validator(method["input_schema"]).validate(INPUTS[identity])
        if envelope["status"] == "ok":
            Draft202012Validator(method["result_schema"]).validate(envelope["value"])
        VALIDATOR.validate(envelope)
        assert envelope["qualification"]["empirical"] == "not_established"
        assert envelope["qualification"]["inference"] == "not_validated"
        assert canonical.digest({k: v for k, v in envelope.items() if k != "evidence_sha256"}) == envelope["evidence_sha256"]


def test_boundaries():
    assert run("association.pearson_interval", dict(coefficient=1, n=10))["refusal"]["code"] == "INTERVAL_UNDEFINED"
    for revision in ("0.1.0", "0.2.0", "0.3.0"):
        assert registry.historical(revision) == read(f"catalogue-{revision}.json")
    for group in generate.VECTORS.values():
        for request in group.values():
            VALIDATOR.validate(contracts.evaluate(request))


def test_restrictions():
    pytest.importorskip("scipy")
    assert run("reliability.rater", INPUTS["reliability.rater"] | dict(rater_ids=[True, 2, 3]))["status"] == "refused"
    for key in ("reliability.icc.agreement", "reliability.repeatability", "reliability.rater"):
        data = dict(generate.ICC)
        if key.endswith("rater"):
            data.update(rater_ids=["x","y"], occasion_ids=[1,1], design="inter")
        elif key.endswith("repeatability"):
            data["model"] = "agreement"
        out = run(key, data)
        VALIDATOR.validate(out)
        assert out["qualification"]["intervals"] == dict(interval="withheld", error_interval="nominal")
        assert out["value"]["icc"] and out["value"]["interval"] is None and out["provenance"]["inference"]
    paired = run("contrast.paired", dict(before=[1,2,3,4,5], after=[2,4,6,8,10], subjects=list("abcde")))
    assert paired["value"]["g_rms"] and paired["value"]["g_rms_ci"] is None
    # The old symmetric bracket evaluated the CDF in an unstable tail at t=6.52867.
    from math import sqrt
    t = 6.528670591882208
    for sign in (-1, 1):
        delta = [sign * (t / sqrt(5) + x) for x in [-1, -1, 0, 1, 1]]
        check = run("contrast.paired", dict(before=[0]*5, after=delta, subjects=list("abcde")))
        assert check["value"]["g_difference_ci"] is not None
    assert paired["qualification"]["intervals"]["g_difference_ci"] == "nominal"
    from scipy.stats import nct
    for x, q in zip(paired["value"]["g_difference_ci"], (.975, .025)):
        assert nct.cdf(3 * 2**.5, 4, x * 5**.5) == pytest.approx(q, abs=1e-10)



def test_identity_vectors():
    vectors = read("identity-3.json")
    assert registry.historical("0.1.0")["catalogue_sha256"] == vectors["peer"]["catalogue_sha256"]
    for item in vectors["accepted"]:
        assert canonical.canonical(item["value"]) == item["canonical"]
        assert canonical.digest(item["value"]) == item["sha256"]
    for item in vectors["refusedDocuments"]:
        with pytest.raises(ValueError):
            canonical.parse(item["document"])
    for item in vectors["evidence"]:
        out = item["result"]
        VALIDATOR.validate(out)
        assert canonical.digest({k: v for k, v in out.items() if k != "evidence_sha256"}) == out["evidence_sha256"]
        assert generate.stable(out) == generate.stable(contracts.evaluate(item["request"]))


def test_bad_inputs_never_escape():
    for identity, inputs in INPUTS.items():
        for key in inputs:
            for arg in (None, True, [], {}, " ", [None], [False], [1, {}]):
                out = run(identity, inputs | {key: arg})
                if out["status"] == "ok":
                    method = contracts.contract(registry.REGISTRY.methods[identity])
                    Draft202012Validator(method["result_schema"]).validate(out["value"])
                else:
                    assert out["value"] is None and out["refusal"]["code"] in contracts.CODES
