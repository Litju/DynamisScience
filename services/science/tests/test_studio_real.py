"""The real studies screen, on made-up snapshots of the same shape. It must be right, and it must not write."""
import hashlib
import json

import polars as pl
import pytest

from dynamis_science.lab.response import Refusal
from dynamis_science.lab.studio.__main__ import Studio


def snapshot(root, name, source, tables):
    folder = root / "snapshots" / name
    folder.mkdir(parents=True)
    for table, frame in tables.items():
        frame.write_parquet(folder / f"{table}.parquet")
    sums = {f"{t}.parquet": hashlib.sha256((folder / f"{t}.parquet").read_bytes()).hexdigest() for t in tables}
    (folder / "snapshot.json").write_text(json.dumps(dict(id=name, label=name, generated_at="2026-01-01", checksums=sums, admission=dict(status="ADMITTED_WITH_WARNINGS"),
                                                          source=dict(id=source, attribution="Made up"), metric_definitions=[dict(known_limitations=["A limit"])])), "utf-8")
    return folder


@pytest.fixture
def ask(tmp_path, monkeypatch):
    root = tmp_path / "private"
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(root))
    people = pl.DataFrame(dict(subject_id=["A", "B", "C"], display_id=["P01", "P02", "P03"], participant_folder=["secret-1990"] * 3))
    jumps = pl.DataFrame([dict(subject_id=s, occasion=o, cmj_height_cm=v, isometric_relative_peak_force_n_kg=1.0, back_squat_relative_kg_kg=9.0 if bad else 1.5, quarantined_fields=["back_squat_relative_kg_kg"] if bad else ["body_mass_kg"])
                          for s, o, v, bad in [("A", 1, 30.0, False), ("A", 2, 32.0, True), ("B", 1, 40.0, False), ("B", 2, 44.0, False), ("C", 1, 50.0, False)]])
    sprints = pl.DataFrame([dict(subject_id=s, occasion=1, phase=p, sprint_20m_s=v) for s, p, v in [("A", "PRE", 3.2), ("A", "POST", 3.1), ("B", "PRE", 3.0), ("B", "POST", 3.0)]])
    snapshot(root, "DS-1", "SRC-MENDELEY-6P99569X66", dict(subjects=people, cmj_occasions=jumps, sprint_trials=sprints))
    trials = pl.DataFrame([dict(subject_id=s, activity="Walking", trial_number=n, trial_id=f"{s}-{n}", fz_peak_n=900.0, fz_peak_over_metadata_weight=v, quality_flags=["MISSING_FORCE_PLATE"] if n == 1 else [])
                           for s, n, v in [("A", 1, 1.0), ("A", 2, 2.0), ("A", 3, 3.0), ("B", 1, 4.0)]])
    force = pl.DataFrame([dict(trial_id="A-1", plate=p, time_s=i / 1000, fz_n=(900.0 if i == 505 else 100.0) if 400 <= i <= 600 and p == "6" else float("nan") if i == 3 else 1.0) for p in ("6", "8") for i in range(1000)])
    watch = pl.DataFrame([dict(trial_id="A-1", placement="wrist", timestamp_ms=1e12 + 10.0 * i, magnitude_g=5.0 if i == 7 else 0.1) for i in range(50)])
    snapshot(root, "DS-2", "SRC-ZENODO-17376717", dict(subjects=people, signal_trials=trials, force_signals=force, imu_signals=watch, imu_trials=pl.DataFrame(dict(subject_id=["A"], activity=["Walking"], placement=["wrist"], accel_peak_g=[5.0]))))
    studio = Studio(tmp_path / "lab")
    return lambda **body: studio.post("research", dict(do="real", **body))


def test_the_studies_are_read_and_nothing_is_written(ask, tmp_path):
    before = {p: p.stat().st_mtime_ns for p in (tmp_path / "private").rglob("*")}
    assert [s["key"] for s in ask(action="studies")["studies"]] == ["sprint", "force"]
    jump = ask(action="measure", study="sprint", measure="jump")
    assert (jump["effect"]["mean"], jump["effect"]["n"]) == (3.0, 2)            # the third person has no second occasion
    assert jump["effect"]["low"] == pytest.approx(3 - 12.706 * 1, abs=.01)      # t with one degree of freedom, standard error 1
    assert jump["people"][2]["values"] == [50.0, None]
    squat = ask(action="measure", study="sprint", measure="squat")
    assert squat["people"][0]["values"] == [1.5, None] and "1 values were quarantined" in squat["notes"][0]
    assert ask(action="measure", study="sprint", measure="priming")["effect"]["mean"] == pytest.approx(-.05)
    peak = ask(action="measure", study="force", measure="peak")
    assert peak["groups"][0]["mean"] == 3.0 and peak["groups"][0]["n"] == 2      # persons count, not trials
    trial = ask(action="trial")
    assert trial["partial"] and max(v for v in trial["plates"][0]["values"] if v is not None) == trial["plates"][0]["peak"] == 900
    assert trial["start"] == pytest.approx(.3) and trial["end"] == pytest.approx(.7) and max(trial["watch"][0]["values"]) == 5
    assert "secret" not in json.dumps([jump, peak, trial], allow_nan=False)
    assert before == {p: p.stat().st_mtime_ns for p in (tmp_path / "private").rglob("*")}


def test_a_changed_file_or_unknown_request_is_refused(ask, tmp_path, monkeypatch):
    for body in (dict(action="measure", study="x", measure="jump"), dict(action="measure", study="sprint", measure="peak"), dict(action="trial", trial="nobody"), dict(action="delete")):
        with pytest.raises(Refusal):
            ask(**body)
    with (tmp_path / "private/snapshots/DS-1/cmj_occasions.parquet").open("ab") as file:
        file.write(b"x")
    with pytest.raises(Refusal, match="admitted"):
        ask(action="measure", study="sprint", measure="jump")
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(tmp_path / "empty"))
    assert ask(action="studies") == {"studies": []}
