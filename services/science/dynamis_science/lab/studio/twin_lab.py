"""Studio adapters for the four registered individual twin experiments."""
from typing import Literal

from pydantic import Field

from ..lab import Request, presentation
from ..response import Refusal

TOOLS = {"simulate": "simulation", "sweep": "sweep", "stress": "stress", "sensitivity": "sensitivity"}


class Design(Request):
    tool: Literal["simulate", "sweep", "stress", "sensitivity"]
    twin: str
    pool: str | None = None
    weeks: int = Field(ge=1, le=12)
    volume: float = Field(default=1, gt=0, le=5)
    taper_days: int = Field(default=0, ge=0, le=42)
    taper_cut: float = Field(default=0, ge=0, le=1)
    adherence: float = Field(default=1, ge=0, le=1)
    dose_cv: float = Field(default=0, ge=0, le=1)
    missed: int = Field(default=1, ge=0, le=20)
    deviation: float = Field(default=.1, ge=0, le=1)
    lengths: list[int] = Field(default_factory=list, max_length=40)
    cuts: list[float] = Field(default_factory=list, max_length=40)
    ranges: dict[str, tuple[float, float]] = Field(default_factory=dict)
    seed: int = Field(default=1, ge=0, le=2147483647)
    accept_exploratory: bool = False


def inputs(lab, design):
    r = Design.model_validate(design)
    twin = lab.store.get(r.twin, "twin")
    common = dict(twin=r.twin, pool=r.pool, accept_exploratory=r.accept_exploratory)
    if r.tool == "sensitivity":
        if not r.ranges or r.ranges.get("taper_days", (0, 0))[1] > r.weeks * 7:
            raise Refusal("Supply independent ranges within the horizon.")
        return dict(common, weeks=r.weeks, ranges=r.ranges, seed=r.seed)
    if r.tool == "sweep":
        if not 1 <= len(r.lengths)*len(r.cuts) <= 400 or max(r.lengths)>r.weeks*7:
            raise Refusal("Use 1 to 400 grid cells and taper lengths within the horizon.")
        return dict(common, weeks=r.weeks, volume=r.volume, taper_days=r.lengths, taper_cuts=r.cuts, seed=r.seed)
    if r.taper_days > r.weeks * 7:
        raise Refusal("The taper cannot exceed the horizon.")
    alternative = lab._design(twin, r.weeks, "Alternative", volume=r.volume,
                              taper_days=r.taper_days, taper_cut=r.taper_cut)
    scenario = dict(name=alternative.name, dose=list(alternative.dose))
    if r.tool == "stress":
        return dict(common, scenario=scenario, missed=r.missed, deviation=r.deviation)
    hold = lab._design(twin, r.weeks)
    return dict(common, reference=hold.name, scenarios=[dict(name=hold.name, dose=list(hold.dose)),
                dict(scenario, adherence=r.adherence, dose_cv=r.dose_cv)], seed=r.seed)


def run(lab, body, tick):
    if body.get("open"):
        kind = body["kind"]
        if kind not in TOOLS.values():
            raise Refusal("Choose a stored twin experiment.")
        record = presentation(lab.store.get(body["open"], kind))
        if record.get("withdrawn"):
            raise Refusal("The output has been withdrawn. Inspect its status in Evidence.")
        return dict(digest=body["open"], **record)
    design = body["design"]
    request = inputs(lab, design)
    kind = design["tool"]
    if not body.get("keep"):
        result = lab.look(kind, request, tick)
        return dict(result, digest=None, preview=lab.preview_id(kind, result))
    with lab.store.publication():
        saved = lab.call(kind, request, actor="studio", tick=tick)
        if lab.preview_id(kind, saved) != body.get("preview"):
            raise Refusal("This calculation changed. Review the new result before saving.")
        tick(1.)
        return saved
