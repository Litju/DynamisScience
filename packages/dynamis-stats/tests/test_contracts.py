"""Consumer fixtures, compatibility with 0.1.0 pins, refusals and numeric boundaries."""
import importlib.util
from fractions import Fraction
from functools import partial
from itertools import product
import json
from math import isfinite
from pathlib import Path
import random
import subprocess
import sys

import pytest

from dynamis_stats import _checks, agreement, contracts, descriptive, ensemble, registry, reliability
from test_references import HAS_SCIPY, INPUTS, run

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("generate", ROOT / "fixtures" / "generate.py")
generate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generate)


def read(name):
    return json.loads((ROOT / "fixtures" / name).read_text(encoding="utf-8"))


def close(a, b):
    if isinstance(a, float) or isinstance(b, float):
        return a == pytest.approx(b, rel=1e-12, abs=1e-12)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(close, a, b))
    return a == b


def test_published_fixtures_match_this_revision():
    for name, body in generate.documents().items():
        assert close(json.loads(json.dumps(body)), read(name)), f"Regenerate {name} and record the change."


def test_consumers_pinned_to_0_1_0_can_still_verify_their_catalogue():
    old, new = registry.historical("0.1.0"), registry.REGISTRY.catalogue()
    assert old["catalogue_sha256"] == "b3408643d4effb66ea4dfe04a4315ffdf616a1e350c95f72451ecea4ae8495af"
    assert new["schema_version"] == old["schema_version"] and new["catalogue_sha256"] != old["catalogue_sha256"]
    current = {m["id"]: m for m in new["methods"]}
    for method in old["methods"]:  # Every old reference still resolves with the same meaning.
        changed = {k for k in method if method[k] != current[method["id"]][k]}
        assert changed <= {"implementation_version", "runtime"}
    with pytest.raises(_checks.Refusal):
        registry.historical("0.0.9")


def test_schema_file_matches_the_envelopes():
    definitions = read("envelope.schema.json")["$defs"]
    ok = contracts.evaluate(generate.VECTORS["positive"]["describe"])
    assert definitions["result"]["required"] == list(ok)
    assert definitions["provenance"]["required"] == list(ok["provenance"])
    assert set(definitions["refusal"]["properties"]["code"]["enum"]) == set(_checks.CODES)


def test_contracts_are_complete_and_keep_the_four_states_apart():
    for method in contracts.contracts()["methods"]:
        assert all(method[k] for k in ("independent_unit", "minimum", "assumptions", "uncertainty", "missing", "reference", "arguments", "outputs"))
        assert method["states"].keys() == {"runtime", "numerical", "scientific", "empirical"}
        assert method["states"]["empirical"] == "not established" and "pending" in method["states"]["scientific"]
    assert {m["category"] for m in contracts.contracts()["methods"]} == {
        "description", "measurement_error", "training_variability", "simulation_uncertainty", "experimental_inference"}


def test_experimental_methods_stay_outside_the_stable_catalogue():
    from dynamis_stats.research import RESEARCH
    experimental = {k: m for k, m in RESEARCH.methods.items() if m.evidence == "experimental"}
    assert len(experimental) == 8 and not experimental.keys() & registry.REGISTRY.methods.keys()
    assert all(k.startswith("research.") for k in experimental)
    probe = "import sys; import dynamis_stats.contracts; assert 'dynamis_stats.research' not in sys.modules and 'numpy' not in sys.modules"
    subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT / 'src')!r}); {probe}"], check=True)


@pytest.mark.parametrize("identity", sorted(m for m in INPUTS if registry.REGISTRY.methods[m].runtime))
def test_absent_runtime_refuses_instead_of_failing_later(monkeypatch, identity):
    monkeypatch.setattr(registry, "find_spec", lambda _: None)
    assert run(identity, INPUTS[identity])["refusal"]["code"] == "RUNTIME_UNAVAILABLE"
    method = registry.REGISTRY.methods[identity]
    capability = registry.REGISTRY.capability(generate.reference(identity, ["d", "u"] if method.unit_policy == "time-and-outcome" else ["u"]))
    assert capability["status"] == "unavailable" and "unavailable" in capability["reason"]


