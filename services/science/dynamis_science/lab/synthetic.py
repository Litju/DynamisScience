"""Synthetic athletes with known truth, for demonstration and qualification. Never empirical evidence."""
from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .availability import PUBLISHED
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
    return _write(folder, dict(exposures=exposures, tests=tests), dict(label="SYNTHETIC", seed=seed, tau_days=TAU, athletes=TRUTH))


def _write(folder: Path, tables: dict[str, list[dict]], truth: dict) -> dict:
    out = {}
    for name, rows in tables.items():
        out[name] = folder / f"{name}.csv"
        with out[name].open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, rows[0])
            writer.writeheader()
            writer.writerows(rows)
    out["truth"] = folder / "truth.json"
    out["truth"].write_text(json.dumps(truth, indent=2), encoding="utf-8")
    return out


# position -> (players, body mass mean, jump height mean); masses, loads, match RPE and test noise follow the
# published football values listed in docs/lab/evidence.md, jump differences between positions are assumed
KINDS = ("Hamstring", "Adductor", "Calf", "Ankle ligament")
FOOTBALL = {"Goalkeeper": (2, 84, 42.0), "Centre back": (4, 83, 41.0), "Full back": (4, 75, 42.0),
            "Midfielder": (6, 72, 40.0), "Winger": (4, 70, 43.0), "Striker": (3, 79.5, 42.0)}
MINUTES = {"Starter": 90, "Rotation": 55, "Reserve": 15}
SESSIONS = {0: (45, 3.0), 1: (75, 6.0), 3: (70, 5.5), 4: (45, 3.5)}  # weekday -> minutes, RPE in a one-match week


def generate_squad(folder: str | Path, seed: int = 20261224, weeks: int = 28, positions: dict | None = None, responders: float = 0.8, noise_scale: float = 1.0, injured: bool = False) -> dict:
    """A football squad with a match calendar, session-RPE load, jump and pull tests, and a roster.

    Congested periods have a midweek match; players respond differently and some do not respond at all.
    With ``injured``, players miss time at published rates, and one returns from five weeks away two weeks before the end.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    exposures, tests, roster, injuries, truth, number = [], [], [], [], {}, 0
    for position, (players, mass, jump) in (positions or FOOTBALL).items():
        for k in range(players):
            number += 1
            athlete, rng = f"P{number:02d}", np.random.default_rng([seed, number])
            status = "Starter" if k < players // 2 else "Reserve" if k == players - 1 else "Rotation"  # 11, 6 and 6 of 23
            body = round(rng.normal(mass, 4), 1)
            responds = rng.random() < responders
            effect = (rng.normal(0.20, 0.05), rng.normal(-0.20, 0.05)) if responds else (0.0, 0.0)  # share of the athlete's level
            days = weeks * 7
            dose, luck, back = np.zeros(days), np.random.default_rng([seed, number, 1]), 0
            planted = days - 49 if number == 12 else None
            for day in range(days):
                if day < back:
                    continue
                week, weekday = divmod(day, 7)
                congested, off = week % 9 in (5, 6, 7), week % 14 == 13   # three two-match weeks in nine; a free week
                kind, minutes, rpe = "pitch", *SESSIONS.get(weekday, (0, 0.0))
                if off:
                    minutes *= 0.5
                elif weekday == 5 or congested and weekday == 2:
                    kind, minutes, rpe = "match", max(0, min(95, rng.normal(MINUTES[status], 12))), 7.9
                    if minutes < 30:  # unused players train instead
                        kind, minutes, rpe = "pitch", 55, 6.0
                elif congested:
                    minutes *= 0.6
                elif week % 9 in (2, 3):
                    minutes *= 1.35
                if minutes <= 0:
                    continue
                minutes, rpe = round(minutes * rng.normal(1, 0.06)), int(np.clip(round(rpe + rng.normal(0, 0.7)), 1, 10))
                dose[day] = minutes * rpe
                exposures.append(dict(athlete=athlete, date=START + timedelta(day), activity=kind, status="performed", minutes=minutes, rpe=rpe))
                rate, mean, sd = PUBLISHED["match" if kind == "match" else "training"]
                if injured and (day == planted or luck.random() < rate / 1000 * minutes / 60):
                    s2 = np.log(1 + (sd / mean) ** 2)
                    out = 35 if day == planted else max(1, round(luck.lognormal(np.log(mean) - s2 / 2, np.sqrt(s2))))
                    back = day + 1 + out
                    injuries.append(dict(athlete=athlete, date=START + timedelta(day), returned=START + timedelta(back) if back < days else None,
                                         setting="match" if kind == "match" else "training", kind=str(luck.choice(KINDS, p=(0.3, 0.2, 0.2, 0.3)))))
            F, G = component(dose / dose[:28].mean() - 1, np.array(TAU)).T
            levels = {}
            away = {x["date"] + timedelta(k) for x in injuries if x["athlete"] == athlete for k in range(1, ((x["returned"] or START + timedelta(days)) - x["date"]).days)}
            for metric, level, noise, trial_noise, every, trials in (
                    ("CMJ_HEIGHT", rng.normal(jump, 3.0), 0.030 * noise_scale, 0.022 * noise_scale, (1, 4), 3),
                    ("IMTP_PEAK_FORCE", 165 * body**0.67 * rng.normal(1, 0.07), 0.035 * noise_scale, 0.02 * noise_scale, (1,), 2)):
                unit, levels[metric] = UNITS[metric], float(level)
                for day in range(7, days):
                    if day % 7 in every and START + timedelta(day) not in away:
                        session = level * (1 + effect[0] * F[day] + effect[1] * G[day] + rng.normal(0, noise))
                        tests += [dict(athlete=athlete, date=START + timedelta(day), metric=metric, trial=t + 1,
                                       value=round(session + level * rng.normal(0, trial_noise), 2), unit=unit) for t in range(trials)]
            roster.append(dict(athlete=athlete, position=position, role=status, body_mass=body, expected_minutes=MINUTES[status]))
            truth[athlete] = dict(position=position, responds=bool(responds), effect_share=effect, level=levels)
    return _write(folder, dict(exposures=exposures, tests=tests, roster=roster) | (dict(injuries=injuries) if injured else {}), dict(label="SYNTHETIC", seed=seed, tau_days=TAU, athletes=truth))
