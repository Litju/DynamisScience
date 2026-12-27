"""Every stable method against values computed independently in R, plus 256-bit Julia extremes."""
from importlib.util import find_spec
import json
from math import isclose, ldexp
from pathlib import Path

import pytest

from dynamis_stats import contracts, ensemble, registry

HAS_SCIPY = find_spec("scipy") is not None
ROOT = Path(__file__).resolve().parents[1] / "references"
TOLERANCE = json.loads((ROOT / "tolerances.json").read_text(encoding="utf-8"))
DATA = {name: [float(v) for v in rest] for name, *rest in
        (line.split() for line in (ROOT / "data.txt").read_text(encoding="utf-8").splitlines() if not line.startswith("#"))}
X, Y, T, A, B = (DATA[k] for k in "x y t a b".split())
M = [DATA["m"][i:i + 3] for i in range(0, 24, 3)]
IDS = [f"p{i}" for i in range(12)]
PAIRED = dict(reference=A, candidate=B, pair_ids=IDS, candidate_ids=IDS, reference_unit="cm", candidate_unit="cm")
RATERS = dict(values=M, rater_ids=["r1", "r2", "r3"], occasion_ids=["o", "o", "o"], design="inter")


def runs(design, values):
    return [dict(design_id=design, model_revision="r1", replicate_id=str(i), seed=i, value=v, sampling="iid") for i, v in enumerate(values)]


GROUPS = [(v, g, f"{g}{i}") for g in ("g1", "g2", "g3") for i, v in enumerate(DATA[g])]
INPUTS = {
    "descriptive.sample": dict(values=X, additive=True), "descriptive.quantile.type7": dict(values=X, probability=.9),
    "descriptive.mean_interval": dict(values=X),
    "standing.workoutpal": dict(value=15, reference=X), "standing.sportsagentslab": dict(value=15, reference=X),
    "descriptive.cv.positive_mean": dict(values=X, ratio_scale=True), "descriptive.cv.positive_values": dict(values=X, ratio_scale=True),
    "descriptive.cv.absolute_mean": dict(values=[-v for v in X], ratio_scale=True),
    "trend.sen_kendall": dict(times=T, values=Y), "trend.ols": dict(times=T, values=Y),
    "association.pearson_spearman": dict(first=X, second=Y),
    "reliability.training_share": dict(values=[DATA[f"u{i}"] for i in range(1, 5)]),
    "reliability.repeatability": dict(values=[r[:2] for r in M]), "reliability.repeatability.point": dict(values=[r[:2] for r in M]),
    **{f"reliability.icc.{m}{p}": dict(values=M) for m in ("one_way", "consistency", "agreement") for p in ("", ".point")},
    "reliability.rater": RATERS, "reliability.rater.point": RATERS,
    "reliability.log_error": dict(values=[r[:2] for r in M]),
    "reliability.error_cv": dict(sem=1.7, grand_mean=52.3, ratio_scale=True),
    "change.detectable": dict(sem=1.7, second_sem=2.1), "change.meaningful": dict(between_sd=7.5),
    "change.scoped": dict(change=5, sem=1.7, reference_scope="s", comparison_scope="s", confidence=.9),
    "change.personal_variation": dict(values=X, scope="s"),
    "change.shrink": dict(change=2.1, measurement_variance=.8, prior_mean=1, prior_variance=2.5, scope="s"),
    "change.shrink_empirical": dict(changes=DATA["change"], measurement_variances=DATA["change_var"], scope="s"),
    "agreement.errors": PAIRED, "agreement.limits.single": PAIRED, "agreement.heteroscedasticity": PAIRED, "agreement.passing_bablok": PAIRED,
    "agreement.prescription": {"target" if k == "reference" else "performed" if k == "candidate" else k: v for k, v in PAIRED.items()},
    "agreement.limits.repeated": PAIRED | dict(subjects=DATA["subject"]), "agreement.deming": PAIRED | dict(variance_ratio=1.5),
    "contrast.paired": dict(before=A, after=B, subjects=IDS),
    "contrast.independent": dict(zip(("values", "groups", "subjects"), map(list, zip(*GROUPS)))),
    "contrast.repeated": dict(values=M, subjects=IDS[:8], conditions=["c1", "c2", "c3"]),
    "multiplicity.holm": dict(p_values=DATA["p"], family=list("abcdef")),
    "simulation.precision": dict(expected_sd=3, half_width=.5, maximum=1000),
    "simulation.additive_sobol": dict(coefficients=[2, -1, .5], bounds=[[0, 1], [0, 3], [0, 4]]),
    "simulation.ensemble": dict(runs=runs("d", X)), "simulation.paired_designs": dict(left=runs("l", X), right=runs("r", Y)),
    "simulation.refinement": dict(levels=[dict(step=h, value=v, event="e", model_revision="r") for h, v in ((.4, 1.3), (.2, 1.08), (.1, 1.02))]),
    "simulation.window": dict(times=T, values=Y, maximum_gap=5),
    "uncertainty.linear": dict(jacobian=[DATA["jacobian"][:3], DATA["jacobian"][3:]], covariance=[DATA["sigma"][i:i + 3] for i in (0, 3, 6)]),
}