@pytest.mark.parametrize("identity", sorted(m for m in INPUTS if not registry.REGISTRY.methods[m].runtime))
def test_core_methods_really_run_without_the_runtime(monkeypatch, identity):
    monkeypatch.setattr(registry, "find_spec", lambda _: None)
    result = run(identity, INPUTS[identity])
    assert result["status"] == "ok" and result["provenance"]["inference"] is None


def test_ensemble_interval_is_reported_as_withheld(monkeypatch):
    reference = generate.reference("simulation.ensemble")
    monkeypatch.setattr(registry, "find_spec", lambda _: None)
    capability = registry.REGISTRY.capability(reference)
    assert capability["status"] == "available" and capability["withheld"] == ["mean_interval"]


def test_core_only_consumers_can_still_bind_a_0_1_0_icc_reference(monkeypatch):
    monkeypatch.setattr(registry, "find_spec", lambda _: None)
    kernel = registry.REGISTRY.bind(generate.reference("reliability.icc.agreement"))
    assert kernel(generate.ICC["values"], interval=False)["interval"] is None
    with pytest.raises(ImportError):
        kernel(generate.ICC["values"])


EXTREMES = [0.0, 5e-324, 1e-200, 1e-160, 1e160, 1e200, 1.7e308, -1e200, float("inf"), float("nan"), True, None, "3", 10**400, 1j, []]


def _replace(value, rng, extreme):
    """Replace one number somewhere in a nested input."""
    if isinstance(value, dict):
        keys = [k for k in value if k not in ("reference_unit", "candidate_unit")]
        key = rng.choice(keys)
        return value | {key: _replace(value[key], rng, extreme)}
    if isinstance(value, list) and value:
        i = rng.randrange(len(value))
        return [*value[:i], _replace(value[i], rng, extreme), *value[i + 1:]]
    return extreme


def _finite(value):
    if isinstance(value, dict):
        return all(map(_finite, value.values()))
    if isinstance(value, list):
        return all(map(_finite, value))
    return not isinstance(value, float) or isfinite(value)


@pytest.mark.parametrize("identity", sorted(INPUTS))
def test_extreme_and_malformed_inputs_give_finite_json_or_a_typed_refusal(identity):
    if registry.REGISTRY.methods[identity].runtime and not HAS_SCIPY:
        pytest.skip("needs the inference runtime")
    rng = random.Random(identity)
    for extreme, _ in product(EXTREMES, range(3 if identity == "contrast.independent" else 12)):
        result = run(identity, _replace(INPUTS[identity], rng, extreme))
        json.dumps(result, allow_nan=False)
        assert _finite(result["value"]) and (result["refusal"] is None) == (result["status"] == "ok")


def code(call, *args, **kwargs):
    with pytest.raises(_checks.Refusal) as caught:
        call(*args, **kwargs)
    return caught.value.code


def pairs(a, b):
    return dict(reference=a, candidate=b, pair_ids=list(range(len(a))), candidate_ids=list(range(len(a))), reference_unit="u", candidate_unit="u")


def test_errors_keep_their_scale_instead_of_overflowing_or_vanishing():
    for scale in (1e200, 1e-200, 1e307):
        assert agreement.ordered_errors(**pairs([0, 0, 0], [3 * scale, 4 * scale, 0]))["rmse"] == pytest.approx(5 * scale / 3 ** .5, rel=1e-12)
    assert code(agreement.ordered_errors, **pairs([-1.7e308] * 3, [1.7e308] * 3)) == "NUMERIC_RANGE"


