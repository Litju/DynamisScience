from types import SimpleNamespace

import polars as pl

from dynamis_science.lab.studio.estimates import estimates
from scripts.qualify_general import ask


def test_pooling_uses_hartung_knapp_bounds_and_never_the_adjacent_se():
    run = dict(method="random_effects", study="who", estimate="y", standard_error="se", independent_studies=True)
    frame = pl.DataFrame(dict(who=list("abcdefgh"), y=[1., 2., 4., 2., 3., 4., 1., 2.], se=[.2] * 8))
    tables = ask(frame, **run)
    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *_: {"columns": {"y": {"unit": "cm"}}}))
    result = dict(sheet="s", method="random_effects", request=dict(run=run), tables=tables)
    figure = estimates(lab, result)
    mean, se, low, high, _ = tables[0]["rows"][0]
    assert figure["unit"] == "cm" and figure["interval"] == "Hartung-Knapp"
    assert figure["items"] == [dict(v=mean, low=low, high=high, name="Average effect", day=None)]
    assert estimates(lab, result | dict(withdrawn=["old"])) is None
    tables[0]["rows"][0] = [mean, se, None, None, None]
    withheld = estimates(lab, result)
    assert withheld["level"] is None and withheld["items"][0]["low"] is None
    tables[0]["head"][2] = "Unrelated"
    assert estimates(lab, result) is None
