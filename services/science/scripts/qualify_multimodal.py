"""Registered error-rate study of curve registration, sensor fusion and device drift. See docs/lab/multimodal-protocol.md."""
import sys

import numpy as np
import polars as pl

from dynamis_science.lab import analyse
from scripts import qualify_inference

FIRST = dict(develop=2500000, confirm=2600000)
N = dict(type="number", role=None, unit="N")
S = dict(type="number", role=None, unit="s")
CAT = dict(type="category", role=None, unit=None)
COLUMNS = dict(who=CAT | dict(role="subject"), t=S | dict(role="time"), y=N, p1=S, p2=S, g=CAT, known=S, sd=N, channel=CAT, mark=CAT, ref=N)


def ask(frame, **run):
    return analyse.run(frame, {c: COLUMNS[c] for c in frame.columns}, analyse.Analyse(sheet="s", run=run).run)


def shape(u):
    return 10 * np.exp(-((u - .3) / .08) ** 2) + 14 * np.exp(-((u - .7) / .1) ** 2)


def person(rng, scale=1.):
    k = np.array([0, .3 + rng.normal(0, .04), .7 + rng.normal(0, .04), 1])
    t = np.linspace(0, 1, 81)
    u = np.interp(t, k, [0, .3, .7, 1])
    size = rng.normal(0, scale, 3)
    return t, shape(u) + size[0] + size[1] * np.sin(np.pi * u) + size[2] * np.cos(2 * np.pi * u), k


def traces(rng, spec):
    rows = []
    for i, (group, scale) in enumerate(spec):
        t, y, k = person(rng, scale)
        rows.append(pl.DataFrame(dict(who=[f"P{i:02d}"] * 81, g=[group] * 81, t=t, y=y, p1=[k[1]] * 81, p2=[k[2]] * 81)))
    return pl.concat(rows)


def inside(frame, truth, **more):
    out = ask(frame, method="registered_curves", outcome="y", landmarks=["p1", "p2"], maximum_gap=.02, draws=1000, **more)
    band, times = np.array(out["tables"][0]["rows"]), out["tables"][1]["rows"]
    # the target knots are the average event times, so the true curve is known at every lined-up time
    marks = [0, *(row[1] for row in times), 1] if len(times[0]) == 5 else [0, .3, .7, 1]
    y = truth(np.interp(band[:, 0], marks, [0, .3, .7, 1]))
    return bool(((band[:, 2] <= y) & (y <= band[:, 3])).all())


def curve(rng):
    return dict(whole=inside(traces(rng, [("A", 1.)] * 15).drop("g"), shape))


def curves_equal(rng):
    return dict(whole=inside(traces(rng, [("A", 1.)] * 12 + [("B", 2.)] * 12), lambda u: 0 * u, by="g"))


def fusion(rng, factor=1.):
    path = np.cumsum(np.r_[rng.normal(50, 5), rng.normal(size=200) * np.sqrt(.1)])        # one step is 0.1 day
    rows = []
    for name, sd, every in (("a", .5, 5), ("b", 1., 10), ("c", 2., 5)):
        for i in range(0, 201, every):
            t = i / 10
            rows.append(("P", t, t + rng.uniform(0, 3), name, None if rng.random() < .2 else path[i] + rng.normal(0, sd * (factor if name == "a" else 1)), sd))
    frame = pl.DataFrame(rows, schema=["who", "t", "known", "channel", "y", "sd"], orient="row")
    out = ask(frame, method="sensor_fusion", participant="P", value="y", channel="channel", known="known", noise_sd="sd", start_mean=50, start_sd=5, drift_sd=1, every=1, maximum_age=5, channels_calibrated_to_one_scale=True)
    known = [row for row in out["tables"][0]["rows"] if row[1] is not None and row[0] <= 20]
    row = known[rng.integers(len(known))]
    truth = path[int(round(row[0] * 10))]          # estimates start at the first usable reading, on the 0.1 day grid
    return dict(flagged=not out["compatible"]) | (dict(state=bool(row[2] <= truth <= row[3])) if factor == 1 else {})


def device(rng):
    t, x = np.repeat(np.arange(5.) * 30, 4), np.tile([20., 40, 60, 80], 5)

    def read(value, day):
        return 1 + 1.03 * value + .02 * day + rng.normal(0, .5)
    true, day = rng.uniform(25, 75), rng.uniform(0, 120)
    frame = pl.DataFrame(dict(t=t, ref=x, y=[read(a, b) for a, b in zip(x, t)]))
    out = ask(frame, method="device_drift", device="y", reference="ref", correct_at=day, device_reading=read(true, day), allowed_error=2)
    row = out["tables"][1]["rows"][0]
    return dict(true=bool(row[2] <= true <= row[3]))


if __name__ == "__main__":
    qualify_inference.MECHANISMS = dict(curve=curve, curves_equal=curves_equal, fusion=fusion, fusion_triple=lambda g: fusion(g, 3.), device=device)
    qualify_inference.FIRST = FIRST
    qualify_inference.main(sys.argv[1:])