def test_silent_zero_and_infinite_results_now_refuse():
    assert code(descriptive.describe, [1e-200, 2e-200]) == "NUMERIC_RANGE"
    assert code(descriptive.describe, [1.7e308] * 3, additive=True) == "NUMERIC_RANGE"
    assert code(descriptive.trend, [0, 1e-300], [0, 1e300]) == "NUMERIC_RANGE"
    assert code(reliability.error_cv, 1e300, 1e-300, ratio_scale=True) == "NUMERIC_RANGE"
    assert descriptive.paired_correlation([1e200, 2e200, 3e200], [1, 2, 3.5])["pearson"] == pytest.approx(0.9933992677987828)
    assert code(ensemble.linear_covariance, [[1e200]], [[1]]) == "NUMERIC_RANGE"
    assert code(ensemble.linear_covariance, [[1e-200]], [[1]]) == "NUMERIC_RANGE"


def test_covariance_validity_does_not_depend_on_the_units_of_other_inputs():
    invalid = [[1e6, 0, 0], [0, 1e-9, 2e-9], [0, 2e-9, 1e-9]]  # A correlation of 2 between two small inputs.
    assert code(ensemble.linear_covariance, [[1, 1, 1]], invalid) == "DEGENERATE_DATA"


def test_rounding_noise_is_not_treated_as_variation():
    base = [.1, .2, .7, 1.3]
    shifted = [v + .2 for v in base]
    assert code(reliability.repeatability, list(map(list, zip(base, shifted)))) == "INTERVAL_UNDEFINED"
    assert code(reliability.between_person_share, [[.1] * 3] * 4) == "DEGENERATE_DATA"
    assert code(descriptive.paired_correlation, [.3, .1 + .2, .3], [1, 2, 3]) == "DEGENERATE_DATA"
    assert descriptive.standing(1, [.3, .1 + .2, .3])["z"] is None
    assert reliability.log_error([[1, 1.1], [3, 3.3], [7, 7.7]])["magnitude_error_correlation"] is None
    if HAS_SCIPY:
        from dynamis_stats import contrasts
        assert code(contrasts.paired_change, base, shifted, subjects=list("abcd")) == "DEGENERATE_DATA"


def test_agreement_interval_never_excludes_its_own_estimate():
    pytest.importorskip("scipy")
    rng = random.Random(4)
    for _ in range(1500):
        k = rng.randint(2, 4)
        shift = [rng.gauss(0, 3) for _ in range(k)]
        rows = [[rng.gauss(0, 1) + s for s in shift] for _ in range(rng.randint(3, 8))]
        try:
            result = reliability.repeatability(rows, model="agreement")
        except _checks.Refusal as refusal:
            assert refusal.code == "INTERVAL_UNDEFINED"
        else:
            if k == 2:
                assert result["interval"] is None
                continue
            assert result["interval"][0] <= result["icc"] <= result["interval"][1]


def test_wrong_scalars_are_refusals_but_wrong_signatures_stay_programming_errors():
    for bad in (True, "2", None, float("nan")):
        assert code(reliability.detectable_change, bad) == "INVALID_INPUT"
    assert code(descriptive.describe, 5) == "INVALID_INPUT"
    with pytest.raises(TypeError):
        descriptive.describe([1], unknown=True)


def test_flags_must_be_real_booleans():
    for bad in ("false", "no", 0, 1, None):
        assert code(descriptive.describe, [1, 2], additive=bad) == "INVALID_INPUT"
        assert code(descriptive.describe, [1, 2], omit_missing=bad) == "INVALID_INPUT"
        assert code(descriptive.standing, 5, [1, 2, 3], higher_is_better=bad) == "INVALID_INPUT"
        assert code(descriptive.coefficient_of_variation, [1, 2, 3], ratio_scale=bad) == "INVALID_INPUT"
        assert code(reliability.repeatability, generate.ICC["values"], interval=bad) == "INVALID_INPUT"


