import pytest
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


def sheet(tmp_path, rows, keys, numbers, unit="N"):
    source = tmp_path / "values.csv"
    source.write_text(",".join(keys + numbers) + "\n" + "\n".join(",".join(map(str, row)) for row in rows))
    lab = Lab(tmp_path / "workspace")
    columns = {key: dict(type="category", role="subject" if key == "person" else "note") for key in keys}
    columns.update({key: dict(type="number", unit=unit) for key in numbers})
    return lab, lab.call("add_sheet", dict(name="Measurements", origin="SYNTHETIC", path=str(source), columns=columns))["digest"]


def test_replicated_pairs(tmp_path):
    rows = [(f"P{i}", visit, 100, 100+i+offset) for i in range(8) for visit, offset in [("A",-1),("B",1)]]
    lab, digest = sheet(tmp_path, rows, ["person","visit"], ["x","y"])
    run = dict(method="paired_agreement", first_reading="x", second_reading="y", visit="visit")
    result = lab.call("analyse", dict(sheet=digest, run=run))
    assert result["tables"][1]["rows"][0] == [8, 2, 2, 5]
    assert result["tables"][0]["rows"][0][0] == 3.5
    assert lab.call("replay", dict(digest=result["digest"]))["matches"]


def test_synthesis(tmp_path):
    lab, digest = sheet(tmp_path, [("A", 0, 1), ("B", 10, 2)], ["study"], ["mean","se"])
    run = dict(method="synthesis", study="study", estimate="mean", standard_error="se")
    with pytest.raises(Refusal, match="independent"):
        lab.look("analyse", dict(sheet=digest, run=run))
    result = lab.call("analyse", dict(sheet=digest, run=run | dict(independent_studies=True)))
    assert result["tables"][0]["rows"][0][0] == 2
    assert result["providers"][0]["reference"]["method"] == "research.synthesis"


def test_agreement_rejects_unbalanced_duplicate_and_degenerate_pairs():
    from dynamis_stats.research import provider
    fit = provider("research.paired_agreement", "balanced-pairs/v1", "N")
    rows = [(str(i), str(j), 1, 4) for i in range(9) for j in range(2)]
    for invalid in [rows[:-1], rows + rows[:1], rows]:
        with pytest.raises(ValueError):
            fit(invalid)


def test_registered_secondary_analysis_and_departures():
    from datetime import date
    import polars as pl
    from dynamis_science.lab import experiment
    request = experiment.RegisterExperiment(name="Crossover", question="Does B increase force?",
        design="crossover", persons=[f"P{i}" for i in range(8)], conditions=["A","B"], unit="N",
        outcome="force", masking="assessor", noise=2, between=3, smallest=3, population_prior_sd=5,
        washout_days=5, rest="Five days apart", measurement_dates=[date(2027,1,1), date(2027,1,7)])
    plan = dict(request=request.model_dump(mode="json"), **experiment.register(request))
    frame = pl.DataFrame([dict(person=p, session=n, given=c, force=100+int(p[1:])*(c=="B"),
                               day=request.measurement_dates[n-1]) for p,n,c in plan["tables"][0]["rows"]])
    columns = {key: dict(role=role, type=kind, unit="N" if key=="force" else None)
               for key,role,kind in [("person","subject","category"), ("session","trial","integer"),
                                     ("given","condition","category"), ("force","outcome","number"),
                                     ("day","time","date")]}
    def fit(confirmed):
        ask = experiment.AnalyseExperiment(experiment="x",sheet="y",outcome="force",session="session",
                                           received="given",masking_confirmed=confirmed)
        return experiment.analyse(plan, frame, columns, ask, "2026-12-01T00:00:00+00:00")
    result = fit(True)
    assert result["tables"][-2]["rows"][0][0] == pytest.approx(28/17 / (8/17+1/25))
    assert "providers" not in fit(False)


def test_standardized_difference_matches_direct_weights(tmp_path):
    rows = [(f"{g}-{arm}-{i}",g,arm,i+arm*effect) for g,n,effect in [("A",5,1),("B",10,4)]
            for arm in range(2) for i in range(n)]
    from dynamis_stats.research import provider
    fit = provider("research.standardize", "fixed-strata/v1", "N")
    out = fit(rows,bias_bound=.25)
    assert out["estimate"] == pytest.approx(3)
    assert out["se"]**2 == pytest.approx((2*2.5/5 + 4*2*(110/12)/10)/9)
    assert out["sensitivity"][0] == pytest.approx(out["interval"][0]-.25)
    for bad in (rows[2:], rows + rows[:1]):
        with pytest.raises(ValueError):
            fit(bad,bias_bound=.25)


def test_irregular_grid_known_mode_and_refusals():
    from dynamis_stats.research import provider
    fit = provider("research.fpca", "trapezoid/v1", "s", "N")
    grid = [0,.1,.3,.4]
    rows = [(str(i),t,100+i*t) for i in range(8) for t in grid]
    result = fit(rows,maximum_gap=.2)
    assert result["fraction"] == pytest.approx(1)
    assert result["mode"] == pytest.approx([t/(.15*.1**2+.15*.3**2+.05*.4**2)**.5 for t in grid])
    assert result["scores"][0]*result["mode"][-1] == pytest.approx(-1.4)
    for invalid in (rows[:-1], rows + rows[:1], [(p,t,1) for p,t,y in rows]):
        with pytest.raises(ValueError):
            fit(invalid,maximum_gap=.2)
    with pytest.raises(ValueError, match="gap"):
        fit(rows,maximum_gap=.1)


