"""How often is the lab right when the truth is known? Run ``python -m dynamis_science.lab.qualify out.json``.

Each case simulates many athletes, calibrates them exactly as the product does and checks two things:
how often the training-signal gate opens, and how often scenario contrasts cover the true contrast.

``python -m dynamis_science.lab.qualify out.json 30 squads`` runs whole squads through the product instead, from
files to squad model, and adds: does pooling help, and is "likely to be highest" as reliable as it claims?
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta

import numpy as np

from . import pool, response, simulate
from .lab import Lab
from .response import LOAD_FREE, Refusal, Series, component, fit
from .synthetic import TAU, WAVE, generate_squad

SD, LEVEL, HORIZON = 1.1, 38.0, 42
CASES = {  # effect (fitness, fatigue) in cm per doubling of dose; tau in days; drift variance per day relative to noise variance
    "no effect": dict(effect=(0, 0)), "no effect, slow drift": dict(effect=(0, 0), drift=0.02),
    "no effect, fast drift": dict(effect=(0, 0), drift=0.1), "small effect": dict(effect=(3, -2.5)),
    "moderate effect": dict(effect=(6, -5)), "large effect": dict(effect=(9, -7.5)),
    "large effect, drift": dict(effect=(9, -7.5), drift=0.02), "large effect, weekly tests": dict(effect=(9, -7.5), every=7),
    "large effect, 16 weeks": dict(effect=(9, -7.5), weeks=16), "large effect, slower athlete": dict(effect=(9, -7.5), tau=(60, 14)),
    "large effect, faster athlete": dict(effect=(9, -7.5), tau=(25, 5)),
}


def athlete(rng, effect, tau=(38, 8), drift=0.0, every=4, weeks=30) -> Series:
    days = weeks * 7
    dose = np.zeros(days)
    for d in range(days):
        if d % 7 in (0, 2, 4) and rng.random() > 0.04:
            dose[d] = WAVE[(d // 7) % len(WAVE)] * rng.normal(1, 0.08)
    x = dose / dose[:28].mean() - 1
    F, G = component(x, np.array(tau, float)).T
    walk = np.cumsum(rng.normal(0, SD * np.sqrt(drift), days + 1))
    day = np.arange(3, days, every)
    return Series(x, day, LEVEL + effect[0] * F[day] + effect[1] * G[day] + walk[day] + rng.normal(0, SD, len(day)))


def one(job) -> dict:
    case, seed = job
    spec = CASES[case]
    series = athlete(np.random.default_rng([seed, 77]), **spec)
    gate = response.support(response.validate(series, ("fitness_fatigue", *LOAD_FREE), steps=1), "fitness_fatigue")
    draws = simulate.draw(fit(series), 2000, seed)
    week = simulate.even_week(7)
    plans = [simulate.block("Hold", week, HORIZON), simulate.block("Taper", week, HORIZON, taper_days=14, taper_cut=0.5),
             simulate.block("Build", week, HORIZON, volume=1.3)]
    paths = simulate.run(draws, plans, 1.0, seed)
    at = [component(np.r_[series.dose, np.array(p.dose) - 1], np.array(spec.get("tau", (38, 8)), float))[-1] @ spec["effect"] for p in plans]
    out = dict(case=case, seed=seed, supported=gate["supported"], coverage80=gate["coverage80"])
    for plan, value in zip(plans[1:], at[1:]):
        delta, truth = paths[plan.name][-1] - paths["Hold"][-1], value - at[0]
        q = np.quantile(delta, [0.025, 0.1, 0.9, 0.975])
        out[plan.name] = dict(truth=truth, mean=delta.mean(), in95=bool(q[0] <= truth <= q[3]), in80=bool(q[1] <= truth <= q[2]))
    return out


def study(athletes: int, workers: int) -> dict:
    jobs = [(c, s) for c in CASES for s in range(athletes)]
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(one, jobs, chunksize=4))
    out = {}
    for case in CASES:
        mine = [r for r in rows if r["case"] == case]
        passed = [r for r in mine if r["supported"]]
        cell = dict(gate_opens=np.mean([r["supported"] for r in mine]), forecast_coverage80=np.mean([r["coverage80"] for r in mine]))
        for name in ("Taper", "Build"):
            for label, group in (("all", mine), ("gate_open", passed)):
                if group:
                    get = lambda k: np.array([r[name][k] for r in group])  # noqa: E731
                    cell[f"{name}_{label}"] = dict(athletes=len(group), truth=get("truth").mean(), bias=(get("mean") - get("truth")).mean(),
                                                   coverage95=get("in95").mean(), coverage80=get("in80").mean())
        out[case] = json.loads(json.dumps(cell, default=float))
    return out


PLAYERS = {"Winger": (4, 70, 43.0), "Midfielder": (6, 72, 40.0), "Striker": (2, 79.5, 42.0)}
PLANS = (dict(name="Hold"), dict(name="Taper", plan=dict(taper_days=10, taper_cut=0.4)), dict(name="More", plan=dict(volume=1.2)))


def one_squad(job) -> dict:
    """One synthetic squad, files to answers, exactly as a user would run it. Truth is only read afterwards."""
    seed, responders = job
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        files = generate_squad(folder + "/source", seed, positions=PLAYERS, responders=responders)
        truth, lab = json.loads(files["truth"].read_text("utf-8"))["athletes"], Lab(folder + "/lab")
        dataset = lab.call("import_data", dict(name="s", origin="SYNTHETIC", **{k: str(files[k]) for k in ("exposures", "tests", "roster")}))["digest"]
        twins = [lab.call("calibrate", dict(dataset=dataset, athlete=a, metric="CMJ_HEIGHT", dose="session_rpe")) for a in sorted(truth)]
        ids = [t["digest"] for t in twins]
        joined = lab.call("pool", dict(twins=ids))
        use = [joined["digest"]] if joined["status"] == "SUPPORTED" else []
        now, days = date.fromisoformat(twins[0]["now"]), 14
        known = {}
        for t in twins:
            past, who = np.array(t["series"]["dose"]), truth[t["athlete"]]
            def at(ahead, **plan):
                dose = simulate.block("", t["usual_week"], ahead, now.weekday(), **plan).dose  # noqa: B023
                state = component(np.r_[past, dose] / t["habitual"] - 1, np.array(TAU))[-1]  # noqa: B023
                return who["level"]["CMJ_HEIGHT"] * (1 + float(state @ who["effect_share"]))  # noqa: B023
            known[t["athlete"]] = dict(hold=at(days), Taper=at(days, taper_days=10, taper_cut=0.4), More=at(days, volume=1.2), week=at(7),
                                       usual=float(np.mean(t["series"]["value"])), last=t["series"]["value"][-1], recent=float(np.mean(t["series"]["value"][-4:])),
                                       alone=t["status"] == "SUPPORTED", responds=who["responds"])
        contrasts, groups = [], []
        for label, pools in (("squad", use), ("alone", [])):
            try:
                out = lab.call("squad", dict(twins=ids, pools=pools, scenarios=PLANS, reference="Hold", on=str(now + timedelta(days)), accept_exploratory=True))
            except Refusal:
                continue
            for row in out["result"]["athletes"]:
                k = known[row["athlete"]]
                contrasts += [dict(model=label, plan=s["name"], responds=k["responds"], truth=k[s["name"]] - k["hold"], **s["difference"]) for s in row["scenarios"][1:]]
            if label == "squad":
                for s in out["result"]["groups"][0]["scenarios"][1:]:
                    inside = [known[r["athlete"]] for r in out["result"]["athletes"]]
                    groups.append(dict(plan=s["name"], truth=float(np.mean([100 * (k[s["name"]] - k["hold"]) / k["usual"] for k in inside])), **s["percent"]))
        ranks = []
        for scale in ("units", "own"):
            out = lab.call("rank", dict(twins=ids, pools=use, on=str(now + timedelta(7)), scale=scale, accept_exploratory=True))["outcomes"][0]["athletes"]
            names = [r["athlete"] for r in out]
            score = lambda key: np.array([known[a][key] / (known[a]["usual"] if scale == "own" else 1) for a in names])  # noqa: E731, B023
            real, chance = score("week"), np.array([r["chance_top"] for r in out])
            ranks.append(dict(scale=scale, chance=chance.tolist(), best=(np.arange(len(names)) == real.argmax()).tolist(), hits={
                rule: bool(pick.argmax() == real.argmax()) for rule, pick in (("model", chance), ("last test", score("last")), ("last four tests", score("recent")), ("all tests", score("usual")))},
                loss={rule: float(real.max() - real[pick.argmax()]) for rule, pick in (("model", chance), ("last test", score("last")), ("last four tests", score("recent")), ("all tests", score("usual")))}))
        under = []
        for margin in (1, 2, 5):   # "how many will be under their usual?" after two harder weeks, when there is something to find
            out = lab.call("rank", dict(twins=ids, pools=use, on=str(now + timedelta(days)), plan=PLANS[2], scale="own", margin=margin, accept_exploratory=True))["outcomes"][0]
            fell = [known[a["athlete"]]["More"] < known[a["athlete"]]["usual"] * (1 - margin / 100) for a in out["athletes"]]
            low, high = np.searchsorted(np.cumsum(out["below_count"]), (0.025, 0.975))
            under.append(dict(margin=margin, chance=[a["chance_below"] for a in out["athletes"]], fell=fell, count_inside=bool(low <= sum(fell) <= high)))
    return dict(seed=seed, responders=responders, under=under, squad_gate=joined["gate"]["supported"], alone=float(np.mean([k["alone"] for k in known.values()])),
                contrasts=contrasts, groups=groups, ranks=ranks)


def squads(count: int, workers: int) -> dict:
    with ProcessPoolExecutor(workers) as threads:
        rows = list(threads.map(one_squad, [(1000 + s, r) for r in (0.8, 0.0) for s in range(count)]))
    mixed, silent = [r for r in rows if r["responders"]], [r for r in rows if not r["responders"]]
    out = dict(squads=count, players=sum(p[0] for p in PLAYERS.values()),
               gate_opens=dict(responding_squads=np.mean([r["squad_gate"] for r in mixed]), silent_squads=np.mean([r["squad_gate"] for r in silent])),
               own_gate_opens=dict(responding_squads=np.mean([r["alone"] for r in mixed]), silent_squads=np.mean([r["alone"] for r in silent])))
    cell = lambda c: dict(count=len(c), truth=np.mean([x["truth"] for x in c]), bias=np.mean([x["mean"] - x["truth"] for x in c]),  # noqa: E731
                          rmse=np.sqrt(np.mean([(x["mean"] - x["truth"]) ** 2 for x in c])), coverage95=np.mean([x["low95"] <= x["truth"] <= x["high95"] for x in c]),
                          width95=np.mean([x["high95"] - x["low95"] for x in c]))
    every = [c for r in mixed if r["squad_gate"] for c in r["contrasts"]]
    out["contrasts"] = {f"{m}, {p}, {'responders' if k else 'non-responders'}": cell(c) for m in ("squad", "alone") for p in ("Taper", "More") for k in (True, False)
                        if (c := [x for x in every if x["model"] == m and x["plan"] == p and x["responds"] == k])}
    out["squad_average_percent"] = {p: cell([g for r in mixed if r["squad_gate"] for g in r["groups"] if g["plan"] == p]) for p in ("Taper", "More")}
    def reliability(chance, happened, edges):
        return [dict(stated=chance[b].mean(), happened=happened[b].mean(), count=int(b.sum())) for lo, hi in zip(edges, edges[1:]) if (b := (chance >= lo) & (chance < hi)).any()]

    for margin in (1, 2, 5):
        mine = [u for r in mixed for u in r["under"] if u["margin"] == margin]
        chance, fell = np.concatenate([u["chance"] for u in mine]), np.concatenate([u["fell"] for u in mine])
        out[f"more_than_{margin}_percent_under_usual"] = dict(reliability=reliability(chance, fell, [0, 0.05, 0.2, 0.5, 0.8, 1.01]), stated=chance.mean(), happened=fell.mean(),
                                                              brier=np.mean((chance - fell) ** 2), brier_same_for_all=np.mean((fell.mean() - fell) ** 2), count_interval95=np.mean([u["count_inside"] for u in mine]))
    for scale in ("units", "own"):
        mine = [k for r in mixed for k in r["ranks"] if k["scale"] == scale]
        chance, best = np.concatenate([k["chance"] for k in mine]), np.concatenate([k["best"] for k in mine])
        out[f"highest_{scale}"] = dict(
            reliability=reliability(chance, best, [0, 0.05, 0.15, 0.3, 0.5, 1.01]),
            brier=np.mean((chance - best) ** 2), brier_equal_chances=np.mean((1 / 12 - best) ** 2),
            picks_the_best={k: np.mean([m["hits"][k] for m in mine]) for k in mine[0]["hits"]}, loss_when_picking={k: np.mean([m["loss"][k] for m in mine]) for k in mine[0]["loss"]})
    return json.loads(json.dumps(out, default=float))


if __name__ == "__main__" and "squads" in sys.argv:
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    began = time.time()
    report = dict(model=response.VERSION, squad_model=pool.VERSION, simulator=simulate.VERSION, **squads(int(sys.argv[2]), min(3, os.cpu_count() or 1)), seconds=0)
    report["seconds"] = round(time.time() - began)
    with open(sys.argv[1], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps(report, indent=1))
elif __name__ == "__main__":
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    began = time.time()
    found = study(count, min(3, os.cpu_count() or 1))
    report = dict(model=response.VERSION, simulator=simulate.VERSION, athletes_per_case=count, noise_sd=SD, cases=CASES, results=found,
                  seconds=round(time.time() - began))
    with open(sys.argv[1], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    for case, cell in found.items():
        print(f"{case:32s} gate {cell['gate_opens']:.2f} cov80 {cell['forecast_coverage80']:.2f}", *(
            f"| {k} n{v['athletes']} truth {v['truth']:+.2f} bias {v['bias']:+.2f} c95 {v['coverage95']:.2f} c80 {v['coverage80']:.2f}"
            for k, v in cell.items() if isinstance(v, dict)))
