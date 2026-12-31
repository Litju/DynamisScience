"""Fixed-phase RES-1039 study. Direct finite sums independent of the FFT implementation."""
from bisect import bisect_right
from cmath import exp
from math import cos, fsum, pi, sin

import polars as pl
import pytest

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal
from scripts.qualify_gaps import COLUMNS


def series(hz, phase):
    elapsed, rr = 0., []
    for _ in range(390):
        interval = 800 + 20*sin(2*pi*hz*elapsed + phase)
        rr.append(interval)
        elapsed += interval/1000
    return pl.DataFrame(dict(who=["P"]*390, day=[1]*390, beat=range(390), rr=rr, protocol=["seated v1"]*390))


def compute(frame, unit="ms", reviewed=True):
    columns = {k: COLUMNS[k] for k in ("who", "beat", "rr", "day")}
    columns["rr"] = dict(columns["rr"], unit=unit)
    if "protocol" in frame.columns:
        columns["protocol"] = dict(role="protocol", type="category", unit=None)
    run = dict(method="heart_variability", interval="rr", recording="day", beat="beat",
               welch_spectrum=True, stationary_resting_nn_reviewed=reviewed)
    return analyse.run(frame, columns, analyse.Analyse(sheet="s", run=run).run)


def direct(rr):
    times = [0.]
    for v in rr[1:]:
        times.append(times[-1]+v/1000)
    values = []
    for j in range(1200):
        t = j/4
        i = bisect_right(times, t)-1
        values.append(rr[i]+(rr[i+1]-rr[i])*(t-times[i])/(times[i+1]-times[i]))
    weights = [(1-cos(2*pi*j/480))/2 for j in range(480)]
    scale = 2/(4*fsum(w*w for w in weights))
    for k in range(5, 49):
        basis = [w*exp(-2j*pi*j*k/480) for j, w in enumerate(weights)]
        powers = []
        for start in range(0, 721, 240):
            window = values[start:start+480]
            center = fsum(window)/480
            powers.append(scale*abs(sum((x-center)*w for x, w in zip(window, basis)))**2)
        yield fsum(powers)/4


@pytest.mark.parametrize("hz", [.10, .25])
@pytest.mark.parametrize("phase", [0, .73, 1.27, 2.14])
def test_nn_spectrum(hz, phase):
    frame = series(hz, phase)
    result = compute(frame)
    assert any("0.15 Hz" in message and "leakage" in message for message in result["cautions"])
    bands, psd, segments = result["tables"][-3:]
    assert len(segments["rows"]) == 4
    lf, hf = [r[1] for r in bands["rows"]]
    assert (lf > 20*hf if hz == .1 else hf > 20*lf)
    assert abs(max(psd["rows"], key=lambda r:r[1])[0]-hz) <= 1/120
    expected = list(direct(frame["rr"].to_list()))
    for sample in (result, compute(frame.with_columns(pl.col("rr")/1000), "s")):
        density = [r[1] for r in sample["tables"][-2]["rows"]]
        assert density == pytest.approx(expected, abs=1e-7, rel=1e-9)
    assert [lf, hf] == pytest.approx([fsum(expected[:13])/120, fsum(expected[13:])/120])


def test_spectral_refusals():
    frame = series(.1, 0)
    for bad in (frame.head(240), frame.reverse(), frame.drop("protocol"),
                frame.filter(pl.col("beat") != 20), frame.with_columns((pl.col("beat")+.5).alias("beat")),
                frame.with_columns(beat=pl.lit(1)), frame.with_columns(day=pl.col("beat")//200),
                frame.with_columns(rr=pl.when(pl.col("beat")==30).then(1450).otherwise(pl.col("rr"))),
                frame.with_columns(rr=pl.when(pl.col("beat")!=30).then(pl.col("rr")))):
        with pytest.raises(Refusal):
            compute(bad)
    with pytest.raises(Refusal):
        compute(frame, reviewed=False)


def test_spectral_interfaces(tmp_path):
    from test_extension_routes import check_interfaces
    frame = series(.10, .73)
    fields = {k: COLUMNS[k] for k in ("who", "day", "beat", "rr")}
    fields["protocol"] = dict(type="category", role="protocol")
    options = dict(interval="rr", recording="day", beat="beat", welch_spectrum=True,
                   stationary_resting_nn_reviewed=True)
    check_interfaces(tmp_path, "heart_variability", fields, frame.rows(), options)
