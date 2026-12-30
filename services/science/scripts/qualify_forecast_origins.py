"""Repeat the prespecified learned-twin panel at corrected forecast origins. Synthetic only."""
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
import time
import traceback

import numpy as np

from dynamis_science.lab.lab import _analysis_environment
from dynamis_science.lab.response import Refusal
from scripts.qualify_learned import FIRST, ask, squad

WORLDS = dict(nominal={}, triple=dict(noise=(36., .15)), saturating=dict(saturation=1.5, effect=2.),
              fatigue=dict(fatigue=20.), no_effect=dict(effect=0.))


def evaluate(world, seed):
    frame = squad(np.random.default_rng(seed), **WORLDS[world])
    result = ask(frame)
    if result["model_version"] != "learned-state-space/2":
        raise ValueError("Expected the prospective implementation")
    tables = result["tables"]
    scores = {(row[0], row[1]): row for row in tables[2]["rows"]}
    noise = next(row for row in tables[3]["rows"] if row[0] == "Noise of one reading, force")
    actual = WORLDS[world].get("noise", (12.,))[0]
    rows = tables[6]["rows"]
    if not all(target-origin == 3 and replaced == 2 for _, origin, target, _, replaced in rows):
        raise ValueError("Unexpected exposure availability in the synthetic panel")
    metrics = {}
    for channel in ("force", "speed"):
        ours = scores[channel, "Learned twin"]
        rivals = [scores[channel, name] for name in ("Same as last time", "Own average", "No load")]
        if any(row[2] != ours[2] for row in rivals) or sum(row[3] == channel for row in rows) != ours[2]:
            raise ValueError("Unpaired held-out comparisons")
        simple = min(row[3] for row in rivals[:2])
        metrics[channel] = dict(count=ours[2], coverage=ours[5]/100, crps=ours[3], simple=simple,
                                gain=1-ours[3]/simple, no_load_gain=1-ours[3]/rivals[2][3])
    return dict(noise_inside=noise[3] <= actual <= noise[4], metrics=metrics, scores=tables[2]["rows"],
                gain_over_one_sensor=1-metrics["force"]["crps"]/scores["force", "First sensor only"][3],
                noise=noise, draws=result["effective_draws"], supported=result["supported"])


def average(values):
    return dict(mean=statistics.fmean(values),
                mcse=statistics.stdev(values)/math.sqrt(len(values)) if len(values) > 1 else None)


def summarize(world, records):
    valid = [row for row in records if row["status"] == "computed"]
    report = dict(attempted=len(records), computed=len(valid),
                  refused=sum(row["status"] == "refused" for row in records),
                  errors=sum(row["status"] == "error" for row in records), meets_screen=False)
    if not valid:
        return report
    for channel in ("force", "speed"):
        samples = [row["metrics"][channel] for row in valid]
        count = sum(q["count"] for q in samples)
        total = math.fsum(q["count"]*q["coverage"] for q in samples)
        coverage = total/count
        # Ratio-estimator uncertainty with squads as independent clusters.
        influence = [len(samples)*q["count"]*(q["coverage"]-coverage)/count for q in samples]
        report[channel] = dict(forecasts=count, pooled=coverage, mcse=average(influence)["mcse"],
                               gain=average([q["gain"] for q in samples]),
                               no_load_gain=average([q["no_load_gain"] for q in samples]),
                               crps=average([q["crps"] for q in samples]),
                               simple=average([q["simple"] for q in samples]))
    report["noise_coverage"] = statistics.fmean(r["noise_inside"] for r in valid)
    report["gain_over_one_sensor"] = average([r["gain_over_one_sensor"] for r in valid])
    force = report["force"]
    ok = (force["crps"]["mean"] <= 1.02*force["simple"]["mean"] if world == "no_effect" else
          force["crps"]["mean"] < force["simple"]["mean"])
    report["meets_screen"] = (len(records) == 100 and not report["errors"] and report["refused"] <= 1
                              and report["noise_coverage"] >= .90 and ok
                              and all(.92 <= report[c]["pooled"] <= .98 for c in ("force", "speed")))
    return report


def main(output):
    output.mkdir(exist_ok=False)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    report = dict(source=commit, environment=_analysis_environment(), worlds={})
    for name in WORLDS:
        records = []
        with (output / f"{name}.jsonl").open("x", encoding="utf8") as log:
            for i in range(100):
                seed = FIRST["confirm"] + i
                start = time.monotonic()
                row = dict(world=name, seed=seed)
                try:
                    row.update(evaluate(name, seed), status="computed")
                except Refusal as exc:
                    row.update(status="refused", message=str(exc))
                except Exception:
                    row.update(status="error", message=traceback.format_exc())
                row["seconds"] = time.monotonic()-start
                print(json.dumps(row, allow_nan=False), file=log, flush=True)
                records.append(row)
                if (i+1) % 10 == 0:
                    print(name, i+1, flush=True)
        report["worlds"][name] = summarize(name, records)
        (output / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")
    if any(world["errors"] for world in report["worlds"].values()):
        raise RuntimeError("Computational failures retained. Inspect individual records.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
