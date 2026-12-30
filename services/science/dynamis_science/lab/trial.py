"""Synthetic two-period design. Registration is independent of the outcome stream."""
from random import Random

from dynamis_stats.research import provider


def register(seed):
    order = ["AB", "BA"] * 8
    Random(seed).shuffle(order)
    return dict(version="crossover/1", allocation={f"P{i:02}": v for i, v in enumerate(order)},
                assignment_seed=seed, washout_days=7, periods=[1, 9], outcome="peak force (N)",
                contrast="B minus A", tau=4., prior_sd=10., contrast_se=6.,
                assumptions="Randomized order, complete follow-up, no period effect, carryover or interference",
                method="research.crossover", policy="normal-hierarchy/v1")


def conduct(protocol, outcome_seed):
    if protocol != register(protocol["assignment_seed"]) or outcome_seed == protocol["assignment_seed"]:
        raise ValueError("Invalid protocol or reused randomization seed.")
    rng = Random(outcome_seed)
    rows = []
    for person, sequence in protocol["allocation"].items():
        effect = rng.gauss(5, 4)
        baseline = rng.gauss(600, 35)
        outcomes = [rng.gauss(baseline + (effect if arm == "B" else 0), 6/2**.5) for arm in sequence]
        rows.append([person, sequence, sequence, *outcomes, protocol["contrast_se"]])
    fit = provider(protocol["method"], protocol["policy"], "N")
    return dict(origin="SYNTHETIC", seed=outcome_seed, conduct=rows,
                fit=fit(rows, tau=protocol["tau"], prior_sd=protocol["prior_sd"]))
