"""Typed read projections. Historical layouts without a matching contract stay tabular."""
from datetime import datetime

from .estimates import finite


def projections(lab, body):
    run = body.get("request", {}).get("run", {})
    method = body.get("method")
    if (method not in {"describe", "trend"} or run.get("method") != method
            or body.get("withdrawn") or body.get("estimates_withheld")):
        return {}
    try:
        fields = lab.store.get(body["sheet"], "sheet")["columns"]
        tables = body["tables"]
        if method == "describe":
            return description(run, fields, tables[0])
        return levels(run, fields, tables, body["figure"])
    except (KeyError, ValueError, IndexError, TypeError, OverflowError):
        return {}


def label(fields, key):
    unit = fields[key].get("unit")
    return f"{key} ({unit})" if unit else key


def description(run, fields, table):
    by = run.get("by")
    columns = run["columns"]
    expected = ["Measurement", *([by] if by else []), "Rows", "Missing", "Persons", "Mean", "SD",
                "Median", "Quarter 1", "Quarter 3", "Lowest", "Highest", "Mean of persons, low 95%", "high 95%"]
    rows = table["rows"]
    if table["head"] != expected or not columns or not rows or len(rows) % len(columns):
        return {}
    n = len(rows) // len(columns)
    if not by and n != 1:
        return {}
    items = []
    for i, column in enumerate(columns):
        groups = []
        for row in rows[i*n:(i+1)*n]:
            if len(row) != len(expected) or row[0] != label(fields, column):
                return {}
            count, missing, persons, mean, sd, _, _, _, low, high, a, b = row[2 if by else 1:]
            if not all(v is None or finite(v) for v in (count, missing, persons, mean, sd, low, high, a, b)):
                return {}
            # A row mean has no person-mean interval. Keep those bounds separate even for equal counts.
            bounds = [a, b] if a is not None and b is not None and a <= b else None
            groups.append(dict(group=row[1] if by else None, rows=count, missing=missing, persons=persons,
                               row_mean=mean, sd=sd, minimum=low, maximum=high, person_mean_95=bounds))
        items.append(dict(column=column, unit=fields[column].get("unit"), groups=groups))
    return dict(description=dict(schema="description/1", by=by, items=items))


def levels(run, fields, tables, figure):
    clock = fields[figure["x"]]
    calendar = clock["type"] in {"date", "datetime"}
    unit = "days" if calendar else clock.get("unit") or "time units"
    outcome = label(fields, run["outcome"])
    if figure["kind"] != "level" or figure["y"] != run["outcome"] or len(tables) not in {1, 2}:
        return {}
    if tables[-1]["head"] != ["Time", outcome, "Level", "Low 95%", "High 95%"]:
        return {}
    points = tables[-1]["rows"]
    if not points or any(len(q) != 5 or not all(map(finite, q[1:])) or q[3] > q[4] for q in points):
        return {}
    if calendar:
        times = [datetime.fromisoformat(q[0]) for q in points]
        days = [(t-times[0]).total_seconds()/86400 for t in times]
    else:
        days = [float(q[0]) for q in points]
    if not all(map(finite, days)) or any(x >= y for x, y in zip(days, days[1:])):
        return {}
    forecasts = []
    if len(tables) == 2:
        if tables[0]["head"] != [f"After the last test, {unit}", "Expected", "Level, low 95%",
                                 "high 95%", "One new test, low 95%", "high 95%"]:
            return {}
        forecasts = tables[0]["rows"]
        if any(len(q) != 6 or not all(map(finite, q)) or q[2] > q[3] or q[4] > q[5] for q in forecasts):
            return {}
    if [q[0] for q in forecasts] != sorted(set(run.get("ahead", []))):
        return {}
    return dict(levels=dict(schema="trend/1", time=days, time_unit=unit, outcome=outcome,
                            tests=points, forecasts=forecasts, nominal_level=.95))
