"""A legacy trial name may not join separated clocks with conflicting metadata."""
import polars as pl
import pytest

from dynamis_science.lab.recordings import waveform
from dynamis_science.lab.response import Refusal


def legacy(extra, role=None, unit=None):
    frame = pl.DataFrame(dict(athlete=["A"]*4, attempt=["3"]*4,t=[1.,2.,8.,9.],force=[1.,2.,9.,10.],**extra))
    columns = dict(athlete=dict(type="category",role="subject"),attempt=dict(type="category",role="trial"),
                   t=dict(type="number",role="time",unit="s"),force=dict(type="number",role="outcome",unit="N"))
    columns.update({key:dict(type="number" if unit else "category",role=role,unit=unit) for key in extra})
    return waveform(frame,columns,"3",0,"sheet",None)


@pytest.mark.parametrize("field",["subject_id","session_id","trial_id","instrument_id","protocol_id"])
@pytest.mark.parametrize("later",["2"," ",None])
def test_inconsistent_or_missing_legacy_metadata(field,later):
    with pytest.raises(Refusal):
        legacy({field:["1","1",later,later]})


def test_one_legacy_scope_and_unique_roles():
    with pytest.raises(Refusal):
        legacy(dict(session_id=[" "]*4))
    assert legacy(dict(session_id=["1"]*4))["count"]==4
    with pytest.raises(Refusal):
        legacy(dict(extra_trial=["x"]*4),role="trial")
    with pytest.raises(Refusal):
        legacy(dict(other_time=[1.,2.,3.,4.]),role="time",unit="s")
