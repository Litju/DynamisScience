"""Registered study of the learned twin. See docs/lab/learned-protocol.md."""
import sys

import numpy as np
import polars as pl

from dynamis_science.lab import analyse
from scripts import qualify_inference

FIRST = dict(develop=2700000, confirm=2800000)
D, N = dict(type="number", role=None, unit="day"), dict(type="number", role=None, unit="N")
COLUMNS = dict(who=dict(type="category", role="subject", unit=None), day=D | dict(role="time"), known=D, dose=dict(type="number", role=None, unit="AU"), force=N, speed=dict(type="number", role=None, unit="m/s"))


def squad(rng, persons=10, days=60, noise=(12., .05), saturation=0., effect=1., fatigue=0.):
    """Weekly pattern of doses, a wandering state (SD 15 N, memory 6 days), persons SD 25 N, response to load, force every 2nd and speed every 3rd day."""
    rows = []
    for i in range(persons):
        level, x = rng.normal(0, 25), rng.normal(0, 15)
        slope, a = effect * rng.normal(6, 2), np.exp(-1 / 6)
        fit = tired = 0.
        for d in range(days):
            dose = 0. if rng.random() < .3 else float(rng.gamma(6, 50))
            state = level + x + slope * (fit - 3) - fatigue * (tired - 1)
            late = d + rng.integers(0, 2)
            rows.append((f"P{i:02d}", float(d), float(d), dose, None, None))
            if d % 2 == i % 2:
                rows.append((f"P{i:02d}", float(d), float(late), None, 1000 + state + rng.normal(0, noise[0]), None))
            if d % 3 == i % 3:
                rows.append((f"P{i:02d}", float(d), float(d), None, None, 3 + .004 * state + rng.normal(0, noise[1])))
            g = dose / 300
            g = g / (1 + saturation * g)
            fit, tired = (fit + g) * np.exp(-1 / 12), (tired + g) * np.exp(-1 / 3)
            x = a * x + np.sqrt(1 - a * a) * rng.normal(0, 15)
    return pl.DataFrame(rows, schema=list(COLUMNS), orient="row")


def ask(frame, **more):
    run = dict(method="learned_twin", participant="P00", outcomes=["force", "speed"], daily_dose="dose", known_day="known", check_from_day=32, cutoff_day=55, forecast_day=58, planned_daily_dose=210) | more
    return analyse.run(frame, COLUMNS, analyse.Analyse(sheet="s", run=run).run)


def study(rng, **world):
    frame = squad(rng, **world)
    out = ask(frame)
    check = {(q[0], q[1]): q for q in out["tables"][2]["rows"]}
    learned = {q[0]: q for q in out["tables"][3]["rows"]}
    noise = learned["Noise of one reading, force"]
    ours = check["force", "Learned twin"]
    simple = min(check["force", n][3] for n in ("Same as last time", "Own average"))
    return dict(force_inside=ours[5] / 100, speed_inside=check["speed", "Learned twin"][5] / 100, noise=bool(noise[3] <= world.get("noise", (12.,))[0] <= noise[4]),
                beats_simple=bool(ours[3] < simple), gain_over_simple=1 - ours[3] / simple, gain_over_one_sensor=1 - ours[3] / check["force", "First sensor only"][3])


MECHANISMS = dict(nominal=lambda g: study(g), triple=lambda g: study(g, noise=(36., .15)), saturating=lambda g: study(g, saturation=1.5, effect=2.), fatigue=lambda g: study(g, fatigue=20.),
                  no_effect=lambda g: study(g, effect=0.))

if __name__ == "__main__":
    qualify_inference.MECHANISMS, qualify_inference.FIRST = MECHANISMS, FIRST
    qualify_inference.main(sys.argv[1:])
