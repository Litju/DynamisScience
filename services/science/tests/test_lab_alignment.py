"""Two clocks with a known affine signal and delayed measurements."""
import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


def test_alignment_audits_brackets_cutoff_and_trial(tmp_path):
    lab = Lab(tmp_path/"lab")
    path = tmp_path/"measurements.csv"
    path.write_text("""person,trial,event,known,force,speed
A,X,0,1,,3
A,X,1,1,80,
A,X,2,2,90,
A,X,2,4,,7
A,X,4,7,,11
A,Y,0,1,,42
B,X,0,1,,50
""")
    fields = dict(person=dict(type="category",role="subject"),trial=dict(type="category"),
                  event=dict(type="number",unit="s",role="time"),known=dict(type="number",unit="s"),
                  force=dict(type="number",unit="N"),speed=dict(type="number",unit="m/s"))
    sheet = lab.call("add_sheet",dict(path=str(path),name="Jump",origin="SYNTHETIC",columns=fields))
    run = dict(method="alignment",participant="A",trial_column="trial",trial_value="X",
               known_seconds="known",reference_signal="force",second_signal="speed",
               reference_source="Platform",second_source="Encoder",frame_and_sign="Up positive",
               synchronization_record="Bench pulse",correction_seconds=1,cutoff_seconds=5,
               maximum_gap_seconds=2,continuous_channels=True)

    def analyse(**changes):
        return lab.call("analyse",dict(sheet=sheet["digest"],run=run | changes))

    out = analyse()
    assert out["tables"][0]["rows"] == [[2,2,1,1]]
    assert out["tables"][1]["rows"] == [[1,80,3,1,2,1,1,0],[2,90,5,4,3,1,4,2]]
    assert lab.call("replay",dict(digest=out["digest"]))["matches"]
    for changes, reason in [
        (dict(cutoff_seconds=3),"two available"),(dict(maximum_gap_seconds=1),"gap limit"),
        (dict(correction_seconds=2),"clock correction"),(dict(continuous_channels=False),"continuous"),
        (dict(trial_value="Y"),"two available"),(dict(correction_seconds=-1),"clock correction")
    ]:
        with pytest.raises(Refusal,match=reason):
            analyse(**changes)
