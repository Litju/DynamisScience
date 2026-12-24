"""Write data.js for the interactive concept: a synthetic football squad, modelled by the real engine.

Run from services/science: python ../../docs/lab/concept/build_data.py
"""
import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path.cwd()))
from dynamis_science.lab import squad  # noqa: E402
from dynamis_science.lab.lab import Lab, design_ranges  # noqa: E402
from dynamis_science.lab.synthetic import generate_squad  # noqa: E402

DRAWS, METRICS = 300, ("CMJ_HEIGHT", "IMTP_PEAK_FORCE")
short = lambda x, n=4: [float(f"{v:.{n}g}") for v in x]  # noqa: E731


def calibrate(job):
    folder, request = job
    return Lab(folder).call("calibrate", request)["digest"]


def matters(job):
    folder, twin, pooled = job
    out = Lab(folder).call("sensitivity", dict(twin=twin, pool=pooled, weeks=4, ranges=design_ranges(), accept_exploratory=True))["result"]
    return [dict(name=i["name"], first=round(i["first"], 3), total=round(i["total"], 3)) for i in out["inputs"]]


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, ProcessPoolExecutor(3) as workers:
        files, work = generate_squad(Path(folder) / "source"), str(Path(folder) / "workspace")
        lab = Lab(work)
        dataset = lab.call("import_data", dict(name="Football squad", origin="SYNTHETIC", **{k: str(files[k]) for k in ("exposures", "tests", "roster")}))["digest"]
        roster = lab.roster(dataset).to_dicts()
        jobs = [(work, dict(dataset=dataset, athlete=r["athlete"], metric=m, dose="session_rpe")) for m in METRICS for r in roster]
        twins = list(workers.map(calibrate, jobs))
        out = dict(dataset=dataset[:10], roster=roster, models={}, squads={})
        for k, metric in enumerate(METRICS):
            mine = twins[k * len(roster):(k + 1) * len(roster)]
            pooled = lab.call("pool", dict(twins=mine))
            use = [pooled["digest"]] if pooled["status"] == "SUPPORTED" else []
            members, stored, _ = lab.members(mine, use)
            effects = {r["athlete"]: r["effects"] for r in pooled["athletes"]}
            rows = []
            for m in members:
                t, d = stored[m.digest], m.draws.take(slice(0, DRAWS))
                rows.append(dict(athlete=m.athlete, digest=m.digest[:10], basis=m.basis, usual=round(m.usual, 3), gain=round(t["gate"]["gain"], 1), horizon=t["horizon"],
                                 habitual=round(m.habitual, 3), week=short(m.week), range=t["dose_range"], day=t["series"]["day"], value=short(t["series"]["value"]),
                                 mae=[round(t["gate"][x], 3) for x in ("mae", "baseline_mae", "last_value_mae")], forecasts=t["gate"]["forecasts"],
                                 effects={n: {w: {q: round(v, 1) for q, v in e.items()} for w, e in both.items()} for n, both in effects[m.athlete].items()},
                                 draws={n: short(v) for n, v in vars(d).items() if n != "now"}))
                if k == 0:
                    out.setdefault("dose", {})[m.athlete] = [round(x) for x in t["series"]["dose"]]
            out |= dict(start=t["start"], now=t["now"])
            if use:
                for row, answer in zip(rows, workers.map(matters, [(work, d, use[0]) for d in mine])):
                    row["matters"] = answer
            out["models"][metric] = rows
            out["squads"][metric] = dict(digest=pooled["digest"][:10], status=pooled["status"], gate=pooled["gate"], squad=pooled["squad"], unit=pooled["unit"])
            # the page recomputes these without drift and compares, so its arithmetic is checked against the engine
            on = date.fromisoformat(out["now"]) + timedelta(14)
            scenarios = [squad.SquadScenario(name="a"), squad.SquadScenario(name="b", plan=squad.PlanSpec(
                volume=0.9, taper_days=5, taper_cut=0.3, matches=[on - timedelta(8), on - timedelta(4)], minutes="expected_minutes", match_rpe=8, rest_after=1))]
            parity = []
            for m in members[:6]:
                d = m.draws.take(slice(0, DRAWS))
                quiet = type(d)(d.now, **{n: np.zeros(DRAWS) if n == "lam" else np.array(short(v)) for n, v in vars(d).items() if n != "now"})
                still = squad.Member(**{**vars(m), "draws": quiet})
                parity.append([float(v.mean()) for v in squad.paths([still], scenarios, lab.roster(dataset), on, 1)[0][:, 0]])
            out["squads"][metric]["parity"] = parity
    path = Path(__file__).with_name("data.js")
    path.write_text("const DATA=" + json.dumps(out, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(path.stat().st_size // 1024, "KB", out["now"], {m: (s["status"], round(s["gate"]["gain"], 1)) for m, s in out["squads"].items()})
    print(" ".join(f"{r['athlete']}:{r['basis']}/{r['horizon']}" for r in out["models"]["CMJ_HEIGHT"]))


if __name__ == "__main__":
    main()