def test_exposure_against_independent_batch_regression():
    import numpy as np
    from dynamis_science.lab.dynamic import exposure_filter
    days = np.arange(12)
    dose = (days % 3).astype(float)
    y = np.cos(days)
    rows = [(int(d),int(d),"dose",float(u),None) for d,u in zip(days,dose)]
    rows += [(int(d),int(d),"force",float(v),.5) for d,v in zip(days,y)]
    result = exposure_filter(rows,12,3,1)
    design = np.array([sum(dose[:d]*np.exp(-(d-days[:d])/3)) for d in days])
    noise = np.exp(-abs(days[:,None]-days)/3)+.25*np.eye(12)
    weights = np.linalg.solve(noise,design)
    variance = 1/(1+weights@design)
    assert result["coefficient"]["mean"] == pytest.approx(variance*(weights@y))
    assert result["coefficient"]["variance"] == pytest.approx(variance)
    assert exposure_filter(rows+[(2,13,"force",999,.5)],12,3,1) == result
    with pytest.raises(ValueError,match="Missing daily"):
        exposure_filter(rows[1:],12,3,1)


def test_robust_count_matches_independent_quantile_bound():
    from scipy.stats import norm
    from math import pi
    from dynamis_science.lab.mechanics import compare
    twin = dict(model="synthetic-ou/1",forecast=dict(force=dict(unit="N",mean=600,variance=400)))
    cap = float(2.5*norm.ppf(.95,loc=600,scale=20)*.4/pi)
    result = compare(twin,5,77,impulse_cap=cap)["robust"]
    assert result["count"] == 2
    assert [o["feasible"] for o in result["options"]] == [True,True,False,False,False]
    assert result["confirmation_seed"] != 78
    with pytest.raises(ValueError,match="No count"):
        compare(twin,5,77,impulse_cap=1.)


def test_workflow_preview_freeze_replay_and_export(tmp_path):
    from dynamis_science.lab.studio.__main__ import Studio
    import zipfile
    lab,digest = sheet(tmp_path,[("A",0,1),("B",10,2)],["study"],["mean","se"])
    studio = Studio(lab.store.folder)
    run = dict(method="synthesis",study="study",estimate="mean",standard_error="se",independent_studies=True)
    request = dict(question="Does pooling depend on tau?",handoff="Compare fixed tau variants",
                   steps=[dict(sheet=digest,run=run | dict(heterogeneity=i)) for i in (0,2)])
    def ask(**kwargs):
        return studio.post("research", dict(do="ask",capability="workflow",request=request,**kwargs))
    preview = ask()
    assert not lab.store.history("workflow/")
    with pytest.raises(Refusal):
        ask(keep=True,preview="changed")
    assert not lab.store.history("workflow/")
    saved = ask(keep=True, preview=preview["preview"])
    assert lab.call("workflow",request)["digest"] == saved["digest"]
    assert lab.call("replay",dict(digest=saved["digest"]))["matches"]
    assert len(saved["nodes"]) == 2
    review = studio.post("research",dict(do="review_workflow",request=request))
    assert "multiplicity" in review["cautions"][-1]
    with pytest.raises(Refusal,match="review changed"):
        lab.execute_workflow_review(review | dict(cautions=[]))
    import copy
    browser = copy.deepcopy(review)
    browser["inputs"]["steps"][0]["run"]["heterogeneity"] = 0
    browser["inputs"]["steps"][0]["run"]["independent_studies"] = 1
    with pytest.raises(Refusal,match="review changed"):
        lab.execute_workflow_review(browser)
    browser["inputs"]["steps"][0]["run"]["independent_studies"] = True
    reviewed = studio.post("research",dict(do="execute_workflow_review",review=browser))
    assert reviewed == saved
    assert lab.store.events()[0]["actor"] == "local-agent"
    request["steps"][0] = dict(sheet=digest,run=dict(method="describe",columns=["mean"]))
    with pytest.raises(Refusal, match="changed"):
        ask(keep=True,preview=preview["preview"])
    updated = ask(keep=True,preview=ask()["preview"])
    assert [node["method"] for node in updated["nodes"]] == ["describe","synthesis"]
    assert lab.call("replay",dict(digest=updated["digest"]))["matches"]
    target=tmp_path/"workflow.zip"
    lab.call("export",dict(digest=saved["digest"],path=str(target)))
    with zipfile.ZipFile(target) as archive:
        assert b"Compare fixed tau" in archive.read("summary.md")
        assert f"objects/sheet-{digest}.json" in archive.namelist()


def test_twin_sheet_and_cutoff_replay(tmp_path):
    lab = Lab(tmp_path/"lab")
    source = tmp_path/"channels.csv"
    lines = ["person,day,known,dose,force,velocity"]
    for i in range(12):
        lines += [f"A,{i},{i},{i%3},,", f"A,{i},{i},,{600+i},", f"A,{i+.2},{i+.5},,,1.01"]
    source.write_text("\n".join(lines))
    columns = dict(person=dict(type="category",role="subject"),day=dict(type="number",unit="day",role="time"),
        known=dict(type="number",unit="day"),dose=dict(type="number",unit="ratio"),
        force=dict(type="number",unit="N"),velocity=dict(type="number",unit="m/s"))
    digest = lab.call("add_sheet",dict(path=str(source),name="Channels",columns=columns,origin="SYNTHETIC"))["digest"]
    run = dict(method="exposure_twin",participant="A",known_day="known",daily_dose="dose",force_n="force",
        velocity_m_s="velocity",cutoff_day=12,decay_days=3,coefficient_prior_sd=1,force_reference=600,
        force_per_latent_unit=20,force_noise_sd=10,velocity_reference=1,velocity_per_latent_unit=.1,
        velocity_noise_sd=.08,calibration_record="Synthetic fixture")
    result = lab.call("analyse",dict(sheet=digest,run=run))
    assert len(result["tables"][-1]["rows"]) == 24
    assert lab.call("replay",dict(digest=result["digest"]))["matches"]
