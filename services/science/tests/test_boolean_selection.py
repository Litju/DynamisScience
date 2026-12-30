import polars as pl
import pytest

from dynamis_science.lab import sheets
from dynamis_science.lab.response import Refusal


def select(value,op="is"):
    cond = sheets.Condition(column="flag",op=op,value=value)
    frame = pl.DataFrame({"flag":[True,False,None]})
    return frame.filter(sheets.condition(cond,{"flag":{"type":"boolean"}}))["flag"].to_list()


@pytest.mark.parametrize("value",["false","no","0",False,0])
def test_false_is_not_truthy_text(value):
    assert select(value)==[False]
    assert select([value],"in")==[False]
    assert select([value],"not_in")==[True]


@pytest.mark.parametrize("value",["true","YES","1",True,1])
def test_true(value):
    assert select(value)==[True]


@pytest.mark.parametrize("value",["unknown","off","",2,.5])
def test_unknown_boolean_is_never_a_cohort(value):
    with pytest.raises(Refusal):
        select(value)
    with pytest.raises(Refusal):
        select(["yes",value],"in")
