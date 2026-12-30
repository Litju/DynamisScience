"""Versioned Studio projections. Never add derived display values to frozen evidence."""
from math import isfinite
from typing import Literal, TypedDict


class Mark(TypedDict):
    name: str
    v: float
    low: float | None
    high: float | None
    day: float | None


class Figure(TypedDict):
    schema: Literal["estimates/1"]
    method: str
    kind: Literal["intervals", "trajectory"]
    estimand: str
    unit: str
    interval: str
    level: float | None
    items: list[Mark]


def finite(value):
    return type(value) in (float, int) and isfinite(value)


def estimates(lab, body: dict) -> Figure | None:
    """Only project known provider layouts. Unknown historical forms remain tabular."""
    method = body.get("method")
    run = body.get("request", {}).get("run", {})
    if body.get("withdrawn") or body.get("estimates_withheld") or run.get("method") != method or not body.get("tables"):
        return None
    table = body["tables"][0]
    column = run.get("outcome")
    index = 1
    expected = ["low 95%", "high 95%"]
    match method:
        case "compare":
            title, index, interval = "Mean difference", 3, "Comparison"
            if table["head"][:3] != ["Pair", "Persons, first", "Persons, second"]:
                return None
        case "adjust":
            title, index, interval = "Adjusted difference", 4, "HC3"
            if table["head"][4:5] != ["Held equal"]:
                return None
        case "resample":
            title, interval = "Mean difference", "Bootstrap-t"
            if table["head"][:2] != ["Comparison", "Difference"]:
                return None
        case "generalized":
            if run.get("family") not in ("yes or no", "count"):
                return None
            title = "Odds ratio" if run["family"] == "yes or no" else "Rate ratio"
            interval = "Person-clustered Mancl-DeRouen"
            if table["head"] != ["Effect", title, "Low 95%", "High 95%", "p"]:
                return None
        case "repeated_conditions":
            if len(body["tables"]) < 2:
                return None
            table = body["tables"][1]
            title, interval = "Condition difference", "Simultaneous"
            expected = ["low, simultaneous 95%", "high, simultaneous 95%"]
            if table["head"][:2] != ["Comparison", "Difference"]:
                return None
        case "paired_agreement":
            column = run.get("first_reading")
            title, index, interval = "Mean paired bias", 0, "Confidence"
            expected = ["low 95% ci", "high 95% ci"]
            if table["head"] != ["Bias", "Low 95% CI", "High 95% CI", "Lower limit", "Upper limit"]:
                return None
        case "synthesis":
            column = run.get("estimate")
            title, index, interval = "Combined estimate", 0, "Known heterogeneity normal"
            if table["head"] != ["Estimate", "SE", "Low 95%", "High 95%", "New true effect low", "High"]:
                return None
        case "random_effects":
            title, index, interval = "Average effect", 0, "Hartung-Knapp"
            column = run.get("estimate")
            if table["head"] != ["Estimate", "SE", "Low 95%", "High 95%", "p"]:
                return None
        case "growth":
            title, interval = "Shared population mean", "Pointwise approximate"
            table = body["tables"][-1]
            if table["head"] != ["Day", "Mean (k=6)", "Low", "High", "Mean (k=10)"]:
                return None
        case _:
            return None
    bounds = 2 if method in ("random_effects", "synthesis") else index + 1
    if method != "growth" and [h.lower() for h in table["head"][bounds:bounds + 2]] != expected:
        return None
    if not body.get("sheet"):
        return None
    fields = lab.store.get(body["sheet"], "sheet")["columns"]
    if column not in fields:
        return None
    items: list[Mark] = []
    for row in table["rows"]:
        if len(row) != len(table["head"]) or not finite(row[index]):
            return None
        day = row[0] if method == "growth" else None
        if method == "growth" and (not finite(day) or items and day <= items[-1]["day"]):
            return None
        low, high = row[bounds:bounds + 2]
        if not (finite(low) and finite(high) and low <= high):
            low = high = None
        items.append(dict(name=title if index == 0 or method == "growth" else str(row[0]),
                          v=row[index], low=low, high=high, day=day))
    if not items:
        return None
    # A partial envelope must not bridge gaps where the provider withheld bounds.
    complete = all(item["low"] is not None for item in items)
    if not complete:
        for item in items:
            item["low"] = item["high"] = None
    return dict(schema="estimates/1", method=method, estimand=title, unit="" if method == "generalized" else fields[column].get("unit") or "",
                kind="trajectory" if method == "growth" else "intervals", items=items,
                interval=interval if complete else "", level=.95 if complete else None)
