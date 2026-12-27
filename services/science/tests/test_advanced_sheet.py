import pytest
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


def sheet(tmp_path, rows, keys, numbers, unit="N"):
    source = tmp_path / "values.csv"
    source.write_text(",".join(keys + numbers) + "\n" + "\n".join(",".join(map(str, row)) for row in rows))
    lab = Lab(tmp_path / "workspace")
    columns = {key: dict(type="category", role="subject" if key == "person" else "note") for key in keys}
    columns.update({key: dict(type="number", unit=unit) for key in numbers})
    return lab, lab.call("add_sheet", dict(name="Measurements", origin="SYNTHETIC", path=str(source), columns=columns))["digest"]


def test_replicated_pairs(tmp_path):
    rows = [(f"P{i}", visit, 100, 100+i+offset) for i in range(8) for visit, offset in [("A",-1),("B",1)]]
    lab, digest = sheet(tmp_path, rows, ["person","visit"], ["x","y"])
    run = dict(method="paired_agreement", first_reading="x", second_reading="y", visit="visit")
    result = lab.call("analyse", dict(sheet=digest, run=run))
    assert result["tables"][1]["rows"][0] == [8, 2, 2, 5]
    assert result["tables"][0]["rows"][0][0] == 3.5
    assert lab.call("replay", dict(digest=result["digest"]))["matches"]


def test_synthesis(tmp_path):
    lab, digest = sheet(tmp_path, [("A", 0, 1), ("B", 10, 2)], ["study"], ["mean","se"])
    run = dict(method="synthesis", study="study", estimate="mean", standard_error="se")
    with pytest.raises(Refusal, match="independent"):
        lab.look("analyse", dict(sheet=digest, run=run))
    result = lab.call("analyse", dict(sheet=digest, run=run | dict(independent_studies=True)))
    assert result["tables"][0]["rows"][0][0] == 2
    assert result["providers"][0]["reference"]["method"] == "research.synthesis"


def test_agreement_rejects_unbalanced_duplicate_and_degenerate_pairs():
    from dynamis_stats.research import provider
    fit = provider("research.paired_agreement", "balanced-pairs/v1", "N")
    rows = [(str(i), str(j), 1, 4) for i in range(9) for j in range(2)]
    for invalid in [rows[:-1], rows + rows[:1], rows]:
        with pytest.raises(ValueError):
            fit(invalid)
