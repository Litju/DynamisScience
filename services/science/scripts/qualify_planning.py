"""Registered study of the planning methods. See docs/lab/planning-protocol.md."""
import sys
from itertools import product

import numpy as np
import polars as pl

from dynamis_science.lab import analyse, planning
from dynamis_science.lab.response import Refusal
from scripts import qualify_inference

FIRST = dict(develop=2900000, confirm=3000000)
N, CAT = dict(type="number", role=None, unit="N"), dict(type="category", role=None, unit=None)


def ask(frame, **run):
    special = dict(who=CAT | dict(role="subject"), day=dict(type="integer", role="time", unit="day"), session=CAT, world=CAT)
    return analyse.run(frame, {c: special.get(c, N) for c in frame.columns}, analyse.Analyse(sheet="s", run=run).run)


def options(rng, people=2, days=3, worlds=20, kinds=("easy", "hard")):
    rows = []
    for p, d, k in product(range(people), range(days), kinds):
        base = rng.normal(1 + (k == "hard"), 1)
        rows += [(f"P{p}", d, k, f"w{w:03d}", base + rng.normal(0, 1 + 2 * (k == "hard")), 1. + 2 * (k == "hard")) for w in range(worlds)]
    return pl.DataFrame(rows, schema=["who", "day", "session", "world", "gain", "load"], orient="row")


PLAN = dict(method="timetable", session="session", scenario="world", gain="gain", load="load", gains_come_from_a_supported_model=True)


def brute(G, opts, r):
    """Best goal over every possible plan, with the rules written out again in plain words."""
    best, count = None, 0
    for bits in product((0, 1), repeat=len(opts)):
        own = {}
        for b, (p, d, k, q) in zip(bits, opts):
            if b:
                own.setdefault(p, []).append((d, k, q))
        people = {o[0] for o in opts}
        ok = True
        for p in people:
            mine = sorted(own.get(p, []))
            days = [d for d, *_ in mine]
            hard = [d for d, k, _ in mine if k in r.hard_sessions]
            ok &= len(set(days)) == len(days) and r.fewest_per_person <= len(mine) <= r.most_per_person
            ok &= not set(days).intersection(r.closed_days)
            if r.complete_rest_after_hard:
                ok &= all(not 0 < d-h <= r.rest_days_after_hard for d in days for h in hard)
            ok &= all(b - a > r.rest_days_after_hard for a, b in zip(hard, hard[1:]))
            ok &= not r.load_limit or sum(q for *_, q in mine) <= r.load_limit + 1e-9
            ok &= all(any(k == need for _, k, _ in mine) for need in r.everyone_needs)
            if r.apart:
                ok &= not any(abs(d - e) <= 1 and {k, m} == set(r.apart) for d, k, _ in mine for e, m, _ in mine)
        if r.shared_places_per_day:
            calendar = [d for part in own.values() for d, _, _ in part]
            ok &= all(calendar.count(d) <= r.shared_places_per_day for d in calendar)
        if r.places_per_day:
            used = [(d, k) for part in own.values() for d, k, _ in part]
            ok &= all(used.count(u) <= r.places_per_day for u in used)
        if not ok:
            continue
        count += 1
        total = np.sort(G @ np.array(bits, float))
        k = r.bad_share * len(total)
        whole = int(k + 1e-9)
        bad = (total[:whole].sum() + (k - whole) * total[min(whole, len(total) - 1)]) / k
        goal = (1 - r.caution) * total.mean() + r.caution * bad
        best = goal if best is None else max(best, goal)
    return best, count


