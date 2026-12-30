from itertools import combinations, permutations, product
import polars as pl
import pytest

from dynamis_science.lab import analyse
from dynamis_science.lab.backdoor import adjustment
from dynamis_science.lab.response import Refusal


def oracle(edges):
    def paths(start, end):
        for k in range(3):
            for middle in permutations(sorted(set("XYZU")-{start,end}), k):
                yield (start, *middle, end)

    def forward(a,b):
        return any(all(edge in edges for edge in zip(path,path[1:])) for path in paths(a,b))

    if any(forward(b,a) for a,b in edges) or forward("Y","X") or forward("X","Z") or forward("Y","Z"):
        return False
    for path in paths("X","Y"):
        if (path[1],"X") not in edges:
            continue
        if not all((a,b) in edges or (b,a) in edges for a,b in zip(path,path[1:])):
            continue
        for a,b,c in zip(path,path[1:],path[2:]):
            collider = (a,b) in edges and (c,b) in edges
            if (collider and b!="Z" and not forward(b,"Z")) or (not collider and b=="Z"):
                break
        else:
            return False
    return True


def test_path_oracle():
    for choices in product(range(3),repeat=6):
        edges = {(a,b) if k==1 else (b,a) for (a,b),k in zip(combinations("XYZU",2),choices) if k}
        if not set("XYZ") <= {n for edge in edges for n in edge}:
            continue
        try:
            adjustment(",".join(a+"->"+b for a,b in sorted(edges)), "treatment","outcome","baseline")
            valid = True
        except Refusal:
            valid = False
        assert valid == oracle(edges), edges


@pytest.mark.parametrize("text", ["Z -> X, Z -> Y, Z -> X","X->Y, Z ->", "Z->X,Y->X",
                                  "A->X,A->Z,B->Z,B->Y,X->Y","A->X,A->C,B->C,B->Y,C->Z,X->Y"])
def test_bad_graph(text):
    with pytest.raises(Refusal):
        adjustment(text, "a","b","c")


FIELDS = dict(person=dict(type="category", role="subject", unit=None), z=dict(type="category", role=None, unit=None),
              x=dict(type="integer", role=None, unit=None), y=dict(type="number",unit="N",role="outcome"))
OPTIONS = dict(question="Contrast X at the registered follow-up", eligibility="All enrolled",
               time_zero="First allocation", follow_up="Day 14", adjustment_rationale="Baseline stratum precedes treatment",
               baseline_stratum="z", treatment="x", outcome="y", bias_bound=.5, baseline_precedes_treatment=True)
GRAPH = "Z -> X, Z -> Y, X -> Y"


def sample():
    rows = [(str(100*z+50*x+j),str(z),x,10*z+2*x+j%5) for z,x,j in product(range(2),range(2),range(50))]
    return pl.DataFrame(rows,schema=list(FIELDS),orient="row")


@pytest.mark.parametrize("method",["standardize","aipw"])
def test_assumptions_do_not_change_estimates(method):
    options = OPTIONS | dict(method=method)
    if method == "aipw":
        options.update(split_seed=32,assignment_mechanism="Baseline assignment",bias_rationale="Fixed before looking")
    def run(**extra):
        return analyse.run(sample(), FIELDS, analyse.Analyse(sheet="s",run=options|extra).run)
    original = run()
    checked = run(adjustment_graph=GRAPH)
    assert original["tables"] == checked["tables"][:-2]+checked["tables"][-1:]
    assert checked["adjustment_graph"]["mapping"] == dict(X="x",Y="y",Z="z")
    if method == "standardize":
        assert checked["tables"][0]["rows"][0][0] == pytest.approx(2.)
    with pytest.raises(Refusal,match="back-door"):
        run(adjustment_graph=GRAPH+", U->X, U->Y")
