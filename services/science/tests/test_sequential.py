"""Two-period causal contrast, independent perturbation oracle and admission regressions."""
from itertools import product
from math import sqrt

import polars as pl
import pytest

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal
from dynamis_science.lab.sequential import estimate
from test_panel_trace_routes import alike


def balanced():
    rows = []
    for x, a, l, b in product(range(2), repeat=4):
        for noise in (-2, -1, 0, 1, 2, None):
            y = None if noise is None else 2*x + a + 2*l + 1.5*b + a*b + noise
            rows.append((str(len(rows)), str(x), a, str(l), b, int(y is not None), y))
    return rows


def functional(rows, index, perturbation):
    # Independent finite-population integral, directly summing over covariate paths.
    def mass(x, a=None, l=None, b=None, measure=False):
        result = 0.
        for i, (_, xi, ai, li, bi, r, y) in enumerate(rows):
            if xi != x or a not in (None, ai) or l not in (None, li):
                continue
            if b is not None and (bi != b or not r):
                continue
            result += (1 + (perturbation if i == index else 0)) * (y if measure else 1)
        return result
    return sum((2*d-1) * mass(x)/(len(rows)+perturbation) * mass(x,d,l)/mass(x,d)
               * mass(x,d,l,d,True)/mass(x,d,l,d) for x,l,d in product("01","01",range(2)))


def test_sequential_mass_derivative_and_missing_sensitivity():
    rows = balanced()
    fit = estimate(rows, 4., .5)
    assert fit == estimate(rows[::-1], 4., .5)
    assert fit["estimate"] == pytest.approx(3.5, abs=1e-10)
    for d, g, weighted, missing, n, ess, largest in fit["regimes"]:
        assert [g, weighted, missing, n, ess, largest] == pytest.approx(
            [2 + 3.5*d, 2 + 3.5*d, 1/6, 20, 20, 4.8], abs=1e-10)
    h = .0001
    gradient = [(functional(rows, i, h) - functional(rows, i, -h))/(2*h) for i in range(len(rows))]
    expected = sqrt(sum(x*x for x in gradient)*len(rows)/(len(rows)-1))
    assert fit["influence_se"] == pytest.approx(expected, abs=1e-7)
    from scipy.stats import t
    critical = t.ppf(.975, len(rows)-1)
    assert fit["sensitivity"] == pytest.approx([3.5 + sign*(4/3+.5+critical*error)
                                               for sign, error in zip((-1, 1), fit["endpoint_se"])])


def test_literal_participant_deletions():
    from statistics import mean
    rows = balanced()
    rows.extend([(str(i+96), *row[1:]) for i, row in enumerate(balanced())])
    rows.pop(0)
    fit = estimate(rows, 4., 0.)
    deleted = [estimate(rows[:i] + rows[i+1:], 4., 0.) for i in range(len(rows))]
    for sign, expected in zip((0, -1, 1), [fit["se"], *fit["endpoint_se"]]):
        values = [d["estimate"] + sign*4*sum(row[3] for row in d["regimes"]) for d in deleted]
        centre = mean(values)
        n = len(values)
        assert sqrt((n-1)/n*sum((v-centre)**2 for v in values)) == pytest.approx(expected, abs=1e-9)


def test_sequential_refuses_unidentified_designs():
    rows = balanced()
    with pytest.raises(Refusal, match="one record"):
        estimate(rows + rows[:1], 0., 0.)
    with pytest.raises(Refusal, match="overlap"):
        estimate([r for r in rows if r[2]], 0., 0.)
    with pytest.raises(Refusal, match="support"):
        estimate(rows[2:], 0., 0.)
    with pytest.raises(Refusal, match="Retention"):
        estimate([(*rows[0][:6], None), *rows[1:]], 0., 0.)


def test_sequential_sheet(tmp_path):
    names = ["person", "x", "a", "l", "b", "retained", "y", "start", "middle", "next", "end"]
    frame = pl.DataFrame([(*row, 0, 1, 2, 3) for row in balanced()], schema=names, orient="row")
    cols = {name: dict(type="integer", role=None, unit="day" if name in names[7:] else None) for name in names}
    for c in ("person", "x", "l"):
        cols[c]["type"] = "category"
    cols["person"]["role"] = "subject"
    cols["y"].update(type="number", unit="N")
    config = dict(method="sequential", baseline_stratum="x", treatment="a", intermediate_stratum="l",
                  second_treatment="b", outcome="y", retention="retained", first_time="start",
                  intermediate_time="middle", second_time="next", follow_up_time="end",
                  question="Compare two training decisions", eligibility="All in cohort", time_zero="Day zero",
                  follow_up="Day three", adjustment_rationale="Earlier state affects the next decision",
                  intervention_definition="Load versus rest", causal_graph="X -> A -> L -> B -> Y",
                  bias_bound=0., missing_outcome_bound=4., baseline_precedes_treatment=True,
                  sequential_assumptions_reviewed=True)

    def run(data, **kwargs):
        request = analyse.Analyse(sheet="example", run=config | kwargs)
        return analyse.run(data, cols, request.run)

    assert run(frame)["tables"][0]["rows"][0][0] == pytest.approx(3.5)
    with pytest.raises(Refusal, match="ordered"):
        run(frame.with_columns(next=pl.lit(0)))
    with pytest.raises(Refusal, match="Missing"):
        run(frame.with_columns(l=pl.lit(None)))
    with pytest.raises(Refusal, match="Confirm"):
        run(frame, sequential_assumptions_reviewed=False)

    import json
    import subprocess
    import sys
    from dynamis_science.lab.lab import Lab
    from dynamis_science.lab.studio import research

    path = tmp_path / "panel.csv"
    frame.write_csv(path)
    folder = tmp_path / "workspace"
    lab = Lab(folder)
    sheet = lab.call("add_sheet", dict(path=str(path), name="Follow-up", origin="SYNTHETIC", columns=cols))
    req = dict(sheet=sheet["digest"], run=config)
    body = dict(capability="analyse", request=req)
    preview = research.ask(lab, body)
    saved = research.ask(lab, dict(body, keep=True, preview=preview["preview"]))
    reviewed = lab.execute_workflow_review(lab.review_workflow(dict(question=config["question"], steps=[req])))
    cli = subprocess.check_output([sys.executable, "-B", "-X", "utf8", "-m", "dynamis_science.lab",
                                   str(folder), "analyse", json.dumps(req)], timeout=60)
    assert saved["tables"] == preview["tables"] == run(frame)["tables"]
    alike(json.loads(cli)["tables"], saved["tables"])
    assert reviewed["tables"] == [dict(t, title="1. " + t["title"]) for t in saved["tables"]]
    assert Lab(folder).call("replay", dict(digest=saved["digest"]))["matches"]
