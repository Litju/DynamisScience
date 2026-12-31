"""Synthetic force admission, review binding, signal inspection and reconstruction."""
import base64

import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal

SPEC = dict(subject="id", session="visit", trial="attempt", clock="t", clock_unit="ms",
            channels=dict(force_left_n=dict(source="left", unit="kN"), force_right_n=dict(source="right", unit="N")),
            sampling_hz=1000, instrument="Test plate", protocol="Static", calibration="Synthetic scale",
            orientation="Vertical positive, zero unloaded")


def recording(tmp_path, times=(0, 1, 2, 3)):
    path = tmp_path / "plate.csv"
    path.write_text("id,visit,attempt,t,left,right\n" + "".join(
        f"007,01,003,{t},{.1 + i / 100},150\n" for i, t in enumerate(times)))
    return dict(path=str(path), force=SPEC)


@pytest.mark.parametrize("shift", [0, 600])
def test_recording_composite_identity(tmp_path, shift):
    lab = Lab(tmp_path / "workspace")
    request = recording(tmp_path)
    with (tmp_path / "plate.csv").open("a") as f:
        for subject, visit, force in [("007", "02", 170), ("008", "01", 190)]:
            for t in range(503):
                f.write(f"{subject},{visit},003,{shift+t},0.1,{force}\n")
    review = lab.call("read_file", request)["force"]
    assert len(review["trials"]) == 3
    sheet = lab.call("add_sheet", dict(request, name="Repeated", origin="SYNTHETIC",
                                       force_review=review["review"]))["digest"]
    with pytest.raises(Refusal, match="ambiguous"):
        lab.call("view_sheet", dict(sheet=sheet, waveform_trial="003"))
    key = dict(sheet=sheet, subject="007", session="02", trial="003")
    def view(**changes):
        return lab.call("view_sheet", dict(sheet=sheet, acquisition=key | changes, offset=500))["waveform"]
    page = view()
    assert page["acquisition"] == key
    assert page["count"] == 503 and len(page["rows"]) == 3
    assert page["rows"][0] == pytest.approx([(shift+500)/1000, 100, 170])
    assert view(subject="008", session="01")["rows"][0][-1] == 190
    for changes in [dict(sheet="a"*64), dict(subject="7"), dict(session=" "), dict(trial="03")]:
        with pytest.raises(Refusal):
            view(**changes)
    child = lab.call("change_sheet", dict(sheet=sheet, steps=[page["window_filter"]]))
    assert child["rows"] == 3 and child["parents"] == [sheet]
    assert lab.call("replay", dict(digest=child["digest"]))["matches"]

    path = tmp_path / "page.parquet"
    lab.call("export_sheet", dict(sheet=child["digest"], path=str(path)))
    import polars as pl
    assert pl.read_parquet(path).select("subject_id", "session_id", "trial_id").unique().rows() == [
        ("007", "02", "003")]


@pytest.mark.parametrize("bad", [" ", "x"*81])
def test_bad_session_identity(tmp_path, bad):
    lab = Lab(tmp_path / "workspace")
    request = recording(tmp_path)
    path = tmp_path / "plate.csv"
    path.write_text(path.read_text().replace(",01,", f",{bad},"))
    with pytest.raises(Refusal):
        lab.call("read_file", request)


def test_force_review_replay_and_waveform(tmp_path):
    lab = Lab(tmp_path / "workspace")
    request = recording(tmp_path)
    review = lab.call("read_file", request)["force"]
    assert review["trials"][0]["subject"] == "007"
    assert review["sampling_source"] == "declared"
    assert not lab.store.history()
    admission = dict(request, name="Plate", origin="SYNTHETIC", force_review=review["review"])
    with pytest.raises(Refusal, match="Review"):
        lab.call("add_sheet", admission | dict(force=SPEC | dict(protocol="Other")))
    saved = lab.call("add_sheet", admission)
    digest = saved["digest"]
    assert lab.store.get_blob(saved["made"]["sha256"]) == (tmp_path / "plate.csv").read_bytes()
    view = lab.call("view_sheet", dict(sheet=digest, waveform_trial="003"))["waveform"]
    assert view["channels"] == ["force_left_n", "force_right_n"]
    assert view["rows"][1] == pytest.approx([.001, 110, 150])
    assert lab.call("replay", dict(digest=digest))["matches"]
    recording(tmp_path, (0, 1, 2))
    with pytest.raises(Refusal, match="Review"):
        lab.call("add_sheet", admission)


