"""Summaries of registered validation scores for display only."""

from math import fsum

from .estimates import finite


def diagnostics(body: dict) -> dict | None:
    method = body.get("method")
    if (body.get("request", {}).get("run", {}).get("method") != method
            or body.get("withdrawn") or body.get("estimates_withheld")):
        return None
    data = dict(schema="validation-summary/1", method=method)
    try:
        tables = body["tables"]
        if method == "work_balance" and body.get("model_version") == "conditional-recovery/1":
            _, held, comparison = tables
            rows = held["rows"]
            if (held["head"][1:] != ["Median (J)", "Low 95%", "High 95%", "Observed (J)",
                                    "Unit speed (J)", "Duration (s)"]
                    or comparison["head"] != ["Individual (J)", "Unit speed (J)", "Later trials"]
                    or len(comparison["rows"]) != 1 or not 2 <= len(rows) <= 30):
                return None
            personal, reference, count = comparison["rows"][0]
            if (count != len(rows) or not all(map(finite, (personal, reference))) or min(personal, reference) < 0
                    or any(len(row) != 7 or not all(map(finite, row)) or not row[2] <= row[1] <= row[3]
                           for row in rows)):
                return None
            outside = sum(not row[2] <= row[4] <= row[3] for row in rows)
            return dict(data, recovery=dict(count=count, outside=outside, personal=personal, reference=reference))
        if method in {"aipw", "standardize", "sequential"}:
            tail = tables[-1]
            sequential = method == "sequential"
            header = (["Missing mean shift", "Contrast bias", "Lower", "Upper"]
                      if sequential else ["Bound", "Lower", "Upper"])
            if tail["head"] != header or len(tail["rows"]) != 1:
                return None
            row = tail["rows"][0]
            if len(row) != len(header) or not all(map(finite, row)) or row[-2] > row[-1]:
                return None
            return dict(data, sensitivity=dict(lower=row[-2], upper=row[-1],
                        assumptions=dict(zip(header[:-2], row[:-2], strict=True))))
        if method == "random_slopes":
            coefficients, scores, checks = tables
            if (coefficients["head"] != ["Level", "Person", "Intercept", "Slope", "Slope SD",
                                         "Low 95%", "High 95%", "Slope contraction"]
                    or scores["head"] != ["Group", "Person", "Day", "Actual", "Mean", "Low 95%", "High 95%",
                                          "Log score", "Shared mean", "Shared low", "Shared high", "Shared log score"]
                    or checks["head"] != ["Prior tail", "Replicated residual tail"]):
                return None
            population = coefficients["rows"][0]
            prior, residual = checks["rows"][0]
            slope, low, high = population[3], population[5], population[6]
            if not all(map(finite, (prior, residual, slope, low, high))) or high < low:
                return None
            gains = []
            for group in ("returning", "unseen"):
                rows = [r for r in scores["rows"] if r[0] == group]
                if not rows:
                    continue
                if not all(finite(r[7]) and finite(r[11]) for r in rows):
                    return None
                gain = fsum(r[7] - r[11] for r in rows) / len(rows)
                if not finite(gain):
                    return None
                gains.append(dict(group=group, count=len(rows), gain=gain))
            return dict(data, gains=gains, slope=slope, low=low, high=high, prior=prior, residual=residual)
        if method == "trace_projection":
            held = tables[2]
            rows = held["rows"]
            if held["head"][2:] != ["Mean alone", "One mode"] or not rows:
                return None
            if not all(finite(r[i]) and r[i] >= 0 for r in rows for i in (2, 3)):
                return None
            return dict(data, count=len(rows), errors=[
                dict(label=held["head"][i], value=fsum(r[i] for r in rows) / len(rows)) for i in (2, 3)])
        if method == "drift_alignment" and body.get("alignment_version") == "affine-bounded/1":
            bounds = tables[2]
            if bounds["head"] != ["Source row", "Device s", "Earliest s", "Nominal s", "Latest s"]:
                return None
            rows = bounds["rows"]
            if not rows or any(not finite(r[4]) or not finite(r[2]) or r[4] < r[2] for r in rows):
                return None
            span = max(r[4] - r[2] for r in rows) * 1000
            if finite(span):
                return dict(data, span_ms=span, aligned=len(tables[1]["rows"]), markers=tables[0]["rows"][0][0])
    except (ValueError, IndexError, TypeError, KeyError, OverflowError):
        return None
    return None
