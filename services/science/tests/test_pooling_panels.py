"""Compare displayed held-out intervals and prior sensitivity with the provider tables."""
from types import SimpleNamespace

from dynamis_science.lab.studio.panels import panels
from test_shared_level import evaluate, sample, FIELDS, OPTIONS


def test_model_average_panels_preserve_mixture_quantiles():
    tables = evaluate(sample(641100,True))
    lab = SimpleNamespace(store=SimpleNamespace(get=lambda *_: dict(columns=FIELDS)))
    run = dict(method="bayesian_persons", held_out_person_flag="reserved", **OPTIONS)
    body = dict(request=dict(run=run),method=run["method"],sheet="s",tables=tables,
                model_version="shared-level-comparison/1")
    plots = panels(lab,body)
    assert len(plots)==6
    for point,row in zip(plots[1]["points"],tables[-5]["rows"],strict=True):
        assert point["estimate"]==row[3] and point["lower"] is point["upper"] is point["observation"] is None
    for plot,index in zip(plots[2:5],(4,-4,-2),strict=True):
        assert plot["unit"]=="N"
        for point,row in zip(plot["points"],tables[index]["rows"],strict=True):
            assert [point[k] for k in ("observation","estimate","lower","upper")]==row[2:6]
    assert not panels(lab,body|dict(withdrawn=True))
    assert not panels(lab,body|dict(tables=tables[:-1]))