def exact(rng):
    """The solver against every possible plan, on random rules."""
    opts = [(f"P{p}", d, k, float(rng.integers(1, 4))) for p in range(2) for d in range(3) for k in ("easy", "hard")]
    G = rng.normal(.5, 2, (10, len(opts)))
    r = planning.Timetable(**PLAN | dict(caution=float(rng.random()), bad_share=float(rng.choice([.1, .25, .3])), fewest_per_person=int(rng.integers(0, 3)), most_per_person=int(rng.integers(1, 4)),
                           hard_sessions=["hard"] if rng.random() < .7 else [], rest_days_after_hard=int(rng.integers(0, 3)), apart=["easy", "hard"] if rng.random() < .3 else [],
                           everyone_needs=["hard"] if rng.random() < .4 else [], places_per_day=1 if rng.random() < .4 else None, load_limit=float(rng.integers(2, 8)) if rng.random() < .5 else None))
    want, count = brute(G, opts, r)
    found = planning.solve(G, planning.rules(opts, r)[0], r)
    if want is None:
        return dict(agrees=found is None)
    total = G @ found[0]
    return dict(agrees=bool(abs((1 - r.caution) * total.mean() + r.caution * planning.tail(total, r.bad_share) - want) < 1e-6 and planning.kept(found[0], planning.rules(opts, r)[0])))


def fidelity(rng):
    """Curved truth: the straight correction is wrong in shape but must stay honest for the average."""
    z = rng.normal(size=400)
    cheap, accurate = z + .3 * z ** 2, 1 + .8 * z + .5 * z ** 2 + rng.normal(0, .3, 400)
    frame = pl.DataFrame(dict(z=z, cheap=cheap, accurate=np.where(np.arange(400) < 40, accurate, np.nan))).with_columns(pl.col("accurate").fill_nan(None))
    row = ask(frame, method="multifidelity", cheap="cheap", accurate="accurate", inputs=["z"], independent_runs=True)["tables"][0]["rows"][0]
    return dict(average=bool(row[2] <= 1.5 <= row[3]))


def moving_together(rng):
    """Two inputs with correlation 0.6 and one apart. True shares follow from the closed form for three inputs."""
    C = np.array([[1, .6, 0], [.6, 1, 0], [0, 0, 1.]])
    X = rng.multivariate_normal(np.zeros(3), C, 300)
    y = X @ [1, .5, 1] + rng.normal(size=300)
    rows = {q[0]: q for q in ask(pl.DataFrame(dict(y=y, a=X[:, 0], b=X[:, 1], c=X[:, 2])), method="input_shares", outcome="y", inputs=["a", "b", "c"], seed=1)["tables"][0]["rows"]}
    v = np.array([1, .5, 1]) @ C @ [1, .5, 1] + 1
    ra, rb, rab = 1.3 ** 2 / v, 1.1 ** 2 / v, (v - 2) / v
    truth = dict(a=(ra + rab - rb) / 2, b=(rb + rab - ra) / 2, c=1 / v)
    return {k: bool(rows[k][2] <= 100 * t <= rows[k][3]) for k, t in truth.items()}


def knowing(rng):
    """Two options, normal gain difference. The worth of each quantity is known exactly."""
    q, z = rng.normal(size=1000), rng.normal(size=1000)
    diff = .3 + q + .5 * z
    rows = {k[0]: k for k in ask(pl.DataFrame(dict(stay=np.zeros(1000), go=diff, q=q, z=z)), method="information_value", options=["stay", "go"], quantities=["q", "z"])["tables"][0]["rows"]}

    def truth(sd):
        from scipy.stats import norm
        return .3 * norm.cdf(.3 / sd) + sd * norm.pdf(.3 / sd) - .3
    return dict(everything=bool(rows["Everything"][2] <= truth(np.sqrt(1.25)) <= rows["Everything"][3]), q=bool(rows["q"][2] <= truth(1.) <= rows["q"][3]))


MECHANISMS = dict(exact=exact, fidelity=fidelity, moving_together=moving_together, knowing=knowing)

if __name__ == "__main__":
    qualify_inference.MECHANISMS, qualify_inference.FIRST = MECHANISMS, FIRST
    qualify_inference.main(sys.argv[1:])
