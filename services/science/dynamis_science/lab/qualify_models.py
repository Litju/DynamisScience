"""How often the Model Lab is right when the truth is known, including truths its assumptions do not fit.

    python -m dynamis_science.lab.qualify_models docs/lab/qualification-models.json --repeats 40 --part 0 --parts 3

The rule was fixed before the first run: a claim is qualified when its 95% intervals hold the truth in at least 90% of studies,
and when an effect that is not there is claimed in at most 10%. Seeds start at 7,000,000 and were not used while building.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from . import engines, models

BASE = dict(persons=16, tests=12, days=180, effect=.12, spread=.04, fade=25., noise=.9, drift=0., bend=False, tails=False, jump=False, serial=False, chosen=False)
CASES = {"as assumed": {}, "no effect": dict(effect=0., spread=0.), "no effect, drifting": dict(effect=0., spread=0., drift=.8), "drifting": dict(drift=.8), "8 persons, 8 tests": dict(persons=8, tests=8), "very different persons": dict(spread=.12),
         "effect levels off": dict(bend=True), "heavy-tailed tests": dict(tails=True), "sudden shift for everybody": dict(jump=True), "slow fading (50 days)": dict(fade=50.), "training follows form": dict(effect=0., spread=0., drift=1.2, chosen=True)}


def claims(c: dict) -> dict:
    """The rule for each claim by itself. The first run judged only the effect on the group, which made a case look better than its other claims."""
    out = {k: c[k] >= .9 for k in ("plan_group", "plan_person", "fading_time", "test_scatter", "later_tests_in_95") if c[k] is not None}
    return out | (dict(absent_effect=c["effect_claimed"] <= .1) if c["fading_time"] is None else {})


def study(seed: int, c: dict) -> tuple[pl.DataFrame, pl.DataFrame, np.ndarray]:
    """(tests, exposure, true effect of a 42-day plan at 120% on each person)."""
    rng, k = np.random.default_rng(seed), np.expm1(1 / c["fade"])
    tests, load, truth, D = [], [], [], c["days"]
    for i in range(c["persons"]):
        form = np.cumsum(rng.normal(0, c["drift"] / np.sqrt(28), D))
        x = rng.gamma(2, 20, D) * (1 + .6 * np.sin(np.arange(D) / 20 + rng.uniform(0, 6))) * (rng.random(D) < .7)
        if c["chosen"]:       # good days invite more training: a link without an effect
            x *= np.exp(.35 * form / max(form.std(), 1e-9))
        usual, F, dev = x.mean(), 0., np.zeros(D)
        for d in range(D):
            dev[d] = F - usual * (1 - np.exp(-d / c["fade"]))
            F = (F + x[d] * k) * np.exp(-1 / c["fade"])
        own, level = rng.normal(c["effect"], c["spread"]), rng.normal(55, 5)
        answer = (lambda v: own * 15 * np.tanh(v / 15)) if c["bend"] else (lambda v: own * v)       # noqa: B023
        after = lambda share: F * np.exp(-42 / c["fade"]) + share * usual * sum(k * np.exp(-(43 - d) / c["fade"]) for d in range(1, 43)) - usual * (1 - np.exp(-(D + 42) / c["fade"]))      # noqa: B023,E731
        truth.append(answer(after(1.2)) - answer(after(1.)))
        for d in np.sort(rng.choice(np.arange(4, D), c["tests"], False)):
            e = rng.standard_t(3) / np.sqrt(3) if c["tails"] else rng.normal()
            tests.append((f"P{i:02}", date(2026, 1, 1) + timedelta(int(d)), level + answer(dev[d]) + form[d] + (2. if c["jump"] and d > .6 * D else 0) + c["noise"] * e))
        load += [(f"P{i:02}", date(2026, 1, 1) + timedelta(d), float(x[d])) for d in range(D)]
    return pl.DataFrame(tests, schema=["who", "day", "y"], orient="row"), pl.DataFrame(load, schema=["who", "day", "x"], orient="row"), np.array(truth)


JUDGE = models.judge


def personal_coverage(tables: list[dict], truth: np.ndarray) -> float:
    """Match the frozen plan to each simulated subject independently of presentation order."""
    [table] = [t for t in tables if t["head"][:2] == ["Person", "Plan"]]
    low, high = (table["head"].index(h) for h in ("Low 95%", "High 95%"))
    expected = {f"P{i:02}": value for i, value in enumerate(truth)}
    rows = [r for r in table["rows"] if r[1] == "b"]
    if len(rows) != len(expected) or {r[0] for r in rows} != set(expected):
        raise ValueError("Expected exactly one contrast per simulated person")
    return float(np.mean([r[low] <= expected[r[0]] <= r[high] for r in rows]))


def once(seed: int, c: dict, judged: bool = True) -> dict:
    models.judge = JUDGE if judged else lambda *_: dict(done=False, why="left out of this study")      # judging takes four fits; the first ten studies of a case have it
    a, b, truth = study(seed, c)
    form = lambda n: {"who": dict(type="category", role="subject", unit=None), "day": dict(type="date", role="time", unit=None), n: dict(type="number", role=None, unit=None)}     # noqa: E731
    r = models.FitModel(sheet="", name="study", outcome="y", exposures=[models.Exposure(column="x", fades_from=5, fades_to=80)], seed=seed % 1000)
    try:
        body, arrays = models.run((a, form("y")), (b, form("x")), r)
    except models.Refusal as why:
        return dict(refused=str(why))
    finally:
        models.judge = JUDGE
    panel = models.Panel((a, form("y")), (b, form("x")), r)
    f = models.Fitted(panel.cut(), r.exposures, r.trend, r.drift, arrays)
    plan = lambda n, p: models.ModelPlan(name=n, phases=[models.Phase(days=42, percent=p)])      # noqa: E731
    out = models.project(f, panel, body | dict(usable=True), models.ProjectModel(model="", days=42, accept_exploratory=True, plans=[plan("a", 100), plan("b", 120)]))
    group, est = out["tables"][0]["rows"][0], {q[0]: q[1:] for q in body["tables"][0]["rows"]}
    effect, noise, e = est["x, 10% above usual for a long time"], est["Scatter of one test (SD)"], body["evaluation"]
    return dict(group=group[2] <= truth.mean() <= group[3], bias=group[1] - truth.mean(), width=group[3] - group[2], persons=personal_coverage(out["tables"], truth), claimed=effect[1] > 0 or effect[2] < 0,
                fade=est["x, fading time in days"][1] <= c["fade"] <= est["x, fading time in days"][2], noise=noise[1] <= c["noise"] <= noise[2], later=body["tables"][1]["rows"][0][5] / 100 if judged and e["done"] else None, verdict=e.get("verdict"))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path), p.add_argument("--repeats", type=int, default=40), p.add_argument("--part", type=int, default=0), p.add_argument("--parts", type=int, default=1), p.add_argument("--join", action="store_true")
    a = p.parse_args()
    piece = lambda i: a.out.with_suffix(f".part{i}.jsonl")      # noqa: E731
    if not a.join:
        with piece(a.part).open("w", encoding="utf-8") as f:
            for j in range(a.repeats):
                for n, (name, change) in enumerate(CASES.items()):
                    if (j * len(CASES) + n) % a.parts == a.part:
                        began = time.perf_counter()
                        f.write(json.dumps(dict(case=name, seed=7_000_000 + 1000 * n + j, **once(7_000_000 + 1000 * n + j, BASE | change, j < 10), seconds=round(time.perf_counter() - began, 2)), default=lambda v: v.item()) + "\n"), f.flush()
        return
    rows = [json.loads(line) for i in range(a.parts) for line in piece(i).read_text("utf-8").splitlines()]
    cases = []
    for name, change in CASES.items():
        g = [r for r in rows if r["case"] == name]
        ok = [r for r in g if "refused" not in r]
        rate = lambda k: round(float(np.mean([r[k] for r in ok if r[k] is not None])), 3)      # noqa: E731,B023
        null, said = (BASE | change)["effect"] == 0, rate("claimed")
        cases.append(dict(case=name, settings=change, studies=len(g), refused=len(g) - len(ok), plan_group=rate("group"), plan_person=rate("persons"), bias=rate("bias"), width=rate("width"), effect_claimed=said, fading_time=None if null else rate("fade"), test_scatter=rate("noise"),
                          later_tests_in_95=rate("later"), verdicts={v: sum(r["verdict"] == v for r in ok) for v in ("better", "no clear difference", "worse")}))
        cases[-1]["qualified"] = claims(cases[-1])
    a.out.write_text(json.dumps(dict(rule="95% intervals hold the truth in at least 90% of studies; an absent effect is claimed in at most 10%. Fixed before the first run.", question="Group and personal effect of 42 days at 120% of usual exposure", version=models.VERSION, base=BASE,
                                     engines=engines.status(), median_seconds=float(np.median([r["seconds"] for r in rows])), cases=cases), indent=1, default=str) + "\n", "utf-8")
    for i in range(a.parts):
        piece(i).unlink()


if __name__ == "__main__":
    main()
