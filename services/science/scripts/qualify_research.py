"""Reproduce docs/lab/v2-protocol.md from a source installation."""
import json
from statistics import fmean, stdev

from dynamis_stats.research import provider
from dynamis_science.lab.dynamic import filter_twin
from dynamis_science.lab.observations import fixture
from dynamis_science.lab.trial import conduct, register


def evaluate():
    score = provider("research.logscore", "normal/v1", "N")
    errors = {k: [] for k in ("last", "average", "force", "combined")}
    metrics = {name: [] for name in ("force", "combined")}
    differences, trials = [], []
    for i in range(128):
        person = f"heldout-{i}"
        rows = fixture(91000+i, person)
        force = [r for r in rows if r.modality == "force"]
        paired = []
        for day in (5, 10, 15, 20, 25):
            past = [r.value for r in force if r.known <= day]
            target, = [r.value for r in force if r.event == day+1]
            errors["last"].append(past[-1]-target)
            errors["average"].append(fmean(past)-target)
            for name, channels in [("force", ("force",)), ("combined", ("force", "velocity"))]:
                pred = filter_twin(rows, person, day, channels=channels)["forecast"]["force"]
                errors[name].append(pred["mean"]-target)
                metrics[name].append((score(target, pred["mean"], pred["variance"]),
                                      pred["low"] <= target <= pred["high"], pred["high"]-pred["low"]))
            paired.append(metrics["combined"][-1][0]-metrics["force"][-1][0])
        differences.append(fmean(paired))
        fit = conduct(register(92000+i), 93000+i)["fit"]
        bias = fit["posterior_mean"]-5
        trials.append((bias, abs(bias) <= 1.95996398454*fit["posterior_sd"]))
    rmse = {k: fmean(e*e for e in v)**.5 for k,v in errors.items()}
    summary = {k: dict(zip(("nll", "coverage", "width"), map(fmean, zip(*v)))) for k,v in metrics.items()}
    bias, coverage = map(fmean, zip(*trials))
    return dict(subjects=len(differences), counts={k: len(v) for k,v in errors.items()},
                rmse=rmse, gaussian=summary, delta_nll=fmean(differences), paired_se=stdev(differences)/128**.5,
                crossover=dict(n=len(trials), bias=bias, coverage=coverage),
                checks=dict(complete=len(trials)==128 and all(len(v)==640 for v in errors.values()),
                            coverage=all(.91 <= s["coverage"] <= .99 for s in summary.values()),
                            beats_last=rmse["combined"] < rmse["last"], bias=abs(bias)<1))


if __name__ == "__main__":
    result = evaluate()
    result["checks"]["repeat"] = result == evaluate()
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(0 if all(result["checks"].values()) else 1)
