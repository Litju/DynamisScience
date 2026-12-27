"""Seeded coverage of every nominal 95% interval. Run: python coverage.py output.json

The 93% to 97% target and the designs were fixed before the first run. Results outside it
are reported as they are. They limit the claim for that method, not the arithmetic.
"""
from concurrent.futures import ProcessPoolExecutor
import json
from math import sqrt
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dynamis_stats import agreement, contrasts, descriptive, ensemble, reliability  # noqa: E402
from dynamis_stats._checks import Refusal  # noqa: E402

REPLICATES, TARGET = 4000, (0.93, 0.97)
IDS = [str(i) for i in range(60)]


def icc(rng, model, n=20, k=3):
    occasion = [rng.gauss(0, .5) if model != "one_way" else 0 for _ in range(k)]
    rows = [[p + o + rng.gauss(0, 1) for o in occasion] for p in (rng.gauss(0, 2) for _ in range(n))]
    truth = {"one_way": 4 / 5, "consistency": 4 / 5, "agreement": 4 / 5.25}[model]
    return reliability.repeatability(rows, model=model)["interval"], truth


def error_sd(rng):
    rows = [[p + rng.gauss(0, 1) for _ in range(2)] for p in (rng.gauss(0, 2) for _ in range(20))]
    return reliability.repeatability(rows)["error_interval"], 1


def pairs(rng, n, rho):
    x = [rng.gauss(0, 1) for _ in range(n)]
    return x, [rho * v + sqrt(1 - rho * rho) * rng.gauss(0, 1) for v in x]


def correlation(rng, kind, n):
    from math import asin, pi
    policy = "pearson-fisher/v1" if kind == "pearson" else "spearman-workoutpal/v1"
    r = descriptive.paired_correlation(*pairs(rng, n, .6))[kind]
    return descriptive.correlation_interval(r, n, policy=policy), .6 if kind == "pearson" else 6 / pi * asin(.3)


def bablok(rng):
    true = [rng.uniform(50, 150) for _ in range(40)]
    a, b = ([v * s + rng.gauss(0, 3) for v in true] for s in (1, 1.05))
    return agreement.passing_bablok(a, b, pair_ids=IDS[:40], candidate_ids=IDS[:40], reference_unit="u", candidate_unit="u")["slope_interval"], 1.05


def paired(rng, key, truth):
    before = [rng.gauss(0, 1) for _ in range(15)]
    return contrasts.paired_change(before, [v + .5 + rng.gauss(0, 1) for v in before], subjects=IDS[:15])[key], truth


def groups(rng, simultaneous):
    design = [("a", 8, 0, 1), ("b", 12, 1, 2)] + ([("c", 10, 1, 1.5)] if simultaneous else [])
    rows = [(rng.gauss(m, s), g, f"{g}{i}") for g, n, m, s in design for i in range(n)]
    found = contrasts.compare_groups(*list(zip(*rows))[:2], subjects=[r[2] for r in rows])["pairs"]
    if not simultaneous:
        return found[0]["ci"], 1
    return (0, 1) if all(p["games_howell_ci"][0] <= t <= p["games_howell_ci"][1] for p, t in zip(found, (1, 1, 0))) else (2, 3), 1


CASES = {
    "descriptive.mean_interval, n=8": lambda r: (descriptive.mean_interval([r.gauss(3, 2) for _ in range(8)])["interval"], 3),
    "trend.ols, n=10": lambda r: (descriptive.linear_trend(range(10), [.4 * i + r.gauss(0, 1) for i in range(10)])["interval"], .4),
    "association.pearson_interval, n=12, rho=0.6": lambda r: correlation(r, "pearson", 12),
    "association.spearman_interval, n=12, rho=0.6": lambda r: correlation(r, "spearman", 12),
    "association.spearman_interval, n=40, rho=0.6": lambda r: correlation(r, "spearman", 40),
    "reliability.icc.one_way, 20x3": lambda r: icc(r, "one_way"),
    "reliability.icc.consistency, 20x3": lambda r: icc(r, "consistency"),
    "reliability.icc.agreement, 20x3": lambda r: icc(r, "agreement"),
    "reliability.repeatability error SD, 20x2": error_sd,
    "agreement.passing_bablok, n=40": bablok,
    "contrast.paired mean, n=15": lambda r: paired(r, "ci", .5),
    "contrast.paired g_difference, n=15": lambda r: paired(r, "g_difference_ci", .5),
    "contrast.independent Welch, 8 v 12": lambda r: groups(r, False),
    "contrast.independent Games-Howell family, 8/12/10": lambda r: groups(r, True),
    "simulation.ensemble, n=10": lambda r: (ensemble.summarize_ensemble([ensemble.RunSummary("d", "m", str(i), i, r.gauss(1, 1), "iid") for i in range(10)]).mean_interval, 1),
}


def shard(name, part, replicates):
    rng, hits, refused = random.Random(f"dynamis-stats {name} {part}"), 0, 0
    for _ in range(replicates):
        try:
            bounds, truth = CASES[name](rng)
        except Refusal:
            bounds = None
        if bounds is None:
            refused += 1
        else:
            hits += bounds[0] <= truth <= bounds[1]
    return hits, refused


def summary(replicates, parts):
    hits, refused = map(sum, zip(*parts))
    rate = hits / (replicates - refused)
    return dict(replicates=replicates, withheld=refused, coverage=round(rate, 4),
                      standard_error=round(sqrt(rate * (1 - rate) / (replicates - refused)), 4), within_target=TARGET[0] <= rate <= TARGET[1])


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        # Studentized-range quantiles take about half a second per replicate, so that case has 1000.
        sizes = {name: 1000 if "Games" in name else REPLICATES for name in CASES}
        jobs = {name: [pool.submit(shard, name, part, size // 4) for part in range(4)] for name, size in sizes.items()}
        result = dict(target=TARGET, cases={name: summary(sizes[name], [j.result() for j in parts]) for name, parts in jobs.items()})
    Path(sys.argv[1]).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=1))
