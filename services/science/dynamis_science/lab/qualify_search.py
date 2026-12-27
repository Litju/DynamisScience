"""Does a plan that the search finds really give what it promises? Known truth, in studies that the search never saw.

    python -m dynamis_science.lab.qualify_search docs/lab/qualification-search.json --repeats 30 --part 0 --parts 3

Fixed before the first run. Each study: 16 persons, 12 tests in 180 days, one exposure. The search may use 60 to 130% of usual, 100% on average,
over four weeks. It is qualified for a truth when (a) the 95% range of its gain holds the true gain in at least 90% of studies, (b) the promised
gain is on average no more than 10% of the best possible gain above the true one, and (c) it reaches at least 80% of the best possible gain on average.
A truth without an effect needs (a) and a clear gain claimed in at most 10%. Seeds start at 8,000,000 and were not used while building.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from . import engines, models, search

LENGTHS, LIMITS = [7, 7, 7, 7], search.Bound(lowest=60, highest=130, average_to=100)
CASES = {"one lasting effect": dict(slow=.12), "lasting gain and short tiredness, both modelled": dict(slow=.16, fast=-.10, two=True),
         "lasting gain and short tiredness, tiredness not modelled": dict(slow=.16, fast=-.10), "no effect": dict(slow=0.), "effect levels off": dict(slow=.12, bend=True)}


def oracle_plan(slopes: np.ndarray) -> np.ndarray:
    """Equal-length weeks with 60–130% exposure and at most 100% on average.

    Starting at the lower bounds, any transfer from a smaller to a larger
    unsaturated slope improves the objective. Leave unused capacity at zero
    or negative marginal utility.
    """
    plan = np.full(len(slopes), -.4)
    room = -plan.sum()
    for i in np.argsort(-slopes):
        if slopes[i] <= 0 or room <= 0:
            break
        amount = min(.7, room)
        plan[i] += amount
        room -= amount
    return plan


def study(seed: int, c: dict):
    """(tests, exposure, true mean gain of a plan given as change from usual)."""
    rng, D, tau = np.random.default_rng(seed), 180, (30., 5.)
    tests, load, persons = [], [], []
    size = np.array([c["slow"], c.get("fast", 0.)])
    for i in range(16):
        x = rng.gamma(2, 20, D) * (1 + .6 * np.sin(np.arange(D) / 20 + rng.uniform(0, 6))) * (rng.random(D) < .7)
        usual, own, F, dev = x.mean(), size * rng.normal(1, .3, 2), np.zeros(2), np.zeros((D, 2))
        k = np.expm1(1 / np.array(tau))
        for d in range(D):
            dev[d] = F - usual * (1 - np.exp(-d / np.array(tau)))
            F = (F + x[d] * k) * np.exp(-1 / np.array(tau))
        bend = (lambda v: 15 * np.tanh(v / 15)) if c.get("bend") else (lambda v: v)
        level = rng.normal(55, 5)
        for d in np.sort(rng.choice(np.arange(4, D), 12, False)):
            tests.append((f"P{i:02}", date(2026, 1, 1) + timedelta(int(d)), level + float(bend(dev[d]) @ own) + rng.normal(0, .9)))
        load += [(f"P{i:02}", date(2026, 1, 1) + timedelta(d), float(x[d])) for d in range(D)]
        persons.append((usual, own, F, bend))

    # Independent daily recurrence, without calling the fitted model or optimizer.
    W = np.zeros((2, len(LENGTHS)))
    decay = np.exp(-1 / np.array(tau))
    for phase, days in enumerate(LENGTHS):
        for _ in range(days):
            W *= decay[:, None]
            W[:, phase] += 1 - decay

    def gain(change: np.ndarray) -> float:
        out = []
        for usual, own, F, bend in persons:
            base = F * np.exp(-28 / np.array(tau)) + usual * W.sum(1) - usual * (1 - np.exp(-(D + 28) / np.array(tau)))
            out.append(float((bend(base + usual * W @ change) - bend(base)) @ own))
        return float(np.mean(out))

    if c.get("bend"):
        # The only active component is the slow one. Bound the population
        # derivative on the whole feasible interval, including negative responders.
        lower = 0.
        for usual, own, F, _ in persons:
            if own[1] != 0:
                raise ValueError("The saturating oracle needs a single active component")
            offset = F[0] * np.exp(-28 / tau[0]) - usual * (1 - np.exp(-(D + 28) / tau[0]))
            ends = offset + usual * W[0].sum() * np.array([.6, 1.3])
            lower += usual * own[0] * (1 / np.cosh(max(abs(ends)) / 15)**2 if own[0] > 0 else 1.)
        if lower < 0:
            raise ValueError("Monotonicity is unproven for this simulated population")
        slopes = W[0]
    else:
        slopes = np.mean([usual * own @ W for usual, own, _, _ in persons], axis=0)
    best = gain(oracle_plan(slopes))
    return pl.DataFrame(tests, schema=["who", "day", "y"], orient="row"), pl.DataFrame(load, schema=["who", "day", "x"], orient="row"), gain, best


def once(seed: int, c: dict) -> dict:
    a, b, gain, best = study(seed, c)
    form = lambda n: {"who": dict(type="category", role="subject", unit=None), "day": dict(type="date", role="time", unit=None), n: dict(type="number", role=None, unit=None)}     # noqa: E731
    ex = [models.Exposure(column="x", fades_from=10, fades_to=80)] + ([models.Exposure(column="x", fades_from=2, fades_to=9)] if c.get("two") else [])
    r = models.FitModel(sheet="", name="study", outcome="y", exposures=ex, seed=seed % 1000)
    previous = models.judge
    models.judge = lambda *_: dict(done=False, why="left out of this study")
    try:
        body, arrays = models.run((a, form("y")), (b, form("x")), r)
        panel = models.Panel((a, form("y")), (b, form("x")), r)
        out = search.search(models.Fitted(panel.cut(), ex, r.trend, r.drift, arrays), panel, body | dict(usable=True), search.SearchPlans(model="", phases=LENGTHS, limits=[LIMITS], accept_exploratory=True, no_short_tiredness=True))
    except models.Refusal as why:
        return dict(refused=str(why))
    finally:
        models.judge = previous
    got, (promised, low, high) = gain(np.array(out["plan"]["percent"]["x"]) / 100 - 1), out["gain"]
    if got > best + 1e-7:
        raise ValueError("The selected plan exceeds the independent feasible optimum")
    return dict(true=got, best=best, promised=promised, inside=bool(low <= got <= high), claimed=bool(low > 0 or high < 0), last_highest=bool(out["plan"]["percent"]["x"][-1] > 100))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path), p.add_argument("--repeats", type=int, default=30), p.add_argument("--part", type=int, default=0), p.add_argument("--parts", type=int, default=1), p.add_argument("--join", action="store_true")
    p.add_argument("--holdout", action="store_true", help="Use the disjoint 18,000,000 seed block")
    a = p.parse_args()
    start = 18_000_000 if a.holdout else 8_000_000
    piece = lambda i: a.out.with_suffix(f".part{i}.jsonl")      # noqa: E731
    if not a.join:
        with piece(a.part).open("w", encoding="utf-8") as f:
            for j in range(a.repeats):
                for n, (name, c) in enumerate(CASES.items()):
                    if (j * len(CASES) + n) % a.parts == a.part:
                        f.write(json.dumps(dict(case=name, seed=start + 1000 * n + j, **once(start + 1000 * n + j, c))) + "\n"), f.flush()
        return
    rows, cases = [json.loads(line) for i in range(a.parts) for line in piece(i).read_text("utf-8").splitlines()], []
    for n, (name, c) in enumerate(CASES.items()):
        g = [r for r in rows if r["case"] == name]
        if sorted(r["seed"] for r in g) != [start + 1000 * n + j for j in range(a.repeats)]:
            raise ValueError(f"Incomplete or duplicated study seeds for {name}")
        ok = [r for r in g if "refused" not in r]
        m = {k: float(np.mean([r[k] for r in ok])) for k in ("true", "best", "promised", "inside", "claimed", "last_highest")}
        good = m["inside"] >= .9 and (m["claimed"] <= .1 if not c["slow"] else m["promised"] - m["true"] <= .1 * m["best"] and m["true"] >= .8 * m["best"])
        cases.append(dict(case=name, settings=c, studies=len(g), refused=len(g) - len(ok), **{k: round(v, 3) for k, v in m.items()}, reached=None if not c["slow"] else round(m["true"] / m["best"], 3), qualified=bool(good)))
    a.out.write_text(json.dumps(dict(seed_start=start, rule=__doc__.split("Fixed before the first run. ")[1].split("Seeds start")[0].strip(), version=search.VERSION, model=models.VERSION, engines=engines.status(), cases=cases), indent=1, default=str) + "\n", "utf-8")
    for i in range(a.parts):
        piece(i).unlink()


if __name__ == "__main__":
    main()
