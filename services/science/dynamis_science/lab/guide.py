"""The built-in assistant: turns a typed request into an editable plan of governed capability calls.

It runs offline and uses fixed rules, not a language model. It only proposes: nothing runs until
the researcher approves the exact steps, and every number comes from the engine. A future model
provider would replace ``propose`` and nothing else.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date

from . import simulate
from .lab import CAPABILITIES, Lab, Scenario
from .response import Refusal

ACTOR = "assistant"
EXAMPLES = ("compare a 10 day taper with holding for 6 weeks", "add 20% volume for 6 weeks", "find the best taper length and depth",
            "what matters most", "what if two sessions are missed", "which athletes can be modelled", "calibrate A02 IMTP")
OUT_OF_SCOPE = re.compile(r"\b(injur\w*|diagnos\w*|medical|readiness|optimal|prescri\w*|return to play)\b", re.I)


@dataclass(frozen=True)
class Step:
    capability: str
    request: dict
    why: str


@dataclass(frozen=True)
class Proposal:
    question: str
    understood: str                      # what the assistant took the question to mean, in plain words
    steps: tuple[Step, ...] = ()
    scenarios: tuple[Scenario, ...] = () # ghost branches to preview before approval
    notes: tuple[str, ...] = field(default=())


def _number(pattern: str, text: str, default):
    found = re.search(pattern, text)
    return float(found.group(1)) if found else default


def propose(lab: Lab, question: str, dataset: str | None, twin_digest: str | None) -> Proposal:
    """Read-only. Raises Refusal when the question is out of scope or not understood."""
    text = question.lower().strip()
    if found := OUT_OF_SCOPE.search(text):
        raise Refusal(f"“{found.group(0)}” is outside what this model can support. It can compare training plans you describe, "
                      "with uncertainty; it cannot advise on health, readiness or a best programme.")
    if re.search(r"\b(which|who|check|ready)\b.*\b(athletes?|model\w*|calibrat\w*)\b|\bcheck data\b", text):
        return Proposal(question, "List which athletes have enough data", (Step("check_data", dict(dataset=_need(dataset, "dataset")), "Read only"),))
    if re.search(r"\b(calibrate|fit|model)\b", text):
        return _calibration(lab, question, text, _need(dataset, "dataset"))
    twin = lab.store.get(_need(twin_digest, "calibrated athlete model"), "twin")
    weeks = int(_number(r"(\d+)\s*-?\s*weeks?", text, 6))
    if not 1 <= weeks <= 12:
        raise Refusal("Plans can run from 1 to 12 weeks.")
    habitual, start = twin["habitual"] * 7, date.fromisoformat(twin["now"]).weekday()
    make = lambda name, **k: Scenario(name=name, dose=list(simulate.block(name, k.pop("weekly", habitual), weeks, start_weekday=start, **k).dose))  # noqa: E731
    hold = make("Hold")
    base = dict(twin=twin_digest)
    if re.search(r"\b(matters?|sensitiv\w*|drives?|uncertain\w*)\b", text):
        ranges = dict(weekly=(0.85 * habitual, 1.15 * habitual), taper_days=(0, 14), taper_cut=(0, 0.5), adherence=(0.8, 1.0))
        return Proposal(question, f"Split the variation in the {weeks}-week outcome between plan choices and model uncertainty",
                        (Step("sensitivity", dict(**base, weeks=weeks, ranges=ranges), "Ranges are ±15% volume, 0–14 taper days, 0–50% cut, 80–100% adherence"),))
    if re.search(r"\b(best|explore|sweep|map|grid|range of)\b", text) and "taper" in text:
        return Proposal(question, f"Map taper length and depth at the end of {weeks} weeks",
                        (Step("sweep", dict(**base, weeks=weeks), "Compares each taper with holding"),), notes=("The map shows model output, not a recommendation.",))
    if re.search(r"\b(miss\w*|robust\w*|worst|stress|fail\w*)\b", text):
        words = dict(one=1, two=2, three=3, four=4)
        missed = int(_number(r"(\d+)\s*(?:sessions?|missed)", text, next((v for k, v in words.items() if re.search(rf"\b{k}\b", text)), 2)))
        return Proposal(question, f"Find the {missed} missed sessions that would cost most over {weeks} weeks",
                        (Step("stress", dict(**base, scenario=hold.model_dump(), missed=missed), "Exact worst case under the model mean"),), (hold,))
    scenarios = [hold]
    if "taper" in text:
        days = int(_number(r"(\d+)\s*-?\s*days?", text, 14))
        cut = _number(r"(\d+(?:\.\d+)?)\s*%", text, 50) / 100
        if days > weeks * 7 or not 0 < cut <= 1:
            raise Refusal("The taper must fit inside the plan and cut between 0 and 100% of volume.")
        scenarios.append(make(f"{days}-day taper, −{cut:.0%}", taper_days=days, taper_cut=cut))
    if re.search(r"\b(add|increase|more|build|raise|overload)\b", text) and (change := _number(r"(\d+(?:\.\d+)?)\s*%", text, 15)) and "taper" not in text:
        scenarios.append(make(f"Volume +{change:g}%", weekly=habitual * (1 + change / 100)))
    if re.search(r"\b(reduce|less|cut|lower|decrease|deload)\b", text) and "taper" not in text:
        change = _number(r"(\d+(?:\.\d+)?)\s*%", text, 15)
        if change > 100:
            raise Refusal("Volume cannot fall by more than 100%.")
        scenarios.append(make(f"Volume −{change:g}%", weekly=habitual * (1 - change / 100)))
    if re.search(r"\b(stop|rest|detrain\w*|time off)\b", text):
        scenarios.append(make("Stop training", weekly=0.0))
    if len(scenarios) == 1:
        raise Refusal("I did not understand that. Try: " + "; ".join(EXAMPLES[:4]) + ".")
    names = " with ".join(s.name.lower() for s in reversed(scenarios)) if len(scenarios) == 2 else ", ".join(s.name for s in scenarios)
    request = dict(**base, scenarios=[s.model_dump() for s in scenarios], reference="Hold")
    limits = lab.limits(twin, scenarios)
    return Proposal(question, f"Compare {names} over {weeks} weeks for {twin['athlete']}", (Step("simulate", request, "Same draws for every plan"),),
                    tuple(scenarios), tuple(x["message"] for x in limits))


def _need(value, label):
    if not value:
        raise Refusal(f"Choose a {label} first.")
    return value


def _calibration(lab, question, text, dataset):
    tests, _ = lab.tables(dataset)
    athlete = next((a for a in sorted(set(tests["athlete"]), key=len, reverse=True) if re.search(rf"\b{re.escape(a.lower())}\b", text)), None)
    if not athlete:
        raise Refusal("Name an athlete in this dataset, for example “calibrate " + str(min(tests["athlete"])) + " CMJ”.")
    aliases = {"CMJ_HEIGHT": "cmj|jump", "IMTP_PEAK_FORCE": "imtp|pull|force", "MEAN_VELOCITY": "velocity|vbt|speed", "E1RM": "1rm|strength"}
    present = sorted(set(tests["metric"]))
    metric = next((m for m in present if re.search(aliases.get(m, re.escape(m.lower())), text)), present[0])
    return Proposal(question, f"Fit and validate a model of {metric} for {athlete}",
                    (Step("calibrate", dict(dataset=dataset, athlete=athlete, metric=metric), "Scores held-out tests against models without training"),))


def approve(lab: Lab, proposal: Proposal, accept_exploratory: bool = False, tick=lambda fraction: None) -> list[dict]:
    """Run exactly the approved steps; the event log names the assistant as the actor."""
    out = []
    for step in proposal.steps:
        request = dict(step.request)
        if accept_exploratory and "accept_exploratory" in CAPABILITIES[step.capability][0].model_fields:
            request["accept_exploratory"] = True
        out.append(lab.call(step.capability, request, actor=ACTOR, tick=tick))
    return out


def with_scenarios(proposal: Proposal, scenarios: list[Scenario]) -> Proposal:
    """The researcher's edits to a comparison, before approval."""
    step = proposal.steps[0]
    if step.capability != "simulate":
        raise Refusal("Only a scenario comparison can be edited here.")
    return replace(proposal, scenarios=tuple(scenarios), steps=(replace(step, request={**step.request, "scenarios": [s.model_dump() for s in scenarios]}),))