@pytest.mark.parametrize("times", [(0, 1, 1), (0, 2, 1), (0, 5, 10), (0, "nan", 2)])
def test_recording_refuses_bad_clock_before_storage(tmp_path, times):
    lab = Lab(tmp_path / "workspace")
    with pytest.raises(Refusal):
        lab.call("read_file", recording(tmp_path, times))
    assert not lab.store.history()


def test_sample_clock_needs_rate(tmp_path):
    lab = Lab(tmp_path / "workspace")
    request = recording(tmp_path)
    with pytest.raises(Refusal, match="sampling rate"):
        lab.call("read_file", request | dict(force=SPEC | dict(clock_unit="sample", sampling_hz=None)))
    result = lab.call("read_file", request | dict(force=SPEC | dict(clock_unit="sample")))
    assert result["force"]["trials"][0]["t1"] == pytest.approx(.003)


def test_one_recording_accepts_supplied_identities_and_marks_estimated_rate(tmp_path):
    lab = Lab(tmp_path / "workspace")
    path = tmp_path / "single.csv"
    path.write_text("t,left,right\n0,.2,180\n2,.3,180\n4,.4,200\n")
    force = SPEC | dict(subject=None, session=None, trial=None, sampling_hz=None,
                        constants=dict(subject_id="s", session_id="v", trial_id="t"))
    result = lab.call("read_file", dict(path=str(path), force=force))["force"]
    assert result["sampling_source"] == "estimated_from_timestamps"
    assert result["sampling_hz"] == 500 and result["warnings"]
    assert result["trials"][0]["trial"] == "t"
    path.write_text("t,left,right\n0,.2,180\n2,30,180\n4,.4,200\n")
    with pytest.raises(Refusal, match="implausible"):
        lab.call("read_file", dict(path=str(path), force=force))

def test_studio_file_to_window_analysis_and_replay(tmp_path):
    from dynamis_science.lab.studio import research

    lab = Lab(tmp_path / "workspace")
    recording(tmp_path)
    raw = (tmp_path / "plate.csv").read_bytes()
    body = dict(file="plate.csv", data=base64.b64encode(raw).decode("ascii"))
    preview = research.from_file(lab, dict(body, capability="read_file", request=dict(force=SPEC)))
    request = dict(force=SPEC, force_review=preview["force"]["review"], name="Synthetic plate",
                   origin="SYNTHETIC", rights="Generated for test", allow_export=False)
    admitted = research.from_file(lab, dict(body, capability="add_sheet", request=request))
    sheet = admitted["digest"]
    result = research.ask(lab, dict(capability="view_sheet", request=dict(sheet=sheet, waveform_trial="003")))
    assert result["waveform"]["rows"][-1] == pytest.approx([.003, 130, 150])
    run = dict(method="trace", outcome="force_left_n", maximum_gap_seconds=.0011)
    analysis = dict(capability="analyse", request=dict(sheet=sheet, run=run))
    checked = research.ask(lab, analysis)
    saved = research.ask(lab, dict(analysis, preview=checked["preview"], keep=True))
    assert saved["tables"][0]["rows"][0][-1] == pytest.approx(.345)
    assert research.result(lab, saved["digest"])["tables"] == saved["tables"]
    ledger = research.records(lab, dict(digest=saved["digest"]))["details"]
    assert [item["digest"] for item in ledger["sources"]] == [sheet]
    details = research.records(lab, dict(digest=sheet))["details"]
    assert details["rows"] == 4 and details["columns"]["force_left_n"]["unit"] == "N"
    force = next(row for row in details["tables"][0]["rows"] if row[0] == "force_left_n")
    assert force[4:] == [0, 4]
    assert Lab(tmp_path / "workspace").call("replay", dict(digest=saved["digest"]))["matches"]
