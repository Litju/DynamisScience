from datetime import date

import polars as pl
import pytest
from pydantic import ValidationError

from dynamis_science.lab import experiment
from scripts.qualify_carryover import study


def test_conduct_gate_and_corner_refits():
    options = dict(name="Crossover", question="Does B change force?", design="crossover",
                   persons=[f"P{i}" for i in range(8)], conditions=["A","B"], unit="N",
                   outcome="force", masking="assessor", noise=2, between=3, smallest=3, carryover_bound=2,
                   washout_days=5, rest="Five days apart", measurement_dates=[date(2027,1,1),date(2027,1,7)])
    with pytest.raises(ValidationError, match="hierarchical crossover"):
        experiment.RegisterExperiment(**options)
    q = experiment.RegisterExperiment(**options, population_prior_sd=5)
    plan = dict(request=q.model_dump(mode="json"), **experiment.register(q))
    assert "period-two" in plan["analysis"]
    frame = pl.DataFrame([dict(person=p, session=n, given=c, force=100+int(p[1:])*(c=="B"),
                               day=q.measurement_dates[n-1]) for p,n,c in plan["tables"][0]["rows"]])
    columns = {key: dict(role=role, type=kind, unit="N" if key=="force" else None)
               for key,role,kind in [("person","subject","category"), ("session","trial","integer"),
                                     ("given","condition","category"), ("force","outcome","number"),
                                     ("day","time","date")]}
    def run(confirmed):
        request = experiment.AnalyseExperiment(experiment="x",sheet="y",outcome="force",session="session",
                                               received="given",masking_confirmed=confirmed)
        return experiment.analyse(plan, frame, columns, request, "2026-12-01T00:00:00+00:00")
    out = run(True)
    assert out["kept"] and "Assuming no carryover" in out["reading"]
    corners = out["tables"][-1]["rows"]
    assert len(corners) == 4
    for x,y,mu,lo,hi in corners:
        assert mu == pytest.approx((28-4*x+4*y)/(8+17/25))
        assert lo < mu < hi
    broken = run(False)
    assert not broken["kept"] and "providers" not in broken
    assert all("Period-two" not in t["title"] for t in broken["tables"])
    assert study(1, (2, -2), 8)["max_error"] < 1e-10
