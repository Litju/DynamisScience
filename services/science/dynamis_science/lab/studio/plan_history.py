"""Project saved comparisons without running a model or editing past results."""
from math import isfinite


def comparison_tables(kind, record):
    if kind not in {"squad","rank"} or record.get("withdrawn"):
        return []

    def bounds(item):
        values = [item[k] for k in ("mean","low95","high95")]
        if not all(type(x) in (float,int) and isfinite(x) for x in values) or values[1]>values[2]:
            raise ValueError
        return values

    tables = []
    try:
        request = record["request"]
        if kind=="squad":
            ref = request["reference"]
            for key, label in (("groups","Group"),("athletes","Athlete")):
                rows = []
                for member in record["result"][key]:
                    name = member[label.lower()]
                    for plan in member["scenarios"]:
                        rows.append([name,plan["name"],*bounds(plan["percent"])])
                if rows:
                    tables.append(dict(title=f"Difference from {ref} (% of own usual)",
                        head=[label,"Plan","Mean","Low 95%","High 95%"],rows=rows))
        else:
            for outcome in record["outcomes"]:
                unit = outcome["unit"]
                if request["scale"]=="mass":
                    unit += f" / kg^{request['exponent']}"
                rows = sorted(outcome["athletes"],key=lambda a:(-a["chance_top"],a["expected_rank"]))
                tables.append(dict(title=f"{outcome['metric']} ({unit})",
                    head=["Athlete","Mean","Low 95%","High 95%","Expected rank","Rank low","Rank high",
                          f"Probability in top {request['top']}"],
                    rows=[[a["athlete"],*bounds(a),a["expected_rank"],a["rank_low95"],a["rank_high95"],
                           a["chance_top"]] for a in rows]))
    except (TypeError,KeyError,ValueError,OverflowError):
        return []
    return tables
