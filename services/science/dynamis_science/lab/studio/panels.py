"""Read-only plot projections for known scientific result contracts.

Columns are specified by the provider layout below. Headers are checked for
compatibility only. Stored evidence, exclusions and estimates remain unchanged.
"""
from typing import Literal, TypedDict

from .estimates import finite


class Point(TypedDict):
    label: str
    x: float
    estimate: float | None
    lower: float | None
    upper: float | None
    observation: float | None


class Panel(TypedDict):
    kind: Literal["series", "forest"]
    title: str
    axis: str
    unit: str
    interval: str
    level: float | None
    points: list[Point]


# Model revision, quantity, source of the unit, interval interpretation.
FORESTS = {
    "bayesian_persons": ("normal-hierarchy-grid/1", "Individual levels", "outcome", "Posterior credible"),
    "multifidelity": ("control-variate/1", "Model averages", "accurate", "Model mean"),
    "information_value": ("evppi-crossfit/1", "Value of information", "options", "Simulation mean"),
    "input_shares": ("lmg-shapley/1", "Share of explained variation", None, "Bootstrap percentile"),
}


def panels(lab, body: dict) -> list[Panel]:
    run, method = body.get("request", {}).get("run", {}), body.get("method")
    if not method or run.get("method") != method or body.get("withdrawn") or body.get("estimates_withheld"):
        return []
    tables = body.get("tables")
    if not tables or not body.get("sheet"):
        return []
    supported = {"growth", "learned_twin", "sensor_fusion", "interrupted", "registered_curves",
                 "missing_outcomes", "paired_curve", "functional", "device_drift",
                 "load_velocity", "work_balance", "heart_variability", "response_spread",
                 "hidden_cause", "negative_control", "timetable", "change_point", "imputed",
                 "weighted", "reliability", "capacity", "reduce"}
    supported.update({"respond", "count", "relate", "place", "standardize", "aipw", "sequential"})
    if method not in supported and method not in FORESTS:
        return []
    fields = lab.store.get(body["sheet"], "sheet")["columns"]
    clock = next((k for k, v in fields.items() if v.get("role") == "time"), None)
    version = body.get("model_version")
    plots: list[Panel] = []

    def unit(key):
        return fields.get(key, {}).get("unit") or ""

    def emit(title, rows, units, interval="", *, axis="", estimate=1, bounds=None, observation=None, label=0):
        points: list[Point] = []
        for i, row in enumerate(rows):
            x = row[0] if axis else i
            value = row[estimate]
            measured = row[observation] if observation is not None else None
            low, high = (row[bounds], row[bounds+1]) if bounds is not None else (None, None)
            if not finite(x) or any(v is not None and not finite(v) for v in (value, low, high, measured)):
                return
            if low is None or high is None or low > high or value is None:
                low = high = None
            points.append(dict(x=x, label=str(row[label]), estimate=value, lower=low, upper=high, observation=measured))
        if not any(p["estimate"] is not None for p in points):
            return
        level = .95 if interval and any(p["lower"] is not None for p in points) else None
        plots.append(dict(kind="series" if axis else "forest", title=title, axis=axis,
                          unit=units, interval=interval if level else "", level=level, points=points))

    try:
        first = tables[0]["rows"]
        if method == "timetable" and version == "milp-cvar/2":
            units = unit(run["gain"])
            emit("Mean gain on independent confirmation", tables[5]["rows"], units, "Monte Carlo", bounds=3)
            emit("Chosen minus comparator", tables[5]["rows"][1:], units, "Paired Monte Carlo", estimate=5, bounds=7)
            emit("Empirical lower tail on confirmation", tables[1]["rows"], units, estimate=6)
            emit("Confirmation worlds", [[w,g] for w,part,g,_ in tables[6]["rows"] if part=="Confirmation"], units)
            emit("Shortfall risk", [["Upper bound (one-sided 95%)",tables[4]["rows"][0][3]],
                                    ["Prespecified limit",run["maximum_shortfall_probability"]]],"probability")
        elif method == "multifidelity" and version in {"split-fidelity/1", "split-fidelity/2"}:
            units = unit(run["accurate"])
            axis = run["inputs"][0]
            emit("Held-out fine and calibrated coarse runs", first, units,
                 axis=axis + " " + unit(axis), estimate=2, observation=1)
            emit("Fine minus calibrated coarse", first, units, axis=axis + " " + unit(axis), estimate=3)
            if version == "split-fidelity/2":
                emit("Observed order across three resolutions", tables[-2]["rows"], "order",
                     axis=axis + " " + unit(axis))
                emit("Conditional finest error (shared bias invisible)", tables[-2]["rows"], units,
                     axis=axis + " " + unit(axis), estimate=2)
            if body.get("reference_check_passed") is True:
                emit("Fine-model mean", tables[5]["rows"], units, "Monte Carlo", bounds=4)
        elif method == "bayesian_persons" and version == "shared-level-comparison/1":
            units = "log ratio" if run.get("log_ratio_reference") is not None else unit(run["outcome"])
            reserved = run.get("held_out_person_flag") is not None
            odds = tables[-5 if reserved else -1]
            if odds["title"] != "Shared level against person-specific levels":
                return []
            emit("Individual levels given heterogeneity", tables[1]["rows"], units, "Posterior credible",
                 estimate=3, bounds=4, observation=2)
            emit("Posterior probability of a shared level by prior SD", odds["rows"], "probability", estimate=3)
            if reserved:
                for label, idx in (("Separate levels",4),("Shared level",-4),("Model average",-2)):
                    emit(label+" · held-out person means", tables[idx]["rows"], units, "Posterior predictive",
                         estimate=3, bounds=4, observation=2)
                emit("Model average · held-out predictive CDF", tables[-2]["rows"], "probability", estimate=7)
        elif method == "bayesian_persons" and version == "lognormal-hierarchy-grid/1":
            units = unit(run["outcome"])
            emit("Individual log ratios", tables[1]["rows"], "log ratio", "Posterior credible",
                 estimate=3, bounds=4, observation=2)
            reserved = run.get("held_out_person_flag") is not None
            physical = tables[6 if reserved else 4]["rows"]
            emit("New person · prior and posterior medians", physical, units, "Central", bounds=2)
            if reserved:
                emit("Held-out geometric means", tables[7]["rows"], units, "Posterior predictive",
                     estimate=3, bounds=4, observation=2)
                emit("Held-out predictive CDF", tables[7]["rows"], "probability", estimate=7)
        elif method in FORESTS:
            revision, title, key, interval = FORESTS[method]
            if version != revision:
                return []
            name = run[key] if key else None
            units = unit(name[0] if isinstance(name, list) else name) if key else "%"
            if method == "bayesian_persons":
                emit(title, tables[1]["rows"], units, interval, estimate=3, bounds=4, observation=2)
                if run.get("held_out_person_flag"):
                    emit("Held-out person means", tables[4]["rows"], units, "Posterior predictive",
                         estimate=3, bounds=4, observation=2)
                    emit("Held-out predictive CDF", tables[4]["rows"], "probability", estimate=7)
            else:
                emit(title, first, units, interval, bounds=2)
        elif method == "response_spread" and version == "sd-ir-mover/1":
            emit("Signed root of the between-group variance difference", [["Spread", *first[0]]],
                 unit(run["change"]), "MOVER", bounds=2)
        elif method == "hidden_cause" and version == "ovb-robustness/1":
            exposure = unit(run["exposure"])
            units = unit(run["outcome"]) + (f" per {exposure}" if exposure else "")
            emit("Adjusted association", [["Exposure", *first[0]]], units, "Regression", bounds=2)
            if run.get("compare_with"):
                emit("Worst-case association", tables[2]["rows"], units, "Sensitivity",
                     axis="Strength relative to " + run["compare_with"], estimate=3, bounds=4)
        elif method == "negative_control" and version == "negative-control-hc3/1":
            exposure = unit(run["exposure"])
            for i, key in enumerate(("outcome", "control_outcome")):
                units = unit(run[key]) + (f" per {exposure}" if exposure else "")
                emit("Primary association" if i == 0 else "Negative control", first[i:i+1], units, "HC3", bounds=2)
        elif method == "timetable" and version == "milp-cvar/1":
            units = unit(run["gain"])
            tail = f"Worst {100*run['bad_share']:g}%"
            emit("Average gain on fresh scenarios", tables[1]["rows"], units, estimate=5)
            emit(tail + " on fresh scenarios", tables[1]["rows"], units, estimate=6)
            axis = "Total load " + unit(run["load"])
            emit("Average gain at each load", tables[2]["rows"], units, axis=axis, estimate=2)
            emit(tail + " at each load", tables[2]["rows"], units, axis=axis, estimate=3)
        elif method == "change_point" and version == "gaussian-partitions/1":
            emit("Boundary probability", tables[1]["rows"], "probability", axis=run["time"]+" "+unit(run["time"]))
            emit("Posterior change count", first, "probability", axis="Changes")
        elif method == "change_point" and version == "sup-ar1-one-change/1" and len(tables) == 4:
            emit("Fitted level at the selected change", tables[3]["rows"], unit(run["outcome"]),
                 axis=run["time"] + " " + unit(run["time"]), estimate=2, observation=1)
        elif (method == "weighted" and version == "meta-regression-pm-hk/1") or (
                method == "imputed" and version in {"gaussian-mi-barnard-rubin/1", "gaussian-mi-delta/1"}):
            for row in first:
                emit(f"{run['outcome']} · {row[0]}", [row], unit(run["outcome"]),
                     "Hartung–Knapp" if method == "weighted" else "Multiple imputation", bounds=2)
                if version == "gaussian-mi-delta/1":
                    points = [point for point in tables[3]["rows"] if point[1] == row[0]]
                    emit(f"{row[0]} · missing outcome sensitivity", points, unit(run["outcome"]),
                         "Conditional multiple imputation", axis="Shift in " + unit(run["outcome"]), estimate=2, bounds=3)
        elif method == "reliability" and tables[0]["head"] == ["Measure", "Value", "Low 95%", "High 95%"]:
            units = "%" if run.get("log") else unit(run["outcome"])
            emit("Test–retest error and detectable change", first[:2], units, "Confidence", bounds=2)
            # Absolute agreement was requested as a point only.
            emit("Consistency ICC (3,1)", first[2:3], "", "Confidence", bounds=2)
            emit("Agreement ICC (2,1)", first[3:4], "")
            emit("Mean change between trials", tables[1]["rows"], units, "Confidence", bounds=2)
        elif method == "capacity" and tables[0]["head"][:2] == ["Person", "Efforts"]:
            intensity = unit(run["intensity"])
            units = {"W": "kJ", "W/kg": "J/kg", "m/s": "m", "km/h": "m"}[intensity]
            speed = units == "m"
            emit("Critical speed" if speed else "Critical power", first, intensity, "Regression", estimate=2, bounds=3)
            emit("D′" if speed else "W′", first, units, "Regression", estimate=5, bounds=6)
        elif method == "reduce" and tables[0]["head"] == ["Component", "Size", "Share %", "Size expected by chance, 95%", "Kept"]:
            emit("Variation by principal component", first, "%", estimate=2)
            emit("Variation explained by displayed loadings", tables[1]["rows"], "%", estimate=-1)
        elif method == "load_velocity" and version == "load-velocity-fieller/1":
            emit("Estimated maximum single lift", first, unit(run["load"]), "Fieller", estimate=2, bounds=3)
        elif method == "work_balance" and version == "conditional-recovery/1":
            emit("Later recovered work", tables[1]["rows"], "J", "Conditional prediction",
                 axis="Trial time " + unit(run["time"]), bounds=2, observation=4)
            emit("Unit speed reference", tables[1]["rows"], "J",
                 axis="Trial time " + unit(run["time"]), estimate=5, observation=4)
        elif method == "work_balance" and version == "differential-balance/1":
            units = {"W": "J", "W/kg": "J/kg", "m/s": "m", "km/h": "m"}[unit(run["intensity"])]
            emit("Remaining capacity", tables[2]["rows"], units, "Input uncertainty only",
                 axis="Time " + unit(run["time"]), bounds=2)
            emit("Lowest balance by recovery speed", tables[1]["rows"], units)
            emit("Final balance by recovery speed", tables[1]["rows"], units, estimate=2)
        elif method == "heart_variability" and version in ("rr-time-domain/1", "rr-welch/1"):
            recordings = [[f"{r[0]} · {r[1]}", *r[5:8]] for r in first]
            emit("RMSSD by recording", recordings, "ms", "Approximate block-based", bounds=2)
            if version == "rr-welch/1" and run.get("welch_spectrum") is True:
                for table in tables:
                    if table["head"] == ["Frequency (Hz)", "Density (ms²/Hz)"]:
                        emit("NN spectral density", table["rows"], "ms²/Hz", axis="Frequency (Hz)")
        elif method == "respond" and body.get("version") == "joint@1.1.0":
            limits = ["Estimate", "Low 95%", "High 95%"]
            for table in tables:
                if table["head"] == ["Outcome", "Exposure", "Persons who", "Persons", *limits]:
                    index, title = 4, "Response to sustained 10% more"
                elif table["head"] == ["Outcome", "Exposure", "Difference", *limits]:
                    index, title = 3, "Difference in modeled response to 10% more"
                elif table["head"] == ["Outcomes", "Link", "Persons with both", *limits]:
                    emit("Posterior correlations", [[f"{q[0]} · {q[1]}", *q[3:]] for q in table["rows"]],
                         "", "Posterior credible", bounds=2)
                    continue
                else:
                    continue
                for col in run["outcomes"]:
                    name = f"{col} ({unit(col)})" if unit(col) else col
                    for exposure in run["exposures"]:
                        group = [q for q in table["rows"] if q[:2] == [name, exposure]]
                        emit(f"{col} · {title} {exposure}", group, unit(col), "Posterior credible",
                             label=2, estimate=index, bounds=index+1)
        elif method == "count" and not run.get("by") and tables[0]["head"] == [run["column"], "Rows", "Share %"]:
            emit(f"Share of counted rows · {run['column']}", first, "%", estimate=2)
        elif method == "relate" and tables[0]["head"] == ["A", "B", "Rows", "r", "Low 95%", "High 95%", "p", "p, adjusted"]:
            emit(tables[0]["title"], [[f"{q[0]} · {q[1]}", *q[3:6]] for q in first], "", "Confidence", bounds=2)
        elif method == "place" and tables[0]["head"][2:] == [
                "Expected", "Low 95%", "High 95%", "Difference", "Place of 100, lowest first", "Persons compared with"]:
            emit("Expected among comparable people", first, unit(run["outcome"]), "Prediction",
                 estimate=2, bounds=3, observation=1)
        elif method in {"standardize", "aipw", "sequential"}:
            head, title, kind = {
                "standardize": (["Difference", "SE", "Welch df"], "Standardized contrast", "Welch"),
                "aipw": (["Difference", "SE"], "Augmented inverse probability weighted contrast", "Confidence"),
                "sequential": (["Estimate", "SE"], "Sequential regime contrast", "Confidence"),
            }[method]
            if tables[0]["head"] == head + ["Low 95%", "High 95%"] and len(first) == 1:
                emit(title + " under stated assumptions", [[run["outcome"], *first[0]]],
                     unit(run["outcome"]), kind, bounds=len(head)+1)
                overlap = tables[1]
                if method == "standardize" and overlap["head"] == ["Stratum","Controls","Treated","Treated fraction","Weight","Difference"]:
                    emit("Observed treated fraction by baseline stratum", overlap["rows"], "fraction", estimate=3)
                    emit("Observed difference by baseline stratum", overlap["rows"], unit(run["outcome"]), estimate=5)
                if method == "aipw" and overlap["head"] == ["Held-out fold","Stratum","Controls","Treated","Propensity"]:
                    emit("Training propensity by held-out fold and stratum",
                         [[f"{fold} · {z}", prop] for fold,z,_,_,prop in overlap["rows"]], "probability")
        elif method == "growth" and version == "conditional-growth-mh/1":
            units = unit(run["outcome"])
            emit("Shared smooth, fixed REML scales", first, units, "Conditional posterior", axis="Day", bounds=2)
            emit("Masked visits", tables[2]["rows"], units, "Conditional predictive", estimate=3, bounds=4, observation=2)
            emit("Rank and folded R-hat", tables[1]["rows"], "", axis="Day")
            for chain in range(1, 5):
                emit(f"Midpoint, chain {chain}", tables[5]["rows"], units, axis="Draw", estimate=chain)
        elif method == "learned_twin" and version in {"learned-state-space/1", "learned-state-space/2"}:
            if len(first) != len(run["outcomes"]):
                return []
            for j, name in enumerate(run["outcomes"]):
                measured = [r[1:] for r in tables[5]["rows"] if r[0] == name]
                old = version == "learned-state-space/1"
                label = "archived comparison with later load information" if old else "held-out forecasts"
                emit(f"{name} · {label}", measured, unit(name), "Predictive", axis="Day",
                     estimate=2, bounds=3, observation=1)
                support = "passed baseline check" if first[j][4] is True else "unsupported forecast"
                if old:
                    support = "archived, prospective support unknown"
                else:
                    scores = [row[1:] for row in tables[2]["rows"] if row[0] == name]
                    if scores and len({row[1] for row in scores}) == 1:
                        emit(f"{name} · CRPS over {scores[0][1]} forecasts (lower is better)",
                             scores, unit(name), estimate=2)
                        emit(f"{name} · observed coverage of 95% intervals", scores, "%", estimate=4)
                emit(f"{name} · day {run['forecast_day']} · {support}", first[j:j+1], unit(name), "Predictive", bounds=2)
                emit(f"{name} · hypothetical load versus rest", tables[1]["rows"][j:j+1], unit(name),
                     "Conditional model", bounds=2)
        elif method == "sensor_fusion" and version in {"as-of-walk/1", "as-of-positive/1", "as-of-walk/2", "as-of-positive/2"}:
            units = unit(run["value"])
            axis = "Time " + unit(clock)
            title = "Exploratory positive state" if version.startswith("as-of-positive/") else "State"
            if version.endswith("/2"):
                title += f" through {run['fusion_cutoff']} {unit(clock)}"
            emit(title + " using readings available then", first, units, "Conditional model", axis=axis, bounds=2)
            emit("Retrospective estimate with delayed readings", first, units, axis=axis, estimate=7)
        elif method == "registered_curves" and version in {
                "landmark-supt/1", "landmark-supt/2", "landmark-grid/1", "landmark-grid/2"}:
            gaussian = version.startswith("landmark-grid/")
            title = "Aligned difference" if run.get("by") else "Aligned mean"
            axis = "Aligned time " + unit(clock)
            units = unit(run["outcome"])
            if gaussian:
                emit(title, first, units, "Gaussian grid simultaneous", axis=axis, bounds=2)
            else:
                emit(title + " (exploratory)", first, units, axis=axis)
                emit("Multiplier width (coverage unconfirmed)", [[t,hi-lo] for t,_,lo,hi in first],
                     units, axis=axis)
            if version.endswith("/2"):
                emit("Range width from bounded event shifts", [[t,hi-lo] for t,_,lo,hi in tables[3]["rows"]],
                     unit(run["outcome"]), axis="Aligned time " + unit(clock))
            if body.get("global_test")=="person-label-maximum/1":
                summary, distribution = tables[-2:]
                if summary["title"]!="Global person permutation" or distribution["title"]!="Permutation maximum distribution":
                    return []
                seen = summary["rows"][0][0]
                emit("Permutation maxima and observed maximum", [[q,x,seen] for q,x in distribution["rows"]],
                     units, axis="Null quantile", observation=2)
        elif method == "interrupted" and version == "segmented-ar1-integrated/1":
            emit("Fitted segmented series", tables[2]["rows"], unit(run["outcome"]),
                 axis=run["time"] + " " + unit(run["time"]), estimate=2, observation=1)
        elif method == "missing_outcomes" and version == "mi-delta/1":
            units = unit(run["outcome"])
            emit("Difference under missing-data assumptions", first, units, "Multiple imputation",
                 axis=f"Assumed shift in {run['shifted_group']} {units}", bounds=2)
        elif method == "paired_curve" and tables[0]["head"] == ["Time (s)", "Mean", "SE", "Lower", "Upper"]:
            emit("Outcome minus baseline", first, unit(run["outcome"]), "Simultaneous Bonferroni",
                 axis="Time (s)", bounds=3)
        elif method == "functional" and tables[0]["head"][0] == "Time (s)":
            emit("Mean profile", first, unit(run["outcome"]), axis="Time (s)")
            emit("First mode", first, "1/√s", axis="Time (s)", estimate=2)
        elif method == "device_drift" and version == "linear-drift-fieller/1":
            title = "Corrected reading" if body.get("usable") else "Correction exceeds tolerance"
            emit(title, tables[1]["rows"], unit(run["reference"]), "Fieller", bounds=2)
    except (KeyError, TypeError, IndexError):
        return []  # Historical layouts without this contract retain their original tables.
    return plots
