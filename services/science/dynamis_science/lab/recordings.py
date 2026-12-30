"""Admit force samples into the current Lab only. Never modify a device registry."""
from hashlib import sha256
from math import isfinite

import polars as pl

from .. import importer, traces
from . import sheets
from .response import Refusal
from .store import canonical


def prepare(frame, spec: sheets.ForceRecording, raw: bytes, part: str | None):
    if not 2 <= len(frame) <= sheets.MAX_ROWS:
        raise Refusal("Use a recording of 2 to 2,000,000 rows.")
    keys = dict(zip(traces.KEYS, (spec.subject, spec.session, spec.trial)))
    for key, column in keys.items():
        value = spec.constants.get(key, "").strip()
        if bool(column) == bool(value):
            raise Refusal(f"Choose one column or one fixed value for {key}.")
        if value and key in frame.columns and (frame[key].null_count() or not (frame[key].cast(pl.String) == value).all()):
            raise Refusal(f"The recording conflicts with the fixed {key}.")
    keys = {k: v for k, v in keys.items() if v}
    sources = [*keys.values(), spec.clock, *(c.source for c in spec.channels.values())]
    if len(set(sources)) != len(sources) or not set(sources) <= set(frame.columns):
        raise Refusal("Choose separate source columns for each identity, clock and force channel.")
    if {"instrument_id", "protocol_id"}.intersection(sources):
        raise Refusal("Keep the device and protocol identifiers separate from the measurement columns.")
    if any(not v.strip() for v in (spec.instrument, spec.protocol, spec.calibration, spec.orientation)):
        raise Refusal("Supply the instrument, protocol, calibration record and coordinate system.")
    if spec.clock_unit == "sample" and spec.sampling_hz is None:
        raise Refusal("Sample indices require a declared sampling rate in Hz.")
    mapping = {k: dict(source=v) for k, v in keys.items()}
    mapping.update({k: dict(source=c.source, unit=c.unit.lower()) for k, c in spec.channels.items()})
    clock = "sample_index" if spec.clock_unit == "sample" else "time_s"
    mapping[clock] = dict(source=spec.clock, unit=spec.clock_unit)
    constants = dict(spec.constants)
    if spec.sampling_hz is not None:
        constants["sampling_hz"] = spec.sampling_hz
    try:
        clock_values = frame[spec.clock].cast(pl.Float64)
        if clock_values.null_count() or not clock_values.is_finite().all():
            raise Refusal("Recording times must be complete and finite.")
        if clock == "sample_index" and ((clock_values % 1 != 0) | (clock_values < 0)).any():
            raise Refusal("Sample indices must be non-negative integers.")
        if "sampling_hz" in frame.columns:
            rates = frame["sampling_hz"].cast(pl.Float64)
            if spec.sampling_hz is None or rates.null_count() or not (rates == spec.sampling_hz).all():
                raise Refusal("Declare the sampling rate recorded in the file.")
        inputs = frame.select(sources)
        for key, value in (("instrument_id", spec.instrument), ("protocol_id", spec.protocol)):
            if key in frame.columns and (frame[key].null_count() or not (frame[key].cast(pl.String) == value).all()):
                raise Refusal(f"The recording does not match the declared {key}.")
            inputs = inputs.with_columns(pl.lit(value).alias(key))
            mapping[key] = dict(source=key)
        stream, facts = importer._normalize_trace(inputs.lazy(), dict(family=traces.FAMILY, columns=mapping,
                                                   constants=constants), dict(instrument={}, protocol={}), composite=True)
        samples = stream.collect()
    except Refusal:
        raise
    except (ValueError, ArithmeticError, pl.exceptions.PolarsError) as exc:
        raise Refusal("Check the recording clock, force values and units.") from exc
    if not isfinite(facts["sampling_hz"]) or facts["sampling_hz"] <= 0 or not samples["time_s"].is_finite().all():
        raise Refusal("No finite, positive sampling rate or valid clock.")
    channels = list(spec.channels)
    result = traces.scan_frames([samples], channels)
    errors, warnings, rejected, quarantined = [], [], [], []
    traces.check_samples(result, facts | dict(coordinate_system=spec.orientation), errors, warnings, rejected, quarantined, composite=True)
    if errors or quarantined or result["bad"]["missing_value"]:
        raise Refusal("; ".join((errors or warnings)[:5]))
    if any(not isinstance(v, str) or not v.strip() or len(v) > 80 for k in result["traces"] for v in k):
        raise Refusal("Supply subject, session and trial identifiers of 1 to 80 characters.")
    if len(result["traces"]) > 1000:
        raise Refusal("Split the recording into at most 1,000 trials per sheet.")
    cols = {name: sheets.Column(type="category", role=role) for name, role in
            zip(traces.KEYS, ("subject", "note", "trial"))}
    for name in ("instrument_id", "protocol_id"):
        cols[name] = sheets.Column(type="category", role="protocol")
    cols["time_s"] = sheets.Column(type="number", role="time", unit="s")
    cols["sampling_hz"] = sheets.Column(type="number", unit="Hz")
    if clock == "sample_index":
        cols[clock] = sheets.Column(type="integer")
    for name in channels:
        cols[name] = sheets.Column(type="number", role="outcome", unit="N")
    table, aside = sheets.admit(samples, cols)
    if aside or any(table[k].null_count() for k in cols):
        raise Refusal("Identifiers and samples must be complete after normalization.")
    summary = dict(facts, mapping=spec.model_dump(), warnings=warnings, samples=len(table),
                   trials=[dict(subject=k[0], session=k[1], trial=k[2], **v) for k, v in result["traces"].items()],
                   source_sha256=sha256(raw).hexdigest(), part=part)
    summary["review"] = sha256(canonical(summary).encode()).hexdigest()
    return table, cols, summary


