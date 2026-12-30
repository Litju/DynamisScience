"""How often the model of several outcomes and groups is right when the truth is known, including truths it does not assume.

    python -m dynamis_science.lab.qualify_joint docs/lab/qualification-joint.json --repeats 40 --part 0 --parts 3
    python -m dynamis_science.lab.qualify_joint docs/lab/qualification-joint.json --join 3

The rule was fixed before the first run: a claim is qualified when its 95% intervals hold the truth in at least 90% of studies, and
when a difference or a link that is not there is claimed in at most 10%. How often a real difference is found is reported, not judged.
Seeds start at 9,000,000 and were not used while building.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from . import analyse, engines, joint
from .lab import environment

# effects are per unit of the fading average; usual exposure is about 28 a day
BASE = dict(groups=(12, 12), tests=10, days=150, gap=0., weight=0., linked=.6, fade=25., missing=.0, tails=False, confounded=False, chosen_missing=False, drift=0.)
CASES = {
    "groups alike": {}, "groups differ": dict(gap=.08), "groups of 8": dict(groups=(8, 8), gap=.08), "groups of 8, alike": dict(groups=(8, 8)), "four groups, one differs": dict(groups=(10, 10, 10, 10), gap=.08),
    "outcomes not linked": dict(linked=0.), "a third of one outcome missing": dict(gap=.08, missing=.33), "low values go missing": dict(gap=.08, chosen_missing=True), "heavy-tailed tests": dict(gap=.08, tails=True),
    "drifting, alike": dict(drift=.8), "role stands for the amount": dict(confounded=True), "weight changes it": dict(weight=.05)}


def study(seed: int, c: dict) -> tuple[pl.DataFrame, dict]:
    """(one sheet with tests and daily amounts, truth). Two outcomes; the second falls when the first rises. A gap belongs to the last group only."""
    rng, rows, D, k = np.random.default_rng(seed), [], c["days"], np.expm1(1 / c["fade"])
    group = np.repeat(np.arange(len(c["groups"])), c["groups"])
    L = np.linalg.cholesky([[1, -c["linked"]], [-c["linked"], 1]])
    size, base, noise = np.array([5., .25]), np.array([.12, -.004]), np.array([.9, .03])       # own levels, response, scatter
    usuals, last = [], len(c["groups"]) - 1
    for i, g in enumerate(group):
        much = 1.6 if c["confounded"] and g == last else 1.
        x = much * rng.gamma(2, 20, D) * (1 + .6 * np.sin(np.arange(D) / 20 + rng.uniform(0, 6))) * (rng.random(D) < .7)
        usual, F, dev = x.mean(), 0., np.zeros(D)
        for d in range(D):
            dev[d] = F - usual * (1 - np.exp(-d / c["fade"]))
            F = (F + x[d] * k) * np.exp(-1 / c["fade"])
        usuals.append(usual)
        z, weight = rng.normal(), 75.
        weight += 8 * z
        own = base * (1 + (c["gap"] / .12) * (g == last) + (c["weight"] / .12) * z) + np.array([.035, .0012]) * (L @ rng.normal(size=2))
        level, form = np.array([40., 4.5]) + size * (L @ rng.normal(size=2)), np.cumsum(rng.normal(0, c["drift"] / np.sqrt(28), (D, 2)), 0) * noise / .9
        who, days = f"P{i:02}", set(np.sort(rng.choice(np.arange(4, D), c["tests"], False)))
        for d in range(D):
            y = [None, None]
            if d in days:
                # what does not fit the response: when groups train more, the response levels off, and that is not the role
                answer = own * (dev[d] if not c["confounded"] else 25 * np.tanh(dev[d] / 25))
                e = L @ (rng.standard_t(3, 2) / np.sqrt(3) if c["tails"] else rng.normal(size=2))
                y = list(level + answer + form[d] + noise * e)
                if rng.random() < c["missing"] or c["chosen_missing"] and y[1] > level[1] + .02:       # slow sprints are not written down
                    y[1] = None
            rows.append((who, date(2026, 1, 1) + timedelta(d), f"R{g}", weight, float(x[d]), *y))
    frame = pl.DataFrame(rows, schema=["who", "day", "role", "weight", "x", "jump", "sprint"], orient="row")
    s = .1 * np.mean(usuals)
    return frame, dict(response=[[float(s * b * (1 + (c["gap"] / .12) * (g == last))) for g in range(last + 1)] for b in base], weight=[float(s * b * c["weight"] / .12) for b in base], linked=-c["linked"])


KINDS = {"who": dict(type="category", role="subject", unit=None), "day": dict(type="date", role="time", unit=None), "role": dict(type="category", role=None, unit=None), "weight": dict(type="number", role=None, unit="kg"),
         "x": dict(type="number", role=None, unit="min"), "jump": dict(type="number", role=None, unit="cm"), "sprint": dict(type="number", role=None, unit="s")}
JUDGE = joint._judge


def once(seed: int, c: dict, judged: bool = True) -> dict:
    joint._judge = JUDGE if judged else lambda *_: dict(done=False, why="left out of this study")       # judging takes most of the time; the first five studies of a case have it
    frame, truth = study(seed, c)
    number = c["weight"] > 0
    ask = dict(method="respond", outcomes=["jump", "sprint"], exposures=["x"], moderators=["weight" if number else "role"], fades_from=5, fades_to=80, seed=seed % 1000 + 1)
    try:
        out = analyse.run(frame, KINDS, analyse.Analyse(sheet="x", run=ask).run)
    except joint.Refusal as why:
        return dict(seed=seed, refused=str(why))
    T = {t["title"]: t["rows"] for t in out["tables"]}
    inside, claimed, real = [], [], []
    first, gaps = T["Response to 10% more for a long time"], T["Differences in response"]
    if number:
        for q, base, w in zip(gaps, (.12, -.004), truth["weight"]):
            sd = np.std(frame.group_by("who").first().sort("who")["weight"].to_numpy()) / 8       # the row is per SD in this sample
            inside.append(q[4] <= w * sd <= q[5]), claimed.append(q[4] > 0 or q[5] < 0), real.append(True)
        response = []
    else:
        at = {"jump (cm)": 0, "sprint (s)": 1}
        response = [bool(q[5] <= truth["response"][at[q[0]]][int(q[2][-1])] <= q[6]) for q in first]
        for q in gaps:
            h, g = (int(x[-1]) for x in q[2].split(": ")[1].split(" against "))
            v = truth["response"][at[q[0]]][h] - truth["response"][at[q[0]]][g]
            inside.append(q[4] <= v <= q[5]), claimed.append(q[4] > 0 or q[5] < 0), real.append(v != 0)
    links = {q[1][:10]: q for q in T.get("What moves together (correlation, −1 to 1)", [])}
    link = lambda key: [bool(links[key][4] <= truth["linked"] <= links[key][5]), bool(links[key][4] > 0 or links[key][5] < 0)] if key in links else None       # noqa: E731
    e = out["evaluation"]
    return dict(seed=seed, response=response, inside=[bool(x) for x in inside], claimed=[bool(x) for x in claimed], real=[bool(x) for x in real], levels=link("Own levels"), own=link("Own respon"), scatter=link("Scatter of"),
                later=dict(against=e["against"], inside95=next(t for t in out["tables"] if t["title"].startswith("Forecasts"))["rows"][0][4]) if e["done"] else None, warned=any("also differ in their usual" in c for c in out["cautions"]),
                seconds=out["worker"]["measured"]["seconds"], rhat=out["checks"][0]["rows"][0][0])


def summary(runs: list[dict], c: dict) -> dict:
    ok = [r for r in runs if "refused" not in r]
    share = lambda v: float(np.mean(v)) if len(v) else None       # noqa: E731
    flat = lambda key: [x for r in ok for x in r[key]]       # noqa: E731
    real, claimed, truly = np.array(flat("real")), np.array(flat("claimed")), [r for r in ok if r["later"]]
    against = {k: {v: sum(r["later"]["against"][k]["verdict"] == v for r in truly) for v in ("better", "no clear difference", "worse")} for k in (truly[0]["later"]["against"] if truly else {})}
    out = dict(studies=len(runs), refused=len(runs) - len(ok), response_of_a_group=share(flat("response")), difference=share(flat("inside")), absent_difference_claimed=share(claimed[~real]) if len(real) else None,
               any_absent_difference_claimed=share([any(q and not t for q, t in zip(r["claimed"], r["real"])) for r in ok]) if len(real) and (~real).any() else None, real_difference_found=share(claimed[real]) if len(real) else None,
               link_of_levels=share([r["levels"][0] for r in ok if r["levels"]]), link_of_responses=share([r["own"][0] for r in ok if r["own"]]), link_of_scatter=share([r["scatter"][0] for r in ok if r["scatter"]]),
               absent_link_claimed=share([r[k][1] for r in ok for k in ("levels", "own", "scatter") if r[k]]) if c["linked"] == 0 else None, later_tests_in_95=share([r["later"]["inside95"] / 100 for r in truly]), judged=len(truly), against=against,
               warned_of_the_amount=share([r["warned"] for r in ok]))
    return out | dict(qualified=claims(out))


def claims(q: dict) -> dict:
    out = {k: q[k] >= .9 for k in ("response_of_a_group", "difference", "link_of_levels", "link_of_responses", "link_of_scatter", "later_tests_in_95") if q[k] is not None}
    return out | {k: q[k] <= .1 for k in ("any_absent_difference_claimed", "absent_link_claimed") if q[k] is not None}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path), p.add_argument("--repeats", type=int, default=40), p.add_argument("--part", type=int, default=0), p.add_argument("--parts", type=int, default=1), p.add_argument("--join", type=int)
    a = p.parse_args()
    piece = lambda i: a.path.with_suffix(f".part{i}.json")       # noqa: E731
    if a.join:
        runs, sources = {}, [json.loads(piece(i).read_text("utf-8"))["source"] for i in range(a.join)]
        if any(s != sources[0] for s in sources):
            raise SystemExit("The parts were made by different code.")
        for i in range(a.join):
            for k, v in json.loads(piece(i).read_text("utf-8"))["runs"].items():
                runs.setdefault(k, []).extend(v)
        cases = {k: summary(sorted(v, key=lambda r: r["seed"]), BASE | CASES[k]) for k, v in runs.items()}
        a.path.write_text(json.dumps(dict(rule=__doc__.split("\n\n")[2].replace("\n", " ").strip(), version=joint.VERSION, source=sources[0], engines=engines.status(), base=BASE, cases={k: CASES[k] | v for k, v in cases.items()}, runs=runs), indent=1, default=str) + "\n", "utf-8")
        return
    source = environment()       # the exact code of this run
    done = json.loads(piece(a.part).read_text("utf-8"))["runs"] if piece(a.part).exists() else {}
    for n in range(a.repeats):       # one of each case before the next, so that a stopped run is still balanced
        for j, (name, change) in enumerate(CASES.items()):
            seed = 9_000_000 + 10_000 * j + n
            if (j * a.repeats + n) % a.parts != a.part or any(r["seed"] == seed for r in done.get(name, [])):
                continue
            t = time.perf_counter()
            done.setdefault(name, []).append(once(seed, BASE | change, judged=n < 5))
            piece(a.part).write_text(json.dumps(dict(source=source, runs=done), default=str), "utf-8")
            print(name, seed, f"{time.perf_counter() - t:.0f} s", done[name][-1].get("refused", ""), flush=True)


if __name__ == "__main__":
    main()
