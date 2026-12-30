"""Synthetic cases for exercising the installed registered methods. Never reads owner data."""
import csv
import io
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import test_extension_routes as routes
from test_panel_trace_routes import fixture
from test_cohort_forecast import cohort
from test_lab_domains import sample, specs
from test_sequential import balanced


def source(fields, rows):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(fields)
    writer.writerows(rows)
    return buf.getvalue().encode()


def cases():
    rng = np.random.default_rng(20261230)
    routes.rng = np.random.default_rng(11)
    for method in routes.extensions.METHODS:
        yield method, *getattr(routes, method)()
    for method in ("new_participant", "decimate", "trace_projection", "random_slopes", "measurement_value"):
        fields, rows, options = fixture(method)
        if method == "random_slopes":
            noise = np.random.default_rng(107790000)
            rows = [(p, d, y + noise.normal(0, 1.5), k, sd) for p, d, y, k, sd in rows]
        yield method, fields, rows, options

    def number(unit):
        return dict(type="number", unit=unit)

    person = dict(type="category", role="subject")
    cat = dict(type="category")
    newton = number("N")
    clock = number("s") | dict(role="time")
    fields = dict(who=person, arm=cat, x=newton, y=newton, z=newton)
    rows = [(f"P{i}", "AB"[i % 2], x, 20 + x + y + i % 2, z) for i, (x, y, z) in enumerate(rng.normal(size=(64, 3)))]
    for method, options in dict(count=dict(column="arm"), relate=dict(columns=["x", "y"]),
            adjust=dict(outcome="y", by="arm", equal=["x"]), compare=dict(outcome="y", by="arm"),
            place=dict(outcome="y", subject="P10", within="arm"), regress=dict(outcome="y", terms=["x"]),
            reduce=dict(columns=["x", "y", "z"])).items():
        yield method, fields, rows, options
    fields = dict(who=person, visit=cat, x=newton, y=newton)
    rows = [(f"P{i}", v, 100+i, 100+2*i+rng.normal()) for i in range(20) for v in "AB"]
    yield "reliability", fields, rows, dict(outcome="y", trials="visit")
    yield "paired_agreement", fields, rows, dict(first_reading="x", second_reading="y", visit="visit")
    yield "visits", *routes.of(sample(), specs("N")), dict(domain="strength", outcome="value", body_mass="mass")
    yield "capacity", dict(who=person, seconds=number("s"), effort=number("W")), [
        ("A", t, v) for t, v in [(150, 402), (290, 331), (520, 300), (880, 284)]], dict(intensity="effort", duration="seconds")
    fields = dict(who=person, time=clock, x=newton, y=newton)
    rows = [(f"P{i}", j, 5, 5+i+j) for i in range(12) for j in range(5)]
    options = dict(outcome="y", maximum_gap_seconds=1)
    yield "functional", fields, rows, options
    yield "paired_curve", fields, rows, dict(**options, baseline="x", registration_record="Fixed time grid")
    fields = dict(person=person, g=cat, a=dict(type="integer"), y=newton)
    rows = [(f"P{g}-{a}-{i}", g, a, 2*a+10*g+i/1000) for g in range(2) for a in range(2) for i in range(80)]
    options = dict(question="Compare arms", eligibility="All people", time_zero="Baseline",
                   follow_up="Day seven", adjustment_rationale="Baseline severity", baseline_stratum="g",
                   treatment="a", outcome="y", bias_bound=1.8, baseline_precedes_treatment=True)
    yield "standardize", fields, rows, options
    yield "aipw", fields, rows, dict(**options, assignment_mechanism="Within strata",
                                    bias_rationale="Generator sensitivity", split_seed=203)
    integer = dict(type="integer")
    fields = dict(person=person, x=cat, a=integer, l=cat, b=integer, retained=integer, y=newton,
                  **{key: dict(type="integer", unit="day") for key in ["start", "middle", "next", "end"]})
    yield "sequential", fields, [(*row, 0, 1, 2, 3) for row in balanced()], dict(
        baseline_stratum="x", treatment="a", intermediate_stratum="l", second_treatment="b", outcome="y",
        retention="retained", first_time="start", intermediate_time="middle", second_time="next", follow_up_time="end",
        question="Compare two training decisions", eligibility="All in cohort", time_zero="Day zero",
        follow_up="Day three", adjustment_rationale="Earlier state affects the next decision",
        intervention_definition="Load versus rest", causal_graph="X -> A -> L -> B -> Y",
        bias_bound=0., missing_outcome_bound=4., baseline_precedes_treatment=True, sequential_assumptions_reviewed=True)

    fields = dict(person=person, day=number("day") | dict(role="time"), known=number("day"),
                  dose=number("ratio"), force=newton, velocity=number("m/s"))
    rows = []
    for i in range(12):
        rows.extend([("A", i, i, i%3, None, None), ("A", i, i, None, 600+i, None),
                     ("A", i+.2, i+.5, None, None, 1.01)])
    options = dict(participant="A", known_day="known", daily_dose="dose", force_n="force",
        velocity_m_s="velocity", cutoff_day=12, decay_days=3, coefficient_prior_sd=1, force_reference=600,
        force_per_latent_unit=20, force_noise_sd=10, velocity_reference=1, velocity_per_latent_unit=.1,
        velocity_noise_sd=.08, calibration_record="Synthetic fixture")
    for method in ("exposure_twin", "checked_exposure"):
        yield method, fields, rows, options
    rows = [[p, t, k, *[x if ch == c else None for c in ("dose", "force", "velocity")]]
            for p, history in cohort().items() for t, k, ch, x, _ in history]
    yield "cohort_forecast", fields, rows, dict(options, participant="0", decay_days=4, population_sd=.7,
        coefficient_prior_sd=.3, force_reference=0., force_per_latent_unit=1., force_noise_sd=.2,
        velocity_reference=0., velocity_per_latent_unit=1., velocity_noise_sd=.2)

    fields = dict(person=person, trial=cat, event=clock, known=number("s"), force=newton, speed=number("m/s"))
    options = dict(participant="A", trial_column="trial", trial_value="T", known_seconds="known",
                   reference_signal="force", second_signal="speed", reference_source="Plate", second_source="Encoder",
                   frame_and_sign="Up positive", synchronization_record="Bench pulse", continuous_channels=True)
    yield "alignment", fields, [("A","T",*r) for r in [
        (0,1,None,3), (1,1,80,None), (2,2,90,None), (2,4,None,7), (4,7,None,11)]], dict(
        options, correction_seconds=1, cutoff_seconds=5, maximum_gap_seconds=2)
    yield "drift_alignment", dict(fields, marker=number("s")), [("A","T",*r) for r in [
        (0,2,None,None,1), (2,4,None,None,3.002), (4,7,None,None,5.004), (5,20,None,None,12),
        (0,2,None,3,None), (2,4,None,7.004,None), (4,6,None,11.008,None),
        (2.001,3,80,None,None), (4.003,5,90,None,None)]], dict(
        options, cutoff_seconds=8, maximum_gap_seconds=2.01, marker_reference="marker", marker_error_seconds=.001,
        maximum_drift_ppm=3000, maximum_clock_uncertainty_seconds=.002)

    from test_lab_joint import BASE, study, KINDS, ASK
    frame, _ = study(41, BASE | dict(gap=.12))
    yield "respond", *routes.of(frame, KINDS), {k: v for k, v in ASK.items() if k != "method"}
    fields = dict(person=person, day=number("day") | dict(role="time"), height=number("cm"))
    rows = [(f"P{i}", d, 6+d-.04*d*d+(i-7.5)/5+rng.normal(0,.25)) for i in range(16) for d in range(16)]
    yield "growth", fields, rows, dict(outcome="height", common_time_origin=True)
    yield "mixed", fields, rows, dict(outcome="height", terms=["day"], own_slopes=False)
    yield "trend", fields, rows, dict(outcome="height", subject="P1", ahead=[7, 28])


