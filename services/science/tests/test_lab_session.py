"""Roster columns the person matched by hand."""
import pytest

from dynamis_science.lab import synthetic
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


def test_roster_columns_matched_by_hand_are_used(tmp_path):
    files = synthetic.generate_squad(tmp_path, positions={"Winger": (2, 72, 41.0)})
    text = files["roster"].read_text("utf-8")
    files["roster"].write_text(text.replace("athlete", "who is it", 1), "utf-8")
    lab = Lab(tmp_path / "w")
    base = dict(name="x", origin="SYNTHETIC", **{k: str(files[k]) for k in ("exposures", "tests", "roster")})
    with pytest.raises(Refusal):
        lab.call("import_data", base)
    out = lab.call("import_data", dict(**base, roster_columns={"athlete": "who is it"}))
    assert lab.roster(out["digest"])["athlete"].to_list() == ["P01", "P02"]
