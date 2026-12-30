"""Read-only conduct detail for frozen experiment analyses."""
from datetime import datetime

import polars as pl

from ..sheets import role
from ..response import Refusal


def inspect_conduct(lab, body):
    """Leave archived analyses readable if their inputs cannot be joined exactly."""
    if body.get("withdrawn") or body.get("estimates_withheld"):
        return None
    try:
        r = body["request"]
        if body["sheet"] != r["sheet"] or body["experiment"] != r["experiment"]:
            return None
        plan = lab.store.get(r["experiment"], "register_experiment")
        frame, columns = lab.sheet(r["sheet"])
        return _detail(plan, frame, columns, body)
    except (Refusal, KeyError, TypeError, ValueError, IndexError, StopIteration, OSError, pl.exceptions.PolarsError):
        return None


def _detail(plan, frame, columns, body):
    q, r = plan["request"], body["request"]
    registration = datetime.fromisoformat(body["registered"]).date()
    who, when = role(columns, "subject"), role(columns, "time")
    if not who or (q["design"] != "groups" and not r.get("session")):
        return None
    dates = q.get("measurement_dates") or []
    if when and columns[when]["type"] not in ("date", "datetime"):
        when = None
    assignments = plan["tables"][0]["rows"]
    keys = {(p, n) for p, n, *_ in assignments}
    if len(keys) != len(assignments) or len(keys) > 60000:
        return None
    fields = [r.get("received")]
    if q.get("second"):
        fields.append(r.get("received_second"))
    actual = {}
    needed = [who, when, r["outcome"], r.get("session"), *fields]
    for row in frame.select(list(dict.fromkeys(k for k in needed if k))).iter_rows(named=True):
        session = row[r["session"]] if r.get("session") else 1
        key = (str(row[who]), session)
        if row[who] is None or key not in keys:
            continue
        if key in actual:
            return None
        stamp = row[when] if when else None
        if isinstance(stamp, datetime):
            stamp = stamp.date()
        received = [str(row[k]) if k and row[k] is not None else None for k in fields]
        actual[key] = (stamp, received, row[r["outcome"]] is not None)
    missing = switched = early = flagged = 0
    details = []
    previous = {}
    for person, session, *planned in sorted(assignments):
        stamp, received, measured = actual.get((person, session), (None, [None]*len(fields), False))
        reasons = []
        if not measured:
            missing += 1
            reasons.append("Outcome missing")
        if None in received:
            reasons.append("Allocation incomplete")
        if any(got is not None and got != expected for got, expected in zip(received, planned, strict=True)):
            switched += int(measured)
            reasons.append("Condition differs")
        if stamp is None:
            reasons.append("Date missing")
        else:
            if stamp < registration:
                early += 1
                reasons.append("Before registration")
            if stamp == registration:
                reasons.append("Order on registration day unknown")
            if dates and stamp.isoformat() != str(dates[session-1]):
                reasons.append("Date differs")
            last = previous.get(person)
            if last and (stamp-last).days < max(1, q.get("washout_days") or 0):
                reasons.append("Minimum gap violated")
        previous[person] = stamp
        if reasons:
            flagged += 1
            if flagged <= 200:
                details.append(dict(person=person, session=session, planned=planned, received=received,
                                    date=stamp.isoformat() if stamp else None, reasons=reasons))
    extra = frame.height-len(actual)
    saved = next(t for t in body["tables"] if t["title"] == "Kept to the registration?")
    if saved["rows"] != [[len(keys), missing, switched, early, extra]]:
        return None
    return dict(schema="conduct-detail/1", experiment=r["experiment"], sheet=r["sheet"],
                flagged=flagged, extra=extra, sessions=details)
