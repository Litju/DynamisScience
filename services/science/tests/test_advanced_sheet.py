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
