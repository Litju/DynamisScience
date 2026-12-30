"""Compare this source with the published 0.1.0 source, bit for bit, on seeded ordinary inputs.

Run: python parity.py <0.1.0 src directory> [seed]. Needs the inference runtime.
Exits with an error for any difference that COMPATIBILITY.md does not document.
"""
from collections import Counter
from dataclasses import asdict, is_dataclass
import importlib
from pathlib import Path
import random
import sys
import warnings

MODULES = "descriptive", "reliability", "agreement", "contrasts", "ensemble"


def load(path):
    for name in [n for n in sys.modules if n.startswith("dynamis_stats")]:
        del sys.modules[name]
    sys.path.insert(0, str(path))
    modules = {n: importlib.import_module(f"dynamis_stats.{n}") for n in MODULES}
    sys.path.pop(0)
    assert Path(modules["ensemble"].__file__).is_relative_to(Path(path).resolve()), modules["ensemble"].__file__
    return modules


def documented(name, old, new):
    if name == "reliability.repeatability" and old["model"] == "agreement" and old["k"] == 2:
        return old | {"interval": None, "df": None} == new
    if name == "contrasts.paired_change":
        delta = {"g_difference_ci": new["g_difference_ci"], "effect_intervals": new["effect_intervals"]}
        if old["n"] < 12:
            delta["g_rms_ci"] = None
        return old | delta == new
    if name == "contrasts.repeated_measures":
        pairs = [a | {"g_difference_ci": b["g_difference_ci"],
                      "g_rms_ci": None if a["n"] < 12 else a["g_rms_ci"]}
                 for a, b in zip(old["pairs"], new["pairs"], strict=True)]
        return old | {"pairs": pairs} == new
    if name == "descriptive.paired_correlation":
        return abs(old["pearson"]) > 1 and abs(new["pearson"]) == 1
    if name == "ensemble.summarize_ensemble":  # Replicates identical but for rounding.
        return new["mean_interval"] is None and old | {"mean_interval": None, "interval_reason": None} == new | {"interval_reason": None}
    return False


def compare(old, new, seed, rounds=150):
    r = random.Random(seed)
    same, expected, wrong = Counter(), Counter(), []

    def check(module, function, build):
        state, seen, name = r.getstate(), [], f"{module}.{function}"
        for version in (old, new):
            r.setstate(state)
            args, options = build(version[module])
            try:
                value = getattr(version[module], function)(*args, **options)
                seen.append(asdict(value) if is_dataclass(value) else value)
            except (ValueError, ArithmeticError) as error:
                seen.append(error)
        before, after = seen
        if isinstance(before, Exception):
            if not isinstance(after, ValueError):
                wrong.append((name, args, options, seen))
        elif not isinstance(after, Exception) and repr(before) == repr(after):
            same[name] += 1
        elif not isinstance(after, Exception) and documented(name, before, after):
            expected[name] += 1
        else:
            wrong.append((name, args, options, seen))

    def vector(n):
        scale, digits = 10 ** r.uniform(-4, 6), r.choice([0, 1, 2, 15])
        offset = r.choice([0, 0, scale * 10, -scale])
        return [round((offset + scale * r.gauss(0, 1)) / scale, digits) * scale for _ in range(n)]

    for turn in range(rounds):
        n, k = r.randint(3, 25), r.randint(2, 5)
        people = [str(i) for i in range(n)]

        def method_pairs(**options):
            a = vector(n)
            b = [x * r.uniform(.9, 1.1) + r.gauss(0, 1) * (abs(x) * .1 + 1e-3) for x in a]
            return (a, b), dict(pair_ids=people, candidate_ids=people, reference_unit="u", candidate_unit="u") | options

        def matrix():
            scale, spread = 10 ** r.uniform(-3, 4), r.choice([0, 1, 3])
            return [[b + scale * r.gauss(0, 1) * spread for _ in range(k)] for b in (scale * r.gauss(5, 2) for _ in range(n))]

        def covariance():
            root = [[r.gauss(0, 1) * 10 ** r.uniform(-3, 3) for _ in range(3)] for _ in range(3)]
            return [[r.gauss(0, 1) for _ in range(3)] for _ in range(2)], [[sum(a * b for a, b in zip(x, y)) for y in root] for x in root]

        check("descriptive", "describe", lambda m: ((vector(n),), {}))
        check("descriptive", "standing", lambda m: ((r.gauss(0, 3), vector(n)), {}))
        check("descriptive", "paired_correlation", lambda m: ((vector(n), vector(n)), {}))
        check("descriptive", "trend", lambda m: ((sorted(vector(n)), vector(n)), {}))
        for function in ("ordered_errors", "limits_of_agreement", "passing_bablok", "prescription_errors"):
            check("agreement", function, lambda m: method_pairs())
        check("agreement", "deming", lambda m: method_pairs(variance_ratio=10 ** r.uniform(-2, 2)))
        check("agreement", "repeated_limits", lambda m: method_pairs(subjects=[r.randint(0, 5) for _ in range(n)]))
        for model in ("one_way", "consistency", "agreement"):
            check("reliability", "repeatability", lambda m: ((matrix(),), dict(model=model)))
        check("reliability", "between_person_share", lambda m: ((matrix(),), {}))
        check("reliability", "personal_variation", lambda m: ((vector(n),), dict(scope="s")))
        check("reliability", "detectable_change", lambda m: ((abs(r.gauss(0, 5)),), {}))
        check("contrasts", "paired_change", lambda m: ((vector(n), vector(n)), dict(subjects=people)))
        check("contrasts", "repeated_measures", lambda m: ((matrix(),), dict(subjects=people, conditions=list("abcde")[:k])))
        if turn % 15 == 0:
            check("contrasts", "compare_groups", lambda m: ((vector(3 * n), [g for g in "abc" for _ in people]), dict(subjects=[g + i for g in "abc" for i in people])))
        check("ensemble", "summarize_ensemble", lambda m: (([m.RunSummary("d", "r", str(i), i, v, "iid") for i, v in enumerate(vector(n))],), {}))
        check("ensemble", "linear_covariance", lambda m: (covariance(), {}))
    return same, expected, wrong


if __name__ == "__main__":
    warnings.simplefilter("ignore")
    versions = load(sys.argv[1]), load(Path(__file__).resolve().parents[1] / "src")
    same, expected, wrong = compare(*versions, int(sys.argv[2]) if len(sys.argv) > 2 else 1)
    print(f"{sum(same.values())} results identical in {len(same)} kernels, {sum(expected.values())} documented differences, {len(wrong)} undocumented")
    for item in wrong[:5]:
        print(str(item)[:1200])
    sys.exit(bool(wrong) or len(same.keys() | expected.keys()) < 19)
