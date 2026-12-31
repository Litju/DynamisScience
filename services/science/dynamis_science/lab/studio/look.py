"""What one screen needs: the numbers of a capability, exactly as saving would store them, and a sample of its draws for the drawing."""
from __future__ import annotations

import numpy as np

from .. import squad
from ..lab import CAPABILITIES, Lab
from ..response import Limit, Refusal

DRAWS = 300     # drawn on screen; every number comes from all draws
KINDS = ("squad", "rank", "forecast", "squad_sweep", "session_value")


def _short(x) -> list:
    return [[float(f"{v:.4g}") for v in row] for row in np.asarray(x, float).reshape(-1, np.shape(x)[-1])]


def look(lab: Lab, kind: str, request: dict, tick=lambda _: None) -> dict:
    if kind not in KINDS:
        raise Refusal("The studio has no such view.")
    try:
        r = CAPABILITIES[kind][0].model_validate(request)
        out = lab.preview(kind, r, tick)
    except Limit as error:      # allowed when the person asks for it as exploratory
        return dict(refused=str(error), acceptable=True)
    except (Refusal, KeyError) as error:
        return dict(refused=str(error.args[0]), acceptable=False)
    out["preview"] = lab.preview_id(kind, out)
    out = {k: v for k, v in out.items() if k not in ("environment", "digest", "request", "twins")}
    if kind in ("squad_sweep", "session_value"):
        return out
    members, _, roster = lab.members(r.twins, r.pools)
    start = squad.first_day(members)
    rows = out["outcomes"][0]["athletes"] if kind == "rank" else out["result"]["athletes"]
    by = {m.athlete: m for m in members}
    used = [by[row["athlete"]] for row in rows]      # the same athletes in the same order, so the same draws
    if kind == "squad":
        values, average, _ = squad.paths(used, r.scenarios, roster, start, r.on, r.seed)
        ref = [s.name for s in r.scenarios].index(r.reference)
        out["draws"] = dict(average=[_short(a[:, :DRAWS] - average[ref][:, :DRAWS]) for a in average], each=[_short(v[:, :DRAWS] - values[ref][:, :DRAWS]) for v in values])
        out["scatter"] = float(np.mean([m.draws.sigma.mean() / (1 if len(used) == 1 else m.usual / 100) for m in used]))
    elif kind == "rank":
        out["display_unit"] = out["outcomes"][0]["unit"] + (f" / kg^{r.exponent}" if r.scale == "mass" else "")
        value = squad.paths(used, [r.plan], roster, start, r.on, r.seed)[0][0][:, :DRAWS]
        usual = np.array([m.usual for m in used])[:, None]
        mass = {x["athlete"]: x.get("body_mass") for x in roster.iter_rows(named=True)}
        out["draws"] = _short(100 * (value / usual - 1) if r.scale == "own" else value / np.array([mass[m.athlete] ** r.exponent for m in used])[:, None] if r.scale == "mass" else value)
    else:
        each = max(1, 2 * DRAWS // len(used))
        value = squad.daily(used, r.plan, roster, start, r.on, r.seed)[:, :, :each]
        out["draws"] = _short(value.transpose(1, 0, 2).reshape(value.shape[1], -1))
    return out
