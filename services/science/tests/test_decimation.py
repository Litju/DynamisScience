"""Frequency response and time-domain checks for the registered physical grid."""
import numpy as np
import polars as pl
import pytest
from scipy.signal import freqz, firwin

from dynamis_science.lab import analyse
from dynamis_science.lab.advanced import decimation_kernel
from dynamis_science.lab.response import Refusal


@pytest.mark.parametrize("factor", range(2, 17))
def test_response(factor):
    taps = decimation_kernel(factor)
    assert abs(sum(taps)-1) < 1e-12
    frequency, response = freqz(taps, worN=65537, include_nyquist=True, fs=2)
    assert max(abs(abs(response[frequency <= .8/factor])-1)) < 1e-4
    assert max(abs(response[frequency >= 1/factor])) < 1e-4


def test_aliasing_and_mask():
    t = np.arange(1001)/1000
    clean = np.sin(2*np.pi*50*t)
    raw = clean + np.cos(2*np.pi*200*t)
    frame = pl.DataFrame(dict(person=["A"]*len(t), trial=["T"]*len(t), time=t, known=t+.01, force=raw))
    cols = {k: dict(type="number", role=None, unit="s") for k in frame.columns}
    cols["person"].update(type="category", role="subject", unit=None)
    cols["trial"].update(type="category", unit=None)
    cols["time"]["role"] = "time"
    cols["force"]["unit"] = "N"
    req = analyse.Analyse(sheet="x", run=dict(method="decimate", participant="A", trial_column="trial",
        trial_value="T", known_seconds="known", signal="force", grid_start_seconds=0, sample_rate_hz=1000,
        expected_samples=1001, factor=4, cutoff_seconds=1.1, acquisition_record="Regular lab acquisition"))

    def run(data):
        tables = analyse.run(data, cols, req.run)["tables"]
        assert len(tables[0]["rows"])+len(tables[1]["rows"]) == 251
        return tables[0]["rows"], tables[1]["rows"]

    rows, mask = run(frame)
    assert len(mask) == 64 and all(r[2] == "edge" for r in mask)
    reference = np.convolve(raw, firwin(257, .225, window=("kaiser", 8.6)), "same")
    assert max(abs(row[2]-reference[row[0]]) for row in rows) < 1e-10
    assert max(abs(row[2]-clean[row[0]]) for row in rows) < 2e-4
    assert max(abs(raw[j]-clean[j]) for j in range(128, 873, 4)) > .9
    for j, time, _, known, first, last in rows:
        assert (time, known, first, last) == (t[j], t[j+128]+.01, j-128, j+128)
    missing = frame.filter(pl.col("time") != .5)
    delayed = frame.with_columns(known=pl.when(pl.col("time") == .5).then(2.).otherwise(pl.col("known")))
    retained, mask = run(missing)
    assert (retained, mask) == run(delayed)
    assert retained == [row for row in rows if abs(row[0]-500) > 128]
    assert {j for j, _, reason in mask if reason.startswith("gap")} == set(range(372, 629, 4))
    with pytest.raises(Refusal, match="Duplicate"):
        run(pl.concat([frame, frame.head(1)]))
    with pytest.raises(Refusal, match="off"):
        run(frame.with_columns(time=pl.col("time")+.0001))
