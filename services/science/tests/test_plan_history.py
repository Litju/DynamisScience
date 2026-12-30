from copy import deepcopy

from dynamis_science.lab.studio.plan_history import comparison_tables


def test_frozen_contrast_uses_full_stored_interval_without_inference():
    plan = dict(name="B",percent=dict(mean=.126357,low95=-.1,high95=.6))
    body = dict(request=dict(reference="A"), result=dict(groups=[dict(group="Everyone",scenarios=[plan])],
                                                       athletes=[dict(athlete="P1",scenarios=[plan])]))
    old = deepcopy(body)
    group,person = comparison_tables("squad",body)
    assert group["rows"]==[["Everyone","B",.126357,-.1,.6]]
    assert person["rows"]==[["P1","B",.126357,-.1,.6]]
    assert body==old
    assert comparison_tables("squad",body|dict(withdrawn=["Earlier release"]))==[]
    del plan["percent"]["high95"]
    assert comparison_tables("squad",body)==[]


def test_frozen_rank_preserves_scale_and_probability_order():
    a = dict(athlete="A",mean=.5,low95=-.2,high95=.7,expected_rank=1.8,
             rank_low95=1,rank_high95=2,chance_top=.2)
    b = a|dict(athlete="B",expected_rank=1.2,chance_top=.8)
    saved = dict(request=dict(scale="mass",exponent=.67,top=1),outcomes=[dict(metric="IMTP",unit="N",athletes=[a,b])])
    table, = comparison_tables("rank",saved)
    assert "kg^0.67" in table["title"]
    assert [row[0] for row in table["rows"]]==["B","A"]
    assert table["rows"][0][-1]==.8
