"""A join must fail before scoring incomplete or unrelated runs."""
import json

import pytest

from scripts.combine_studies import combine


def test_reject_wrong_source_and_duplicate_study_draws(tmp_path):
    folder = tmp_path / "synthetic-independent"
    folder.mkdir()
    source = folder / "independent-source.json"
    source.write_text(json.dumps(dict(study="independent", commit="a", tree="b")))
    with pytest.raises(ValueError, match="Wrong source"):
        combine(tmp_path, "independent", "a", "other")
    for i in range(3):
        (folder / f"independent.part{i}.jsonl").write_text(json.dumps(dict(case="no effect", seed=18003000)))
    with pytest.raises(ValueError, match="duplicated"):
        combine(tmp_path, "independent", "a", "b")
    assert not (tmp_path / "independent.json").exists()