def verify_registry(call, publish, evidence):
    import base64
    start = call(do="start")
    registry = start["methods"]["properties"]["run"]["discriminator"]["mapping"]
    available = {x["engine"]: x["available"] for x in start["engines"]}
    report = {"describe": {"digest": evidence["analysis"]}, "trace": {"digest": evidence["window"]}}
    synthesis = publish("analyse", dict(sheet=evidence["studies"], run=dict(
        method="synthesis", study="study", estimate="estimate", standard_error="se",
        independent_studies=True, heterogeneity=0)))
    assert synthesis["estimates"]["items"][0]["v"] == 2
    report["synthesis"] = dict(digest=synthesis["digest"])
    for method, fields, rows, options in cases():
        print("Installed Studio", method, flush=True)
        assert method not in report
        digest = call(do="file", file=method+".csv", capability="add_sheet",
                      data=base64.b64encode(source(fields, rows)).decode(),
                      request=dict(origin="SYNTHETIC", name="Case "+method, rights="Synthetic", columns=fields))["digest"]
        inputs = dict(sheet=digest, run=dict(method=method, **options))
        worker = start["requirements"][method]["worker"]
        if worker and not available.get(worker):
            reply = call(do="ask", capability="analyse", request=inputs, expect_refusal=True)
            assert "refused" in reply and not reply["refused"].startswith("Something went wrong"), reply
            report[method] = dict(worker=worker, unavailable=True, refusal=reply["refused"])
            continue
        result = publish("analyse", inputs)
        opened = call(do="result", digest=result["digest"])
        assert opened["method"] == method and opened["sheet"] == digest
        assert opened["tables"] and opened["tables"] == result["tables"]
        for key in ("estimates", "diagnostics", "panels", "levels", "checks", "cautions"):
            assert opened.get(key) == result.get(key), (method, key)
        if method == "trend":
            levels = opened["levels"]
            assert levels["time"] == list(range(16)) and levels["time_unit"] == "day"
            assert [f[0] for f in levels["forecasts"]] == [7, 28]
        if method in {"respond", "standardize", "sequential", "aipw", "place", "relate", "count"}:
            assert opened["panels"]["plots"], method
        report[method] = dict(digest=result["digest"], sheet=digest, tables=len(opened["tables"]),
                              checks=len(opened["checks"]), cautions=len(opened["cautions"]),
                              presentation=[k for k in ("estimates", "diagnostics", "panels", "levels") if opened.get(k)])
    assert set(report) == set(registry), set(report) ^ set(registry)
    for method in ("describe", "trace", "synthesis"):
        case = report[method]
        opened = call(do="result", digest=case["digest"])
        assert opened["method"] == method and opened["tables"]
        case.update(sheet=opened["sheet"], tables=len(opened["tables"]),
                    checks=len(opened["checks"]), cautions=len(opened["cautions"]),
                    presentation=[k for k in ("description", "estimates", "diagnostics", "panels") if opened.get(k)])
        if method == "describe":
            assert opened["description"]["items"][0]["groups"][0]["row_mean"] == 20
    return report


