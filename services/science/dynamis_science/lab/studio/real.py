"""The admitted real studies, for looking only: nothing here writes to the private data folder or to the workspace."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path

import numpy as np
import polars as pl

from ...data_root import DataRootConfigurationError, data_root
from ...realanalysis import mean_ci_half_width
from ..response import Refusal

BINS, WATCH_BINS, LOADED = 128, 160, 20.0    # shapes on the stage have 128 heights; newtons that count as standing on a plate
# measure: name, unit, table, column, and the rows it is about
SPRINT = {
    "jump": ("Jump height", "cm", "cmj_occasions", "cmj_height_cm", None),
    "after": ("20 m sprint after priming", "s", "sprint_trials", "sprint_20m_s", ("phase", "POST")),
    "before": ("20 m sprint before priming", "s", "sprint_trials", "sprint_20m_s", ("phase", "PRE")),
    "priming": ("20 m sprint, after minus before priming", "s", "sprint_trials", "sprint_20m_s", None),
    "pull": ("Isometric peak force", "N/kg", "cmj_occasions", "isometric_relative_peak_force_n_kg", None),
    "squat": ("Back squat, one repetition", "kg/kg", "cmj_occasions", "back_squat_relative_kg_kg", None),
}
FORCE = {
    "peak": ("Peak vertical force", "× body weight", "signal_trials", "fz_peak_over_metadata_weight", None),
    "waist": ("Peak acceleration at the waist", "g", "imu_trials", "accel_peak_g", ("placement", "waist")),
    "wrist": ("Peak acceleration at the wrist", "g", "imu_trials", "accel_peak_g", ("placement", "wrist")),
}
STUDIES = {
    "sprint": ("SRC-MENDELEY-6P99569X66", "Sprint priming", SPRINT, "occasion"),
    "force": ("SRC-ZENODO-17376717", "Force plates and watch", FORCE, "activity"),
}


def settings_file() -> Path:
    return Path(os.environ.get("DYNAMISSCIENCE_SETTINGS_FILE") or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DynamisScience/DynamisScience/settings.json")


def known_root() -> str | None:
    """The private data folder that is configured or remembered, without asking anybody."""
    if root := os.environ.get("DYNAMISSCIENCE_DATA_ROOT", "").strip():
        return root
    try:
        return json.loads(settings_file().read_text("utf-8")).get("data_root")
    except (OSError, ValueError, AttributeError):
        return None


def _snapshots() -> dict[str, tuple[Path, dict]]:
    """The newest admitted snapshot of every study this screen can draw."""
    root, found = known_root(), {}
    if not root:
        return {}
    try:
        folder = data_root(root) / "snapshots"
    except DataRootConfigurationError as error:
        raise Refusal(str(error)) from error
    for path in sorted(folder.glob("*/snapshot.json")):
        about = json.loads(path.read_text("utf-8"))
        for key, (source, *_) in STUDIES.items():
            if about["source"]["id"] == source and about["admission"]["status"].startswith("ADMITTED") and (key not in found or about["generated_at"] > found[key][1]["generated_at"]):
                found[key] = (path.parent, about)
    return found


def _study(key: str) -> tuple[Path, dict]:
    if key not in STUDIES or key not in (found := _snapshots()):
        raise Refusal("This study is not in the private data folder.")
    return found[key]


def _table(folder: Path, about: dict, name: str) -> Path:
    """A table is read only while it is still the file that was admitted."""
    path = folder / f"{name}.parquet"
    with path.open("rb") as file:
        digest = sha256()
        while part := file.read(1024**2):
            digest.update(part)
    if digest.hexdigest() != about["checksums"].get(path.name):
        raise Refusal(f"{path.name} is not the file that was admitted. It was not read.")
    return path


def _mean(values) -> dict:
    """The mean over persons and its 95% interval (Student t)."""
    values = np.array([v for v in values if v is not None], float)
    if not len(values):
        return dict(n=0, mean=None, low=None, high=None)
    mean, half = float(values.mean()), mean_ci_half_width(float(values.std(ddof=1)) if len(values) > 1 else None, len(values))
    return dict(n=len(values), mean=mean, low=None if half is None else mean - half, high=None if half is None else mean + half)


def studies() -> dict:
    out = []
    for key, (_, about) in _snapshots().items():
        limits = list(dict.fromkeys(text for metric in about["metric_definitions"] for text in metric["known_limitations"]))
        out.append(dict(key=key, title=STUDIES[key][1], label=about["label"], attribution=about["source"]["attribution"], limits=limits,
                        measures=[dict(key=k, name=m[0]) for k, m in STUDIES[key][2].items()], trials=key == "force"))
    return dict(studies=sorted(out, key=lambda s: list(STUDIES).index(s["key"])))


def measure(key: str, which: str) -> dict:
    """One value per person in every group. Repeated trials are averaged first, so persons are what is counted."""
    folder, about = _study(key)
    if which not in STUDIES[key][2]:
        raise Refusal("This study has no such measure.")
    name, unit, table, column, only = STUDIES[key][2][which]
    group, frame, notes = STUDIES[key][3], pl.read_parquet(_table(folder, about, table)), []
    if only:
        frame = frame.filter(pl.col(only[0]) == only[1])
    if "quarantined_fields" in frame.columns:
        bad = frame["quarantined_fields"].list.contains(column).fill_null(False)
        if bad.sum():
            notes.append(f"{bad.sum()} values were quarantined when the data came in and are left out.")
        frame = frame.filter(~bad)
    if which == "peak":
        partial = frame.filter(pl.col("quality_flags").list.contains("MISSING_FORCE_PLATE")).height
        notes.append(f"{partial} of {frame.height} trials do not have all three plates. Their peaks can be too low.")
    if which == "priming":
        wide = frame.pivot(on="phase", index=["subject_id", group], values=column)
        frame = wide.with_columns((pl.col("POST") - pl.col("PRE")).alias(column))
    rows = frame.filter(pl.col(column).is_finite()).group_by("subject_id", group).agg(pl.col(column).mean(), pl.len().alias("trials"))
    names = dict(pl.read_parquet(_table(folder, about, "subjects")).select("subject_id", "display_id").rows())
    cells = {(s, g): (float(v), n) for s, g, v, n in rows.select("subject_id", group, column, "trials").rows()}
    groups = sorted(set(frame[group].to_list()))
    if key == "force":        # activities have no order of their own: lowest first
        groups.sort(key=lambda g: _mean([v for (_, q), (v, _) in cells.items() if q == g])["mean"] or 0)
    people = [dict(id=s, name=names[s], values=[cells.get((s, g), (None, 0))[0] for g in groups], trials=[cells.get((s, g), (None, 0))[1] for g in groups]) for s in sorted(names)]
    if which == "priming":
        effect = _mean([np.mean(seen) if (seen := [v for v in p["values"] if v is not None]) else None for p in people]) | dict(what="after priming than before")
    elif key == "sprint":
        first, last = [p["values"][0] for p in people], [p["values"][-1] for p in people]
        effect = _mean([b - a for a, b in zip(first, last) if a is not None and b is not None]) | dict(what=f"at occasion {groups[-1]} than at occasion {groups[0]}")
    else:
        effect = None
    return dict(study=key, measure=which, name=name, unit=unit, time=key == "sprint", difference=which == "priming", people=people, notes=notes, effect=effect,
                groups=[dict(label=str(g), **_mean([p["values"][i] for p in people])) for i, g in enumerate(groups)])


def _binned(time: np.ndarray, value: np.ndarray, start: float, end: float, bins: int) -> list:
    """The highest value in each of ``bins`` equal steps, so a peak is never averaged away."""
    keep = np.isfinite(value) & (time >= start) & (time <= end)
    at = np.minimum(((time[keep] - start) / ((end - start) or 1) * bins).astype(int), bins - 1)
    out = np.full(bins, -np.inf)
    np.maximum.at(out, at, value[keep])
    return [float(v) if np.isfinite(v) else None for v in out]


def trial(chosen: str | None) -> dict:
    """What the plates and the watch recorded in one trial."""
    folder, about = _study("force")
    trials = pl.read_parquet(_table(folder, about, "signal_trials")).sort("subject_id", "activity", "trial_number")
    names = dict(pl.read_parquet(_table(folder, about, "subjects")).select("subject_id", "display_id").rows())
    choices = [dict(id=t, person=names[s], activity=a, number=n) for t, s, a, n in trials.select("trial_id", "subject_id", "activity", "trial_number").rows()]
    chosen = chosen or choices[0]["id"]
    if not any(c["id"] == chosen for c in choices):
        raise Refusal("This study has no such trial.")
    row = trials.filter(pl.col("trial_id") == chosen).row(0, named=True)
    force = pl.scan_parquet(_table(folder, about, "force_signals")).filter(pl.col("trial_id") == chosen).select("plate", "time_s", "fz_n").collect().filter(pl.col("fz_n").is_finite())
    if force.is_empty():
        raise Refusal("The plates recorded no usable force in this trial.")
    loaded = force.group_by("time_s").agg(pl.col("fz_n").sum()).filter(pl.col("fz_n") > LOADED)["time_s"]
    whole = force["time_s"].min(), force["time_s"].max()
    start, end = (max(whole[0], loaded.min() - .1), min(whole[1], loaded.max() + .1)) if len(loaded) else whole
    plates = []
    for plate in sorted(force["plate"].unique().to_list()):
        part = force.filter(pl.col("plate") == plate)
        plates.append(dict(plate=plate, peak=float(part["fz_n"].max()), values=_binned(part["time_s"].to_numpy(), part["fz_n"].to_numpy(), start, end, BINS)))
    watch, signals = [], pl.scan_parquet(_table(folder, about, "imu_signals")).filter(pl.col("trial_id") == chosen).select("placement", "timestamp_ms", "magnitude_g").collect()
    for place in sorted(signals["placement"].unique().to_list()):
        part = signals.filter(pl.col("placement") == place)
        time = part["timestamp_ms"].to_numpy() / 1000
        watch.append(dict(place=place, peak=float(part["magnitude_g"].max()), seconds=float(time.max() - time.min()),
                          values=[v for v in _binned(time, part["magnitude_g"].to_numpy(), time.min(), time.max(), WATCH_BINS) if v is not None]))
    return dict(trial=chosen, trials=choices, person=names[row["subject_id"]], activity=row["activity"], number=row["trial_number"], peak=row["fz_peak_n"], relative=row["fz_peak_over_metadata_weight"],
                start=float(start), end=float(end), seconds=float(whole[1]), plates=plates, watch=watch, partial="MISSING_FORCE_PLATE" in row["quality_flags"])


def real(body: dict) -> dict:
    action = body.get("action")
    if action == "studies":
        return studies()
    if action == "measure":
        return measure(str(body.get("study")), str(body.get("measure")))
    if action == "trial":
        return trial(body.get("trial"))
    raise Refusal("Unknown study action.")
