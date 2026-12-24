"""Write data.js for the interactive concept: synthetic athletes, calibrated by the real engine.

Run from services/science: python ../../docs/lab/concept/build_data.py
"""
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path.cwd()))
from dynamis_science.lab import data, simulate  # noqa: E402
from dynamis_science.lab.lab import Lab  # noqa: E402
from dynamis_science.lab.response import Refusal  # noqa: E402
from dynamis_science.lab.synthetic import TRUTH, generate  # noqa: E402

DRAWS = 400
short = lambda x: [float(f"{v:.5g}") for v in x]  # noqa: E731

with tempfile.TemporaryDirectory() as folder:
    files = generate(Path(folder) / "source")
    lab = Lab(Path(folder) / "workspace")
    dataset = lab.call("import_data", dict(name="Synthetic squad", origin="SYNTHETIC", exposures=str(files["exposures"]), tests=str(files["tests"])))
    tests, exposures = lab.tables(dataset["digest"])
    out = []
    for athlete, metric in [(a, "CMJ_HEIGHT") for a in TRUTH] + [("A01", "IMTP_PEAK_FORCE"), ("A01", "MEAN_VELOCITY")]:
        unknown = "session_mean" if athlete == "A08" else "refuse"
        label, unit = data.METRICS[metric][:2]
        item = dict(athlete=athlete, story=TRUTH[athlete]["story"], metric=metric, label=label, unit=unit)
        try:
            twin = lab.call("calibrate", dict(dataset=dataset["digest"], athlete=athlete, metric=metric, unknown=unknown))
        except Refusal as refusal:
            mine = tests.filter((tests["athlete"] == athlete) & (tests["metric"] == metric)).group_by("date").agg(value=pl.col("value").mean()).sort("date")
            dose = data.daily_dose(exposures.filter(exposures["athlete"] == athlete), "volume_load")
            start = dose["date"].min()
            days = np.zeros((dose["date"].max() - start).days + 1)
            for row in dose.iter_rows(named=True):
                days[(row["date"] - start).days] = row["dose"]
            item |= dict(refused=str(refusal), start=start.isoformat(), dose=short(days), day=[(d - start).days for d in mine["date"]], value=short(mine["value"]),
                         unresolved=[(r["date"] - start).days for r in dose.iter_rows(named=True) if r["unresolved"]])
            out.append(item)
            continue
        draws = lab.draws(twin).take(slice(0, DRAWS))
        gate = twin["gate"]
        item |= dict(digest=twin["digest"][:10], status=twin["status"], start=twin["start"], now=twin["now"], habitual=twin["habitual"], horizon=twin["horizon"],
                     range=twin["dose_range"], gate={k: gate[k] for k in ("baseline", "gain", "gain_se", "mae", "baseline_mae", "last_value_mae", "coverage80", "forecasts")},
                     leads=twin["leads"], parameters=twin["parameters"], assumptions=twin["assumptions"], dose=short(twin["series"]["dose"]),
                     day=twin["series"]["day"], value=short(twin["series"]["value"]), fitted=short(twin["series"]["fitted"]),
                     draws={k: short(v) for k, v in draws.__dict__.items() if k != "now"})
        weekday, weekly = date.fromisoformat(twin["now"]).weekday(), twin["habitual"] * 7
        plans = [simulate.block("Hold", weekly, 6, start_weekday=weekday), simulate.block("Taper", weekly, 6, start_weekday=weekday, taper_days=10, taper_cut=0.5)]
        quiet = simulate.Draws(draws.now, **{k: (np.zeros(DRAWS) if k == "lam" else v) for k, v in draws.__dict__.items() if k != "now"})
        paths = simulate.run(quiet, plans, twin["habitual"], 1)
        item["parity"] = [float(paths[p.name][-1].mean()) for p in plans]  # the page recomputes these and compares
        if twin["status"] == "SUPPORTED":
            ranges = dict(weekly=(0.85 * weekly, 1.15 * weekly), taper_days=(0, 14), taper_cut=(0, 0.5), adherence=(0.8, 1.0))
            item["matters"] = lab.call("sensitivity", dict(twin=twin["digest"], weeks=6, ranges=ranges, accept_exploratory=True))["result"]
        out.append(item)
    Path(__file__).with_name("data.js").write_text("const DATA=" + json.dumps(dict(dataset=dataset["digest"][:10], models=out), separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(len(out), "models,", Path(__file__).with_name("data.js").stat().st_size // 1024, "KB")