def check_carryover(call):
    from datetime import date, timedelta
    import base64

    dates = [(date.today()+timedelta(days=i)).isoformat() for i in (2, 8)]
    request = dict(name="Synthetic carryover", question="Does B increase force?", design="crossover",
                   conditions=["A", "B"], persons=[f"P{i}" for i in range(8)], outcome="force", unit="N",
                   smallest=3, noise=2, between=3, population_prior_sd=5, carryover_bound=2,
                   masking="assessor", washout_days=5, rest="Five days apart", measurement_dates=dates)
    review = call(do="design", request=request)
    assert review["request"]["carryover_bound"] == 2 and "tables" not in review
    plan = call(do="ask", capability="register_experiment", keep=True, request=review["request"])
    fields = dict(who=dict(type="category", role="subject"), session=dict(type="integer", role="trial"),
                  day=dict(type="date", role="time"), given=dict(type="category", role="condition"),
                  force=dict(type="number", role="outcome", unit="N"))
    rows = [(p, n, dates[n-1], c, 100+int(p[1:])*(c=="B")) for p,n,c in plan["tables"][0]["rows"]]
    digest = call(do="file", file="carryover.csv", capability="add_sheet",
                  data=base64.b64encode(source(fields, rows)).decode(),
                  request=dict(origin="SYNTHETIC", name="Carryover conduct", rights="Synthetic", columns=fields))["digest"]
    fit = call(do="ask", capability="analyse_experiment", keep=True,
               request=dict(experiment=plan["digest"], sheet=digest, outcome="force",
                            session="session", received="given", masking_confirmed=True))
    assert fit["kept"] and len(fit["tables"][-1]["rows"]) == 4
    for x, y, mu, lo, hi in fit["tables"][-1]["rows"]:
        assert lo < mu < hi and abs(mu-(28-4*x+4*y)/(8+17/25)) < 1e-6
    assert call(do="records", action="replay", digest=fit["digest"])["matches"]
    return dict(result=fit["digest"], registration=plan["digest"], sheet=digest)