def rows(name):
    return [line.split("\t") for line in (ROOT / name).read_text(encoding="utf-8").splitlines()]


def run(identity, inputs):
    method = registry.REGISTRY.methods[identity]
    units = {"dimensionless": ["1"], "time-and-outcome": ["d", "cm"], "paired": ["cm", "cm"]}.get(method.unit_policy, ["cm"])
    return contracts.evaluate(dict(schema_version=contracts.REQUEST_SCHEMA, inputs=inputs, reference=dict(
        schema_version=registry.SCHEMA_VERSION, method=identity, method_version="1.0.0", policy=method.policy, units=units)))


def required(envelope):
    """Only the documented runtime refusal, in a core-only environment, may skip a reference."""
    if not HAS_SCIPY and (envelope["refusal"] or {}).get("code") == "RUNTIME_UNAVAILABLE":
        pytest.skip("needs the inference runtime")
    assert envelope["status"] == "ok", envelope["refusal"]


def pick(value, path):
    for key in filter(None, path.split(".")):
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


@pytest.fixture(scope="module")
def results():
    inputs = dict(INPUTS)
    for policy, n in (("pearson", "pearson"), ("spearman", "spearman")):
        r = run("association.pearson_spearman", INPUTS["association.pearson_spearman"])["value"][n]
        inputs[f"association.{policy}_interval"] = dict(coefficient=r, n=12)
    return {identity: run(identity, i) for identity, i in inputs.items()}


def test_references_cover_every_stable_method():
    assert {row[0] for row in rows("r.tsv")} == set(registry.REGISTRY.methods)


@pytest.mark.parametrize("identity,path,kind,expected,_", rows("r.tsv"))
def test_r_reference(results, identity, path, kind, expected, _):
    if kind == "monte_carlo":
        return  # Compared with its Monte Carlo error below.
    required(results[identity])
    tolerance = TOLERANCE[kind]
    if not HAS_SCIPY and "mean_interval" in path:
        pytest.skip("needs the inference runtime")
    observed = pick(results[identity]["value"], path)
    assert isclose(observed, float(expected), rel_tol=tolerance, abs_tol=tolerance)


def test_contracts_name_exactly_the_reference_checked_outputs():
    found = {}
    for identity, path, _, _, how in rows("r.tsv"):
        keys = [k for k in path.split(".") if k and not k.isdigit()] or ["value"]
        found.setdefault(identity, {"separate": set(), "formula": set()})[how].add(".".join(keys))
    for identity, checked in found.items():
        stated = contracts.contract(registry.REGISTRY.methods[identity])["states"]["numerical"]
        assert stated == {how: sorted(paths) for how, paths in checked.items()}, (identity, checked)


def test_handwritten_formulas_are_not_called_separate_implementations():
    kinds = {(i, p.split(".")[-1] if not p.split(".")[-1].isdigit() else p.split(".")[-2] if "." in p else ""): how for i, p, tol, _, how in rows("r.tsv") if tol != "reml"}
    for key in [("contrast.paired", "g_rms"), ("contrast.paired", "g_difference"), ("contrast.independent", "g_pooled"), ("simulation.additive_sobol", "variance"),
                ("reliability.training_share", "between_variance_raw"), ("reliability.rater", "icc"), ("agreement.prescription", "descriptive_limits")]:
        assert kinds[key] == "formula", key
    for key in [("contrast.paired", "p"), ("trend.ols", "slope"), ("agreement.deming", "slope")]:
        assert kinds[key] == "separate", key


