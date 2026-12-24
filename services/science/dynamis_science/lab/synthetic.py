"""Synthetic athletes with known truth, for demonstration and qualification. Never empirical evidence."""
from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .response import component

START = date(2026, 1, 5)  # a Monday
WEEKS = 30
WAVE = (1, 1, 1, 1, 1.15, 1.35, 1.6, 0.5, 1.1, 1.4, 1.75, 0.4)  # weekly dose relative to habitual
# effects are outcome units per sustained doubling of habitual dose: (fitness, fatigue)
TRUTH = {
    "A01": dict(story="Clear response, varied training", effect=(9.0, -7.5), drift=0.0),
    "A02": dict(story="Moderate response", effect=(5.0, -4.0), drift=0.002),
    "A03": dict(story="No response to dose", effect=(0.0, 0.0), drift=0.0),
    "A04": dict(story="Drifts for reasons unrelated to dose", effect=(0.0, 0.0), drift=0.03),
    "A05": dict(story="Tested once a month", effect=(9.0, -7.5), drift=0.0, every=28),
    "A06": dict(story="Many sessions with unknown dose", effect=(9.0, -7.5), drift=0.0, unknown=0.2),
    "A07": dict(story="Training dose never changes", effect=(9.0, -7.5), drift=0.0, flat=True),
    "A08": dict(story="Clear response, a few unknown sessions", effect=(9.0, -7.5), drift=0.0, unknown=0.05),
}
TAU = (38.0, 8.0)
# level, session noise SD, trial noise SD, response scale relative to CMJ, days between tests, trials
OUTCOMES = {"CMJ_HEIGHT": (38.0, 0.9, 0.7, 1.0, 4, 3), "IMTP_PEAK_FORCE": (2900.0, 75.0, 45.0, 70.0, 7, 2),
            "MEAN_VELOCITY": (0.62, 0.018, 0.015, 0.014, 7, 3)}
UNITS = {"CMJ_HEIGHT": "cm", "IMTP_PEAK_FORCE": "N", "MEAN_VELOCITY": "m/s"}


def generate(folder: str | Path, seed: int = 20261223, weeks: int = WEEKS) -> dict:
    """Write exposures.csv, tests.csv and truth.json; returns their paths."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    exposures, tests = [], []
    for index, (athlete, spec) in enumerate(TRUTH.items()):
        rng = np.random.default_rng([seed, index])
        days, base = weeks * 7, rng.uniform(85, 125)
        dose = np.zeros(days)
        for day in range(days):
            if day % 7 not in (0, 2, 4):
                continue
            wave = 1.0 if spec.get("flat") else WAVE[(day // 7) % len(WAVE)]
            sets, reps = max(1, round(5 * wave)), 5
            load = round(base * (1 if spec.get("flat") else rng.normal(1, 0.05)) / 2.5) * 2.5
            missed = not spec.get("flat") and rng.random() < 0.04
            hidden = rng.random() < spec.get("unknown", 0)
            dose[day] = 0 if missed else sets * reps * load
            exposures.append(dict(athlete=athlete, date=START + timedelta(day), exercise="Back squat",
                                  status="missed" if missed else "unknown" if hidden else "performed",
                                  sets="" if hidden or missed else sets, reps="" if hidden or missed else reps,
                                  load_kg="" if hidden or missed else load, minutes=round(rng.normal(62, 6)),
                                  rpe="" if hidden or missed else int(np.clip(round(5.5 + 1.6 * wave + rng.normal(0, 0.5)), 1, 10))))
        relative = dose / dose[:28].mean() - 1
        F, G = component(relative, np.array(TAU)).T
        for metric, (level, noise, trial_noise, scale, every, trials) in OUTCOMES.items():
            level *= rng.normal(1, 0.05)
            drift = np.cumsum(rng.normal(0, noise * np.sqrt(spec["drift"]), days))
            for day in range(3 if metric == "CMJ_HEIGHT" else 7, days, spec.get("every", every)):
                session = level + scale * (spec["effect"][0] * F[day] + spec["effect"][1] * G[day]) + drift[day] + rng.normal(0, noise)
                tests += [dict(athlete=athlete, date=START + timedelta(day), metric=metric, trial=k + 1,
                               value=round(session + rng.normal(0, trial_noise), 4 if metric == "MEAN_VELOCITY" else 2),
                               unit=UNITS[metric]) for k in range(trials)]
    out = {}
    for name, rows in (("exposures", exposures), ("tests", tests)):
        out[name] = folder / f"{name}.csv"
        with out[name].open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, rows[0])
            writer.writeheader()
            writer.writerows(rows)
    out["truth"] = folder / "truth.json"
    out["truth"].write_text(json.dumps(dict(label="SYNTHETIC", seed=seed, tau_days=TAU, athletes=TRUTH), indent=2), encoding="utf-8")
    return out
