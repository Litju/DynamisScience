"""Everything the studio draws from: the current models of one dataset, named and counted for the page, and the record statistics."""
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from datetime import timedelta

import numpy as np

from .. import monitor, pool, session
from ..lab import CAPABILITIES, Lab
from ..response import Refusal

AHEAD = 42       # days of the availability question
RAMPS = [dict(name="Over 2 weeks", first=0.6, weeks=2), dict(name="Over 4 weeks", first=0.5, weeks=4), dict(name="Straight back", first=1, weeks=0)]


def build(lab: Lab, dataset: str, tick=lambda share: None, workers: int = 3) -> list[str]:
    """Model every athlete and outcome of a dataset, then the squad. Returns what could not be built, in words."""
    people = lab.roster(dataset)["athlete"].to_list()
    tests = lab.tables(dataset)[0]
    jobs = [(a, m) for m in sorted(tests["metric"].unique()) for a in people]
    ready = {measure: sum(r["ready"] for r in lab.call("check_data", dict(dataset=dataset, dose=measure))["rows"]) for measure in ("session_rpe", "volume_load")}
    dose = max(ready, key=ready.get)   # the load measure this dataset supports for more athletes
    refused, done, lock = [], [0], Lock()

    def one(job):
        def checkpoint(_):
            with lock:
                tick(.95 * done[0] / len(jobs))
        checkpoint(0)
        try:
            lab.call("calibrate", dict(dataset=dataset, athlete=job[0], metric=job[1], dose=dose), tick=checkpoint)
        except Refusal as error:   # one athlete without enough data must not stop the others
            refused.append(f"{job[0]}, {job[1]}: {error}")
        with lock:
            done[0] += 1
            tick(0.95 * done[0] / len(jobs))

    with ThreadPoolExecutor(workers) as threads:
        list(threads.map(one, jobs))
    s = session.Session(lab)
    s.open(dataset)
    for metric, twins in s.models.items():
        if len(twins) >= pool.MIN_ATHLETES:
            try:
                lab.call("pool", dict(twins=list(twins.values())), tick=lambda _: tick(.95))
            except Refusal as error:
                refused.append(f"Squad model of {metric}: {error}")
    return sorted(refused)


def _records(lab: Lab, s: session.Session, dose: str) -> dict:
    """The answers that come straight from the records. A question the data cannot support carries the reason instead."""
    d, now = s.dataset, s.now

    def ask(capability, **request):
        try:
            out = lab.preview(capability, CAPABILITIES[capability][0].model_validate(dict(dataset=d, **request)))   # looking at a page records nothing
            return out["result"] | dict(limits=[x["message"] for x in out["limits"]])
        except Refusal as error:
            return dict(refused=str(error))

    def matches(days):   # weekday numbers of the matches: Saturday, and Wednesday when there are two
        return [(now + timedelta(k)).isoformat() for k in range(1, AHEAD + 1) if (now + timedelta(k)).weekday() in days]

    seasons = [dict(name="One match a week", matches=matches((5,))), dict(name="Two matches a week", matches=matches((2, 5))),
               dict(name="Two a week, with prevention programme", matches=matches((2, 5)), programme=True)]
    out = dict(load=ask("load_check", dose=dose), after={m: ask("after_match", metric=m) for m in s.metrics}, change={m: ask("real_change", metric=m) for m in s.metrics},
               availability=ask("availability", on=(now + timedelta(AHEAD)).isoformat(), seasons=seasons, group_by=s.view.group_by))
    out["comeback"] = ask("return_plan", athlete=session._returning(s), dose=dose, match=(now + timedelta(28)).isoformat(), ramps=RAMPS)
    return out


def bundle(lab: Lab, dataset: str) -> dict | None:
    """The page's data, or None while the dataset has no models."""
    s = session.Session(lab)
    s.open(dataset)
    if not s.models:
        return None
    body, roster = s.body(dataset), {r["athlete"]: r for r in s.roster.to_dicts()}
    metrics = max((sorted(m) for m in ([k for k in s.models if set(s.models[k]) == set(other)] for other in s.models.values())), key=len)   # outcomes that cover the same athletes
    first = s.body(next(iter(s.models[metrics[0]].values())))
    out = dict(dataset=dataset[:10], name=body.get("name", "Squad"), origin=body.get("origin", ""), dose_name=first["dose"], models={}, squads={})
    days = 0
    for metric in metrics:
        twins, pooled = list(s.models[metric].values()), s.body(s.pools[metric]) if metric in s.pools else None
        members, stored, _ = lab.members(twins, s.use(metric))
        rows = []
        for m in members:
            t = stored[m.digest]
            rows.append(dict(athlete=m.athlete, digest=m.digest, basis=m.basis, usual=m.usual, gain=round(t["gate"]["gain"], 1), day=t["series"]["day"]))
            days = max(days, len(t["series"]["dose"]))
        out["models"][metric] = rows
        out["squads"][metric] = dict(digest=s.pools.get(metric), status=pooled["status"] if pooled else "UNSUPPORTED", gate=pooled["gate"] if pooled else dict(gain=0), unit=t["unit"] if "unit" in t else "")
    out["roster"] = [roster.get(m.athlete, dict(athlete=m.athlete)) for m in members]
    out["now"] = s.now.isoformat()
    diary = monitor.diary(lab.tables(dataset)[1], first["dose"])
    out["daily"] = {a: [None if np.isnan(v) else round(float(v)) for v in diary.load[i, -28:]] for i, a in enumerate(diary.athletes)}   # for the small load pictures
    out["records"] = _records(lab, s, first["dose"])
    out["counts"] = dict(athletes=len(members), days=days, tests=sum(len(r["day"]) for rows in out["models"].values() for r in rows), injuries=len(lab.injuries(dataset)))
    return out