def check_experiment(call):
    from datetime import date, timedelta
    import base64

    dates = [(date.today()+timedelta(days=i+2)).isoformat() for i in range(16)]
    request = dict(name="Synthetic rides", question="Does heat training raise power?", design="one person",
                   conditions=["Cool", "Heat"], persons=["R1"], pairs=8, outcome="power", unit="W",
                   smallest=5, noise=4, seed=284, masking="assessor", washout_days=1,
                   rest="Overnight recovery", measurement_dates=dates)
    review = call(do="design", request=request)
    assert "tables" not in review
    registration = call(do="ask", capability="register_experiment", keep=True, request=review["request"])
    assert registration["power"] == review["power"]
    fields = dict(who=dict(type="category", role="subject"), session=dict(type="integer", role="trial"),
                  day=dict(type="date", role="time"), given=dict(type="category", role="condition"),
                  power=dict(type="number", role="outcome", unit="W"))
    # Deliberate departure from the randomized condition on the first synthetic ride.
    rows = [(p, n, dates[n-1], c if n != 1 else ("Heat" if c == "Cool" else "Cool"), 300+n%5)
            for p, n, c in registration["tables"][0]["rows"]]
    digest = call(do="file", file="rides.csv", capability="add_sheet",
                  data=base64.b64encode(source(fields, rows)).decode(),
                  request=dict(origin="SYNTHETIC", name="Ride conduct", rights="Synthetic", columns=fields))["digest"]
    assert call(do="cohort", sheet=digest)["persons"] == ["R1"]
    analysis = call(do="ask", capability="analyse_experiment", keep=True,
                    request=dict(experiment=registration["digest"], sheet=digest, outcome="power",
                                 session="session", received="given", masking_confirmed=True))
    assert analysis["tables"][-1]["rows"][0][2] == 1 and not analysis["kept"]
    for item in (registration, analysis):
        assert call(do="records", action="replay", digest=item["digest"])["matches"]
    return dict(registration=registration["digest"], result=analysis["digest"], sheet=digest, deviations=1, exploratory=True)


def check_model_plans(call, publish):
    """Same synthetic cycling cohort and independently checked constraints as test_lab_search."""
    import base64
    from datetime import date, timedelta
    import polars as pl
    from test_lab_models import ASK, columns, riders

    tests, exposures, _ = riders()
    sheets = {}
    for frame, name, field, unit in [(tests, "Cycling tests", "vo2", "mL/kg/min"),
                                     (exposures, "Cycling minutes", "minutes", "min")]:
        early = frame.filter(pl.col("day") <= date(2026, 1, 1) + timedelta(150))
        sheets[field] = call(do="file", file=field+".csv", capability="add_sheet",
            data=base64.b64encode(early.write_csv().encode()).decode(),
            request=dict(name=name, origin="SYNTHETIC", columns=columns(field, unit)))["digest"]
    print("Fitting synthetic riders", flush=True)
    fit = call(do="ask", keep=True, capability="fit_model",
               request=dict(sheet=sheets["vo2"], exposure_sheet=sheets["minutes"], **ASK))
    model = fit["digest"]
    assert fit["evaluation"]["done"] and fit["usable"]
    assert call(do="ask", capability="check_model", request=dict(model=model))["current"]
    assert call(do="result", digest=model, kind="fit_model")["tables"] == fit["tables"]
    schedule = publish("search_plans", dict(model=model, phases=[10, 10, 8], no_short_tiredness=True,
                       limits=[dict(lowest=70, highest=125, average_from=95, average_to=100, step=30)],
                       worlds=.25, smallest=.05))
    shares = np.array(schedule["plan"]["percent"]["minutes"])
    assert shares.min() >= 70-1e-6 and shares.max() <= 125+1e-6
    assert 95-1e-6 <= shares @ [10, 10, 8]/28 <= 100+1e-6
    assert np.abs(np.diff(np.r_[100, shares])).max() <= 30+1e-6
    comparison = publish("project_model", dict(model=model, days=28, plans=[
        dict(name="As usual", phases=[dict(days=28)]),
        dict(name="Alternative", phases=[dict(days=d, percent=float(p)) for d, p in zip([10, 10, 8], shares, strict=True)])]))
    assert abs(comparison["tables"][0]["rows"][0][1]-schedule["gain"][0]) <= .02
    return dict(model=model, sources=sheets, cutoff=fit["evaluation"]["until"],
                later_tests=fit["evaluation"]["tests"], forecast=fit["evaluation"].get("verdict"),
                search=schedule["digest"], comparison=comparison["digest"], constraints_checked=True)
