"""RES-1077 Fixed pattern-mixture shifts. See docs/lab/mi-delta.md."""
import numpy as np
import polars as pl
import pytest

from dynamis_science.lab.response import Refusal
from scripts.qualify_gaps import COLUMNS, ask

OPTIONS = dict(outcome="y", terms=["x"], copies=20, outcome_shift=2.)


def sample(seed=132):
    gen = np.random.default_rng(seed)
    x = gen.normal(size=120)
    y = 3*x + gen.normal(size=len(x))
    missing = gen.random(len(x)) < np.where(x > 0, .4, .1)
    return pl.DataFrame(dict(who=[f"P{i}" for i in range(len(x))], x=x,
                             y=[None if miss else v for v, miss in zip(y, missing)]))


@pytest.mark.parametrize("seed", range(132, 137))
def test_delta_matches_projection_of_missingness(seed):
    data = sample(seed)
    base = ask(data, method="imputed", **(OPTIONS | dict(outcome_shift=None)))
    changed = ask(data, method="imputed", **OPTIONS)
    assert changed["tables"][:3] == base["tables"]
    x = data["x"].to_numpy()
    x = x-x.mean()
    projection = (x @ data["y"].is_null().to_numpy()) / (x @ x)
    low, middle, high = changed["tables"][3]["rows"]
    assert middle[1:] == base["tables"][0]["rows"][0][:4]
    for row in (low, high):
        assert row[2] == pytest.approx(middle[2] + row[0]*projection, abs=1e-10, rel=0)
        assert row[3] < row[2] < row[4]


def test_delta_needs_missing_outcomes():
    frame = sample().rename({"x": "y", "y": "x"})
    with pytest.raises(Refusal, match="missing outcomes"):
        ask(frame, method="imputed", **OPTIONS)


def test_delta_interfaces(tmp_path):
    from test_extension_routes import check_interfaces
    frame = sample()
    check_interfaces(tmp_path, "imputed", {k: COLUMNS[k] for k in frame.columns}, frame.rows(), OPTIONS)