def test_text_and_mappings_are_not_lists_of_identities_or_values():
    base = pairs([1, 2, 3], [1, 2, 4])
    assert code(agreement.ordered_errors, **base | dict(pair_ids=[1, 2, False], candidate_ids=[True, 2, 0])) == "INVALID_INPUT"
    assert code(agreement.repeated_limits, **base, subjects="abc") == "INVALID_INPUT"
    assert code(descriptive.describe, {1: 2, 3: 4}) == "INVALID_INPUT"
    if HAS_SCIPY:
        from dynamis_stats import contrasts
        assert code(contrasts.holm, {}, family={}) == "INVALID_INPUT"
        assert code(contrasts.paired_change, [1, 2, 4], [2, 4, 9], subjects="abc") == "INVALID_INPUT"
        assert code(contrasts.compare_groups, [1, 2, 4, 2, 4, 9], "aaabbb", subjects=list("uvwxyz")) == "INVALID_INPUT"
        with pytest.raises(TypeError):
            contrasts.paired_change([1, 2, 4], [2, 4, 9])


def test_shrinkage_survives_a_variance_sum_beyond_binary64():
    result = reliability.shrink_change(10, prior_mean=0, prior_variance=1.5e308, measurement_variance=1.5e308, scope="s")
    assert (result["weight"], result["shrunk"]) == (.5, 5)


def test_comparisons_judge_rounding_against_the_original_values():
    ids, noise = list(range(4)), [.3, .1 + .2, .3, .1 + .2]
    for method in (partial(agreement.deming, variance_ratio=1), agreement.passing_bablok):
        assert code(method, noise, [1, 2, 3, 4], pair_ids=ids, candidate_ids=ids, reference_unit="u", candidate_unit="u") == "DEGENERATE_DATA"
    def runs(name, values):
        return [ensemble.RunSummary(name, "m", str(i), i, v, "iid") for i, v in enumerate(values)]
    left = [100.1, 372.3, 644.7, 916.9, 1188.1, 1460.3, 1732.7, 1999.9]
    assert ensemble.compare_designs(runs("l", left), runs("r", [v + .2 for v in left])).summary.mean_interval is None
    if HAS_SCIPY:
        from dynamis_stats import contrasts
        def p(first):
            return contrasts.paired_change([.3, 1, 2, 3, 4], [first, 2, 4, 7, 9], subjects=list("abcde"))["signed_rank_p"]
        assert p(.1 + .2) == p(.3)


def test_exactly_singular_covariances_are_accepted_with_nonnegative_variance():
    rng = random.Random(8)
    for _ in range(3000):
        width = rng.randint(1, 3)
        root = [[rng.randint(-9, 9) for _ in range(width)] for _ in range(4)]
        gram = [[sum(a * b for a, b in zip(x, y)) for y in root] for x in root]
        result = ensemble.linear_covariance([[rng.uniform(-9, 9) for _ in root] for _ in range(2)], gram)
        assert all(result[i][i] >= 0 for i in range(2))
    assert ensemble.linear_covariance([[8.33, -5.37]], [[5.37 ** 2, 5.37 * 8.33], [5.37 * 8.33, 8.33 ** 2]])[0][0] >= 0


def test_provenance_names_the_runtime_only_when_it_was_used():
    point = run("reliability.icc.agreement", generate.ICC | {"interval": False})
    assert point["status"] == "ok" and point["provenance"]["inference"] is None
    assert run("reliability.icc.agreement", generate.ICC | {"interval": 0})["status"] == "refused"


RANK_FOUR = [[162, 44, 2, 39, -12, 78], [44, 45, 32, -31, 17, 34], [2, 32, 130, 15, 96, 58],
             [39, -31, 15, 91, 13, 27], [-12, 17, 96, 13, 97, 24], [78, 34, 58, 27, 24, 69]]