def test_every_result_matches_its_contract(results):
    for identity, envelope in results.items():
        outputs = contracts.contract(registry.REGISTRY.methods[identity])["outputs"]
        if (envelope["refusal"] or {}).get("code") == "RUNTIME_UNAVAILABLE" and not HAS_SCIPY:
            continue
        value = envelope["value"]
        assert set(value) == set(outputs) if isinstance(outputs, list) else not isinstance(value, dict), identity
        assert (envelope["provenance"]["inference"] is not None) == HAS_SCIPY * (
            registry.REGISTRY.methods[identity].runtime is not None or identity in registry.OPTIONAL_OUTPUT), identity


def test_normal_propagation_is_within_its_monte_carlo_error():
    inputs = INPUTS["uncertainty.linear"]
    jacobian, draws = inputs["jacobian"], 20_000
    result = ensemble.propagate_normal(lambda p: [sum(j * v for j, v in zip(row, p)) for row in jacobian],
                                       [0, 0, 0], inputs["covariance"], seed=20260917, draws=draws)
    expected = {path: float(v) for identity, path, _, v, _ in rows("r.tsv") if identity == "uncertainty.normal_mc"}
    get = lambda i, j: expected[f"covariance.{i}.{j}"]
    for i in range(2):
        for j in range(2):
            se = ((get(i, i) * get(j, j) + get(i, j) ** 2) / draws) ** .5
            assert abs(result["covariance"][i][j] - get(i, j)) <= TOLERANCE["monte_carlo_standard_errors"] * se


SCALE = {"ordinary": (0, 0), "large": (600, 0), "small": (-480, 0), "offset": (0, 1e9)}


@pytest.mark.parametrize("case,identity,path,expected", rows("julia.tsv"))
def test_julia_256_bit_reference(case, identity, path, expected):
    if case == "scaled":
        inputs = dict(jacobian=[[1e160, 0], [0, 1e-160]], covariance=[[1e-300, 0], [0, 1e300]])
    else:
        power, shift = SCALE[case]
        a = [ldexp(v, power) + shift for v in (1, 2.5, 4, 5.5, 8, 9.5)]
        b = [ldexp(v, power) + shift for v in (1.5, 2, 5, 5, 9.5, 9)]
        ids = IDS[:6]
        pairs = dict(reference=a, candidate=b, pair_ids=ids, candidate_ids=ids, reference_unit="cm", candidate_unit="cm")
        inputs = {"association.pearson_spearman": dict(first=a, second=b), "trend.sen_kendall": dict(times=a, values=b),
                  "trend.ols": dict(times=list(range(6)), values=b), "agreement.deming": pairs | dict(variance_ratio=1.5),
                  "reliability.icc.consistency.point": dict(values=[list(r) for r in zip(a, b)])}.get(identity, pairs)
    result = run(identity, inputs)
    required(result)
    assert isclose(pick(result["value"], path), float(expected), rel_tol=TOLERANCE["closed_form"])


def test_unrepresentable_mean_squares_refuse():
    result = run("reliability.icc.consistency.point", dict(values=[[ldexp(v, 600), ldexp(v + .5 * (i % 2), 600)] for i, v in enumerate((1, 2, 4, 7))]))
    assert result["refusal"]["code"] == "NUMERIC_RANGE"


def test_published_worked_examples():
    # Shrout and Fleiss (1979), table 2: six targets by four judges.
    judges = [[9, 2, 5, 8], [6, 1, 3, 2], [8, 4, 6, 8], [7, 1, 2, 6], [10, 5, 6, 9], [6, 2, 4, 7]]
    for model, published in (("one_way", .17), ("agreement", .29), ("consistency", .71)):
        assert round(run(f"reliability.icc.{model}.point", dict(values=judges))["value"]["icc"], 2) == published
    # Bland and Altman (1986), first peak-flow readings: mean difference -2.1 and SD 38.8 l/min.
    wright = [494, 395, 516, 434, 476, 557, 413, 442, 650, 433, 417, 656, 267, 478, 178, 423, 427]
    mini = [512, 430, 520, 428, 500, 600, 364, 380, 658, 445, 432, 626, 260, 477, 259, 350, 451]
    ids = list(range(17))
    value = run("agreement.limits.single", dict(reference=mini, candidate=wright, pair_ids=ids, candidate_ids=ids,
                                                reference_unit="cm", candidate_unit="cm"))["value"]
    assert (round(value["bias"], 1), round(value["difference_sd"], 1)) == (-2.1, 38.8)
