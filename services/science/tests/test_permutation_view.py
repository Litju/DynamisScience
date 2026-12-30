from types import SimpleNamespace

import numpy as np

from dynamis_science.lab.studio.panels import panels
from scripts.qualify_multimodal import COLUMNS, ask, traces


def test_permutation_null_quantiles_and_timing_do_not_share_limits():
    frame = traces(np.random.default_rng(135), [("A",1.)]*10+[("B",1.)]*10)
    run = dict(method="registered_curves",outcome="y",landmarks=["p1","p2"],by="g",
               maximum_gap=.02,draws=1000,landmark_error_bound=.01,
               exchangeable_people_reviewed=True,gaussian_grid=True)
    result = ask(frame,**run)
    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *_:dict(columns=COLUMNS)))
    body = result|dict(sheet="s",request=dict(run=run),method=run["method"])
    aligned,timing,null = panels(lab,body)
    assert aligned["level"]==.95 and timing["level"] is null["level"] is None
    assert len(null["points"])==101
    summary,distribution = body["tables"][-2:]
    for point,(q,x) in zip(null["points"],distribution["rows"],strict=True):
        assert point["x"]==q and point["estimate"]==x
        assert point["observation"]==summary["rows"][0][0]
    assert not panels(lab,body|dict(withdrawn=True))