def test_every_covariance_factor_reproduces_its_matrix():
    rng, pivoted = random.Random(9), 0
    for turn in range(3000):
        width, scale = rng.randint(1, 4), [10.0 ** rng.randint(-5, 5) for _ in range(6)]
        root = [[rng.randint(-9, 9) for _ in range(width)] for _ in range(6)]
        a = [[sum(x * y for x, y in zip(p, q)) * s * t for q, t in zip(root, scale)] for p, s in zip(root, scale)] if turn else RANK_FOUR
        _, lower = ensemble._covariance(a)
        pivoted += any(lower[i][j] for i in range(6) for j in range(i + 1, 6))
        for i in range(6):
            for j in range(6):
                assert sum(x * y for x, y in zip(lower[i], lower[j])) == pytest.approx(a[i][j], abs=2e-11 * (a[i][i] * a[j][j]) ** .5)
    assert pivoted > 1


def test_simulation_from_a_singular_covariance_keeps_every_variance():
    draws = 20000
    result = ensemble.propagate_normal(lambda x: (*x, sum(x)), [0] * 6, RANK_FOUR, seed=1, draws=draws)["covariance"]
    truth = [*(RANK_FOUR[i][i] for i in range(6)), sum(map(sum, RANK_FOUR))]
    for i, variance in enumerate(truth):
        assert abs(result[i][i] - variance) < 5 * variance * (2 / (draws - 1)) ** .5


def test_an_input_without_variance_cannot_covary():
    for scale in (1, 1e10, 1e-10):
        assert code(ensemble.linear_covariance, [[1, 1]], [[0, 5e-12 * scale], [5e-12 * scale, scale ** 2]]) == "DEGENERATE_DATA"


def test_one_huge_value_does_not_erase_small_real_differences():
    ids = list(range(7))
    result = agreement.passing_bablok([.01, .02, .03, .04, .05, .06, 1e14], [.02, .03, .07, .08, .11, .12, 2e14], pair_ids=ids, candidate_ids=ids, reference_unit="u", candidate_unit="u")
    assert result["slope_count"] == 21 and not result["ties"]
    if HAS_SCIPY:
        from dynamis_stats import contrasts
        assert contrasts.paired_change([*range(1, 8), 1e16], [2, 4, 5, 9, 10, 12, 14, 2e16], subjects=list("abcdefgh"))["signed_rank_p"] < .02


def test_numpy_booleans_are_accepted_in_process():
    numpy = pytest.importorskip("numpy")
    assert descriptive.describe([1, 2], additive=numpy.True_)["total"] == 3


def test_singular_outputs_are_consistent_and_real_covariance_is_never_erased():
    nearly = [[61.930731599213104, 66.5952390702931, 0], [66.5952390702931, 71.61106856496177, 1.954691030153989e-07], [0, 1.954691030153989e-07, 1]]
    assert code(ensemble.linear_covariance, [[8.462332336002985, -7.869608096926625, 0], [0, 0, 1]], nearly) == "NUMERIC_RANGE"
    assert ensemble.linear_covariance([[1, -1], [1, 1]], [[1, 1], [1, 1]]) == ((0, 0), (0, 4))
    rng, reused = random.Random(11), 0
    for _ in range(1000):
        root = [[rng.uniform(-3, 3) for _ in range(2)] for _ in range(3)]
        first = [[sum(a * b for a, b in zip(p, q)) for q in root] for p in root]
        jacobian = [[rng.randint(-3, 3) for _ in range(3)] for _ in range(3)]
        output = ensemble.linear_covariance(jacobian, first)
        exact = [[sum(Fraction(a) * Fraction(first[k][m]) * b for k, a in enumerate(p) for m, b in enumerate(q)) for q in jacobian] for p in jacobian]
        size = max(abs(v) for row in exact for v in row) or 1
        assert all(abs(Fraction(v) - w) <= Fraction(1e-12) * size for r, s in zip(output, exact) for v, w in zip(r, s))
        try:
            ensemble.linear_covariance([[1, 0, 0], [0, 1, 0], [0, 0, 1]], output)
            reused += 1
        except _checks.Refusal:
            pass
    assert reused == 1000