def waveform(frame, columns, trial, offset, sheet, acquisition):
    """One contiguous acquisition window. No sorting, interpolation or decimation."""
    trials = [k for k,v in columns.items() if v["role"]=="trial"]
    clocks = [k for k,v in columns.items() if v["role"]=="time"]
    if len(trials)!=1 or len(clocks)!=1 or columns[clocks[0]]["unit"] not in ("s","ms"):
        raise Refusal("Choose one trial column and one clock in seconds or milliseconds.")
    trial_key, clock = trials[0], clocks[0]
    composite = trial_key == "trial_id" and set(traces.KEYS) <= columns.keys()
    if acquisition:
        if not composite:
            raise Refusal("This revision lacks the recording identity columns.")
        trial = acquisition.trial
    selected = frame.filter(pl.col(trial_key).cast(pl.String) == trial)
    identity = None
    if composite:
        if acquisition:
            selected = selected.filter(subject_id=acquisition.subject, session_id=acquisition.session)
        if len(selected):
            if selected.select(traces.KEYS).n_unique() != 1:
                raise Refusal("This trial is ambiguous. Choose the subject and session.")
            values = selected.select(traces.KEYS).row(0)
            if any(not isinstance(v, str) or not v.strip() for v in values):
                raise Refusal("Incomplete acquisition identity.")
            identity = sheets.Acquisition(sheet=sheet, subject=values[0], session=values[1], trial=trial)
    if not len(selected) or offset >= len(selected):
        raise Refusal("No samples in the requested window.")
    for key, field in columns.items():
        # A historical or renamed trial may still carry canonical identifiers
        # without roles. Validate the entire scope before paginating.
        if field["role"] in ("subject", "protocol", "trial") or key in (*traces.KEYS, "instrument_id", "protocol_id"):
            values_in_scope = selected[key]
            if (values_in_scope.null_count() or values_in_scope.n_unique()!=1
                    or not str(values_in_scope[0]).strip()):
                raise Refusal(f"Ambiguous or missing {key}. Choose a single acquisition before viewing samples.")
    times = selected[clock]
    if not times.dtype.is_numeric() or times.null_count() or not times.is_finite().all() or (times.diff() <= 0).any():
        raise Refusal("Sample times must increase in acquisition order.")
    names = [k for k, v in columns.items() if v["type"] in ("number", "integer") and
             v["role"] in ("outcome", "exposure", "covariate") and v.get("unit")]
    if not names:
        raise Refusal("Identify at least one numeric measurement with units.")
    window = selected.slice(offset, 500)
    scope = {}
    if identity:
        # Persist ordinary Lab filter steps so replay needs neither the UI nor a mutable cursor.
        keep = [dict(column=k, op="is", value=v) for k, v in zip(traces.KEYS, values)]
        keep.extend([dict(column=clock, op="at_least", value=window[clock][0]),
                     dict(column=clock, op="at_most", value=window[clock][-1])])
        scope = dict(acquisition=identity.model_dump(), window_filter=dict(do="filter", keep=keep))
    return dict(**scope, trial=trial, offset=offset, count=len(selected), clock=clock, channels=names,
                rows=sheets.rows(window.select(clock, *names)))
