from itertools import product
from math import prod

import polars as pl
import pytest

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal


def oracle(n):
    # Exhaust ordered histories and every possible policy, without grouping by count.
    outcomes = list(product([0, 1], repeat=n))
    value = []
    for choices in product([0, 1], repeat=len(outcomes)):
        total = 0.
        for sequence, action in zip(outcomes, choices):
            for state, prior, q in [(0, .4, .2), (1, .6, .8)]:
                total += prior*prod(q if x else 1-q for x in sequence)*10*(action == state)
        value.append(total)
    return max(value)-6


def test_value_against_all_policies():
    cols = dict(state=dict(type="category"), action=dict(type="category"), p=dict(type="number"),
                q=dict(type="number"), reward=dict(type="number", unit="points"))
    columns = {name:dict({"unit":None, "role":None}, **spec) for name, spec in cols.items()}
    rows = [(str(i), str(j), [.4,.6][i], [.2,.8][i], float(10*(i == j))) for i,j in product(range(2), repeat=2)]
    config = dict(method="measurement_value", state="state", alternative="action", prior_probability="p",
                  positive_probability="q", utility="reward", cost_per_reading=.5, maximum_readings=6,
                  seed=108000001, draws=65536, decision_model_reference="Synthetic matching utility",
                  measurement_reference="Specified binary law", independent_given_fixed_state=True,
                  model_qualification_reviewed=True)

    def run(values, **changes):
        frame = pl.DataFrame(values, schema=list(cols), orient="row")
        request = analyse.Analyse(sheet="x", run=config | changes)
        return [t["rows"] for t in analyse.run(frame, columns, request.run)["tables"]]

    schedules, limits = run(rows)
    assert limits[0][:2] == pytest.approx([6,4], abs=1e-10)
    for n, gross, cost, net, simulated, se in schedules:
        if n <= 2:
            assert abs(gross-oracle(n)) < 1e-10
        assert abs(gross-simulated) <= 5*se+1e-10
        assert net == gross-.5*n and cost == .5*n
        assert (schedules[max(n-1,0)][1]-1e-10) <= gross <= 4+1e-10
    for q, expected in [([.5,.5],0), ([0.,1.],4)]:
        alternative = [(s,a,p,q[int(s)],u) for s,a,p,_,u in rows]
        assert [r[1] for r in run(alternative)[0][1:]] == pytest.approx([expected]*6, abs=1e-10)
    with pytest.raises(Refusal, match="reviewed"):
        run(rows, model_qualification_reviewed=False)
    with pytest.raises(Refusal, match="agree"):
        run(rows[:-1]+[("1","1",.7,.8,10.)])
    with pytest.raises(Refusal, match="complete"):
        run(rows+[("2","1",.3,.8,10.)])
