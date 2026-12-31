from bisect import bisect_right

import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal
from dynamis_science.lab.studio.research import distribution


def test_profile_uses_complete_revision_and_never_bins_numeric_subjects(tmp_path):
    lab = Lab(tmp_path / "lab")
    path = tmp_path/"readings.csv"
    path.write_text("id,height\n"+"".join(f"{i%10},{i}\n" for i in range(39))+"9,\n")
    request = dict(path=str(path),name="Measurements",origin="SYNTHETIC",rights="Synthetic",
                   columns=dict(id=dict(type="integer",role="subject"),height=dict(type="number",unit="cm")))
    first = lab.call("add_sheet",request)["digest"]
    def profile(d,c):
        return distribution(lab,dict(sheet=d,column=c),lambda _:None)
    out = profile(first,"height")
    assert (out["present"],out["missing"],out["rows"]) == (39,1,40)
    assert len(out["bins"])==12
    counts = [0]*12
    for i in range(39):
        counts[bisect_right([38*j/12 for j in range(1,12)],i)] += 1
    assert counts == [v[2] for v in out["bins"]]
    ids = profile(first,"id")
    assert ids["distinct"]==10 and not ids["bins"]
    path.write_text("id,height\n"+"".join(f"{i%10},42\n" for i in range(512)))
    second = lab.call("add_sheet",request)["digest"]
    assert profile(second,"height")["bins"]==[[42.,42.,512]]
    assert profile(first,"height")==out
    with pytest.raises(Refusal):
        profile(second,"absent")
