"""The built-in assistant: turns a typed request into an editable plan of governed capability calls.

It runs offline and uses fixed rules, not a language model. It only proposes: nothing runs until
the researcher approves the exact steps, and every number comes from the engine. A future model
provider would replace ``propose`` and nothing else.
"""
from __future__ import annotations

import re
from hashlib import sha256
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from pydantic import ValidationError

from . import simulate, squad
from .data import label as named
from .lab import CAPABILITIES, Lab, Scenario, design_ranges
from .response import Refusal
from .store import canonical
from .squad import PlanSpec, SquadScenario, Who

ACTOR = "assistant"
EXAMPLES = ("compare a 10 day taper with holding for 6 weeks", "add 20% volume for 6 weeks", "find the best taper length and depth",
            "what matters most", "what if two sessions are missed", "which athletes can be modelled", "calibrate A02 IMTP")
SQUAD_EXAMPLES = ("4 matches in 2 weeks for the starters, with lighter training", "who is best placed for the match", "7 day taper of 40% for P20",
                  "10% more volume for the midfielders", "how many will be available over 8 weeks", "who needs a top up", "has anyone really changed", "return plan for P12")
SQUAD_INJURIES = re.compile(r"\b(availab\w*|prevention|how (?:often|many)\b.*\binjur\w*|injury (?:rates?|burden|costs?))\b")
OUT_OF_SCOPE = re.compile(r"\b(injur\w*|diagnos\w*|medical|readiness|optimal|prescri\w*|return to play|fit(?:ness)? to play|over-?train\w*|cleared|clearance)\b", re.I)
EXCEPTION = re.compile(r"\b(except|excluding|without|not|but|other than|apart from)\b")
ALIASES = {"CMJ_HEIGHT": r"cmj|jump\w*", "IMTP_PEAK_FORCE": "imtp|pull|peak force", "MEAN_VELOCITY": "bar velocity|velocity|vbt|bar speed", "E1RM": "e?1rm"}
NOT_MODELLED = re.compile(r"\b(sprint\w*|vo2\w*|endurance|distance|high.speed)\b")
ANYONE = re.compile(r"\b(everyone|everybody|all|players?|athletes?|squad|team|match|matches|games?|this|these|those|them|him|her|next|a|an|each|every|one|two|three|four|five|six)\b")


@dataclass(frozen=True)
class Squad:
    """What the workbench is showing when a question about players is asked."""
    twins: dict[str, str]                # athlete -> model of the outcome on screen
    pools: tuple[str, ...] = ()
    who: Who = field(default_factory=Who)
    days: int = 14
    now: date | None = None              # the day after the squad's records end
    models: dict[str, dict[str, str]] = field(default_factory=dict)       # outcome -> athlete -> model, for the other outcomes
    squads: dict[str, tuple[str, ...]] = field(default_factory=dict)      # outcome -> squad models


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
    scenarios: tuple[Scenario | SquadScenario, ...] = () # ghost branches to preview before approval
    notes: tuple[str, ...] = field(default=())
    tool: str = ""                       # the simulation that shows the answer, when the capability has more than one


def _number(pattern: str, text: str, default):
    found = re.search(pattern, text)
    return float(found.group(1)) if found else default


def propose(lab: Lab, question: str, dataset: str | None, twin_digest: str | None = None, team: Squad | None = None) -> Proposal:
    try:
        return _propose(lab, question, dataset, twin_digest, team)
    except ValidationError as error:
        first = error.errors()[0]
        raise Refusal(f"A plan cannot hold that {str(first['loc'][-1] if first['loc'] else 'value').replace('_', ' ')}: {first['msg'].lower()}.") from None


def _propose(lab: Lab, question: str, dataset: str | None, twin_digest: str | None, team: Squad | None) -> Proposal:
    """Read-only. With ``team``, plans fit many athletes; otherwise the question is about one model. Raises Refusal when the question is out of scope or not understood."""
    text = question.lower().strip()
    records = _records(lab, question, text, dataset, team) if team else None
    if records and not EXCEPTION.search(text):
        return records
    if not records and (found := OUT_OF_SCOPE.search(text)):
        raise Refusal(f"“{found.group(0)}” is outside what this model can support. It can compare training plans you describe, "
                      "with uncertainty; it cannot advise on health, readiness or a best programme.")
    if team and re.search(r"\bhow many\b|\b(below|under)\b(?!\s*\d)", text):
        raise Refusal(squad.BELOW_WITHDRAWN + " Ask who is best placed, or compare two plans, instead.")
    if found := EXCEPTION.search(text):
        raise Refusal(f"I cannot follow “{found.group(0)}”, and guessing could reverse what you mean. Name who or what to include.")
    if "taper" in text and (re.search(r"\b(match|matches|games?|add|increase|more|raise|harder|extra)\b", text) or len(re.findall(r"\d\s*%", text)) > 1):
        raise Refusal("Ask for a taper or for another change, one at a time. They can be combined on the Scenario page.")
    comparing = team and re.search(r"\b(best|placed|highest|rank|below|start)\b", text)
    if not comparing and re.search(r"\b(which|who|check|ready)\b.*\b(athletes?|model\w*|calibrat\w*)\b|\bcheck data\b", text):
        return Proposal(question, "List which athletes have enough data", (Step("check_data", dict(dataset=_need(dataset, "dataset")), "Read only"),))
    if re.search(r"\b(calibrate|fit|model)\b", text):
        return _calibration(lab, question, text, _need(dataset, "dataset"), team)
    if team:
        return _squad(lab, question, text, team)
    twin = lab.store.get(_need(twin_digest, "calibrated athlete model"), "twin")
    weeks = int(_number(r"(\d+)\s*-?\s*weeks?", text, 6))
    if not 1 <= weeks <= 12:
        raise Refusal("Plans can run from 1 to 12 weeks.")
    start = date.fromisoformat(twin["now"]).weekday()
    make = lambda name, **k: Scenario(name=name, dose=list(simulate.block(name, twin["usual_week"], weeks * 7, start, **k).dose))  # noqa: E731
    hold = make("Hold")
    base = dict(twin=twin_digest)
    if re.search(r"\b(matters?|sensitiv\w*|drives?|uncertain\w*)\b", text):
        return Proposal(question, f"Split the variation in the {weeks}-week outcome between plan choices and model uncertainty",
                        (Step("sensitivity", dict(**base, weeks=weeks, ranges=design_ranges()), "Ranges are ±8% volume, 0–10 taper days, 0–30% cut, 90–100% of sessions done"),))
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
        scenarios.append(make(f"Volume +{change:g}%", volume=1 + change / 100))
    if re.search(r"\b(reduce|less|cut|lower|decrease|deload)\b", text) and "taper" not in text:
        change = _number(r"(\d+(?:\.\d+)?)\s*%", text, 15)
        if change > 100:
            raise Refusal("Volume cannot fall by more than 100%.")
        scenarios.append(make(f"Volume −{change:g}%", volume=1 - change / 100))
    if re.search(r"\b(stop|rest|detrain\w*|time off)\b", text):
        scenarios.append(make("Stop training", volume=0.0))
    if len(scenarios) == 1:
        raise Refusal("I did not understand that. Try: " + "; ".join(EXAMPLES[:4]) + ".")
    names = " with ".join(s.name.lower() for s in reversed(scenarios)) if len(scenarios) == 2 else ", ".join(s.name for s in scenarios)
    request = dict(**base, scenarios=[s.model_dump() for s in scenarios], reference="Hold")
    limits = lab.limits(twin, scenarios)
    return Proposal(question, f"Compare {names} over {weeks} weeks for {twin['athlete']}", (Step("simulate", request, "Same draws for every plan"),),
                    tuple(scenarios), tuple(x["message"] for x in limits))


def _records(lab: Lab, question: str, text: str, dataset: str | None, team: Squad) -> Proposal | None:
    """Questions the records answer without a model. None when the question is about something else."""
    first = lab.store.get(next(iter(team.twins.values())), "twin")
    metric = next((m for m, words in ALIASES.items() if re.search(rf"\b({words})\b", text)), first["metric"])
    roster, now = lab.roster(first["dataset"]), team.now or date.fromisoformat(first["now"])
    base = dict(dataset=first["dataset"])
    if SQUAD_INJURIES.search(text) and not re.search(r"\b(who|which)\b", text):
        weeks = int(_number(r"(\d+)\s*-?\s*weeks?", text, 8))
        if not 1 <= weeks <= 40:
            raise Refusal("Availability can be simulated 1 to 40 weeks ahead.")
        who, on = _who(text, roster) or team.who, now + timedelta(7 * weeks)
        per = 1 if re.search(r"\bone (?:match|game)\b|\b1 (?:match|game)\b", text) else 2
        play = [d for d in match_days(now, on, 999) if per == 2 or d.weekday() == 5]
        name = "Two matches a week" if per == 2 else "One match a week"
        seasons = [dict(name=name, matches=[d.isoformat() for d in play]), dict(name="Same, with prevention programme", matches=[d.isoformat() for d in play], programme=True)]
        return Proposal(question, f"Simulate how many athletes are available over {weeks} weeks, {name.lower()}, with and without a prevention programme",
                        (Step("availability", dict(**base, on=on.isoformat(), who=who.model_dump(), seasons=seasons), "For the squad as a whole; it cannot say who will be injured"),))
    if re.search(r"\b(top.?ups?\b|(?:did|done|doing) (?:too|enough|less|more)|load (?:check|this week|last week)|undertrained|too much (?:load|training))", text):
        return Proposal(question, "Compare everyone’s last seven days with their own earlier weeks", (Step("load_check", dict(**base, dose=first["dose"], who=(_who(text, roster) or team.who).model_dump()), "Shows load, never an injury risk"),))
    if re.search(r"\b(real(?:ly)? chang\w*|chang\w* real\w*|test noise|beyond noise)\b", text):
        return Proposal(question, f"Compare the latest {named(metric).lower()} tests with each athlete’s own earlier ones", (Step("real_change", dict(**base, metric=metric, who=(_who(text, roster) or team.who).model_dump()), "States how many flags chance alone would give"),))
    if re.search(r"\b(recover\w*|days?) (?:\w+ ){0,2}after (?:a |the |each )?(?:match|game)", text):
        return Proposal(question, f"Estimate how far {named(metric).lower()} is down on each day after a match", (Step("after_match", dict(**base, metric=metric, who=(_who(text, roster) or team.who).model_dump()), "An average of these athletes"),))
    if re.search(r"\b(return\w*|com(?:e|ing) back|rebuild\w*)\b", text) and not re.search(r"\b(clear\w*|allowed|safe|ready|can)\b|to play", text):
        who = _who(text, roster)
        athlete = who.athletes[0] if who and len(who.athletes) == 1 else None
        if not athlete:
            raise Refusal("Name the one athlete who is coming back, for example “return plan for " + next(iter(team.twins)) + "”.")
        weeks = int(_number(r"(\d+)\s*-?\s*weeks?", text, 4))
        if not 1 <= weeks <= 12:
            raise Refusal("Plans can run from 1 to 12 weeks.")
        ramps = [dict(name="Your plan", first=0.5, weeks=weeks), dict(name="Two weeks longer", first=0.5, weeks=weeks + 2), dict(name="Straight back", first=1, weeks=0)]
        return Proposal(question, f"Lay out ways to rebuild {athlete}’s load, compared {weeks} weeks from now",
                        (Step("return_plan", dict(**base, athlete=athlete, dose=first["dose"], match=(now + timedelta(7 * weeks)).isoformat(), ramps=ramps), "A load plan, not a clearance"),))
    return None


def _who(text: str, roster) -> Who | None:
    """The players a question names: by code, by any roster category, or by body mass."""
    names = [a for a in roster["athlete"] if re.search(rf"\b{re.escape(a.lower())}\b", text)]
    words = " ".join(str(v).lower() for r in roster.iter_rows() for v in r)
    if unknown := [c for c in re.findall(r"\b[a-z]{1,3}\d{1,3}\b", text) if c not in words]:
        raise Refusal(f"No athlete here is called {unknown[0].upper()}.")
    mass = re.search(r"\b(over|above|under|below)\s+(\d+(?:\.\d+)?)\s*kg", text)
    if "kg" in text and (names or not mass or "body_mass" not in roster.columns or not roster["body_mass"].dtype.is_numeric()):
        raise Refusal("I can only use kilograms to choose athletes by body mass, such as “over 80 kg”, and the roster must hold it.")
    if names:
        return Who(athletes=names)
    where = {}
    for column in roster.columns:
        if column != "athlete" and not roster[column].dtype.is_numeric():
            found = [v for v in roster[column].unique().drop_nulls().sort() if re.search(rf"\b{re.escape(str(v).lower())}s?\b", text)]
            if found:
                where[column] = found
    if mass:
        where["body_mass"] = (float(mass[2]), 1000.0) if mass[1] in ("over", "above") else (0.0, float(mass[2]))
    meant = re.search(r"\bfor (?:the |our |my )?([a-z][a-z'-]*)", text)
    about = "|".join(ALIASES.values()) + "|match|game|final|cup"
    if not where and meant and not ANYONE.fullmatch(meant[1]) and not re.search(rf"\bfor [^,.]*\b({about})\b", text):
        raise Refusal(f"The roster has nobody listed as “{meant[1]}”.")
    return Who(where=where) if where else Who() if re.search(r"\b(everyone|everybody|whole|all players|squad|team)\b", text) else None


def match_days(now: date, on: date, count: int) -> list[date]:
    """Tuesday or Wednesday and Saturday matches: the usual congested pattern, latest ``count`` before ``on``."""
    return [d for k in range((on - now).days) if (d := now + timedelta(k)).weekday() in (2, 5)][-count:] if count else []


def _squad(lab: Lab, question: str, text: str, team: Squad) -> Proposal:
    first = lab.store.get(next(iter(team.twins.values())), "twin")
    asked = next((m for m, words in ALIASES.items() if re.search(rf"\b({words})\b", text)), first["metric"])
    if asked != first["metric"]:
        if not team.models.get(asked):
            raise Refusal(f"No athlete has a model of {named(asked).lower()} yet.")
        team = replace(team, twins=team.models[asked], pools=team.squads.get(asked, ()))
    elif found := NOT_MODELLED.search(text):
        raise Refusal(f"No model here forecasts {found.group(0)}.")
    roster, now = lab.roster(first["dataset"]), team.now or date.fromisoformat(first["now"])
    who = _who(text, roster) or team.who
    people = squad.select(roster, list(team.twins), who)
    if not people:
        raise Refusal("No athlete with a model matches that.")
    label = people[0] if len(people) == 1 else f"{'all ' if len(people) == len(team.twins) else ''}{len(people)} athletes"
    if 1 < len(people) < 5:
        label = ", ".join(people[:-1]) + " and " + people[-1]
    weeks = _number(r"(\d+)\s*-?\s*weeks?", text, None)
    if weeks is not None and not 1 <= weeks <= 12:
        raise Refusal("Plans can run from 1 to 12 weeks.")
    ahead = re.search(r"\b(?:in|within|over|next)\s+(?:the\s+)?(?:next\s+)?(\d+)\s*days?\b", text)
    text = text.replace(ahead[0], "") if ahead else text   # so that a taper's length is not read from it
    days = int(weeks * 7) if weeks else int(ahead[1]) if ahead else team.days
    if not 1 <= days <= 84:
        raise Refusal("Plans can run from 1 to 84 days.")
    base = dict(twins=list(team.twins.values()), pools=list(team.pools), who=who.model_dump(), on=(now + timedelta(days)).isoformat())
    if len(people) == 1 and re.search(r"\b(matters?|sensitiv\w*|drives?|uncertain\w*|best taper|map|grid|sweep|miss\w*|worst)\b", text) and "match" not in text:
        pool = next((p for p in team.pools if team.twins[people[0]] in lab.store.get(p, "pool")["twins"]), None)
        alone = propose(lab, f"{question} {max(1, days // 7)} weeks" if not weeks else question, None, team.twins[people[0]])
        return replace(alone, steps=tuple(replace(s, request={**s.request, "pool": pool}) for s in alone.steps))
    matches = int(_number(r"(\d+)\s*(?:matches|match|games|game)\b", text, 4 if re.search(r"\b(cup|congest\w*|fixture\w*)\b", text) else 0))
    minutes, change = _number(r"(\d+)\s*min", text, 90.0), _number(r"(\d+(?:\.\d+)?)\s*%", text, None)
    if not weeks and not ahead:  # no date was asked for, so look as far ahead as the matches need
        days = next((d for d in range(days, 85) if len(match_days(now, now + timedelta(d), matches)) >= matches), days)
        base["on"] = (now + timedelta(days)).isoformat()
    busy = dict(matches=match_days(now, now + timedelta(days), matches), minutes=minutes, match_rpe=8.0)
    if matches and len(busy["matches"]) < matches:
        raise Refusal(f"Only {len(busy['matches'])} midweek and weekend dates fit in {days} days; choose a later date or fewer matches.")
    if re.search(r"\b(who|which|best placed|highest|rank|how many)\b", text):
        plan = SquadScenario(name=f"{matches} matches, {minutes:g} min" if matches else "Usual week", plan=PlanSpec(**busy) if matches else PlanSpec())
        if len(people) < 2:
            raise Refusal("Comparing players needs at least two of them.")
        what = f"Compare {label} with each other on {named(asked).lower()}, each against their own usual"
        return Proposal(question, f"{what}, on {now + timedelta(days):%d %B}",
                        (Step("rank", dict(**base, plan=plan.model_dump(mode="json"), top=min(3, len(people) - 1)), "Forecasts test results, not match performance"),), (plan,), tool="match")
    hold, lighter = SquadScenario(name="Usual week"), re.search(r"\b(light\w*|less|reduc\w*|rest\w*|manag\w*|cut|lower|fewer)\b", text)
    if matches:
        plans = [SquadScenario(name=f"{matches} matches, {minutes:g} min", plan=PlanSpec(**busy))]
        plans = [plans[0], SquadScenario(name=f"{matches} matches, lighter training", plan=PlanSpec(**busy, volume=1 - (change or 30) / 100, rest_after=1))] if lighter else [hold, plans[0]]
    elif "taper" in text:
        length, cut = int(_number(r"(\d+)\s*-?\s*days?", text, 7)), (40 if change is None else change)
        if not 0 < length <= days or not 0 < cut <= 100:
            raise Refusal("The taper must fit inside the plan and cut between 0 and 100% of volume.")
        plans = [hold, SquadScenario(name=f"{length}-day taper, −{cut:g}%", plan=PlanSpec(taper_days=length, taper_cut=cut / 100))]
    elif re.search(r"\b(stop|time off|detrain\w*)\b", text):
        plans = [hold, SquadScenario(name="Stop training", plan=PlanSpec(volume=0))]
    elif lighter or re.search(r"\b(add|increase|more|build|raise|harder|extra|top.?up)\b", text):
        change = 15 if change is None else change
        if lighter and change > 100:
            raise Refusal("Volume cannot fall by more than 100%.")
        plans = [hold, SquadScenario(name=f"Volume {'−' if lighter else '+'}{change:g}%", plan=PlanSpec(volume=1 + (-change if lighter else change) / 100))]
    else:
        raise Refusal("I did not understand that. Try: " + "; ".join(SQUAD_EXAMPLES[:3]) + ".")
    return Proposal(question, f"Compare {plans[1].name.lower()} with {plans[0].name.lower()} for {label}: {named(asked).lower()} on {now + timedelta(days):%d %B}",
                    (Step("squad", dict(**base, scenarios=[p.model_dump(mode="json") for p in plans], reference=plans[0].name), "Same draws for every plan"),), tuple(plans))


def _need(value, label):
    if not value:
        raise Refusal(f"Choose a {label} first.")
    return value


def _calibration(lab, question, text, dataset, team=None):
    tests, _ = lab.tables(dataset)
    athlete = next((a for a in sorted(set(tests["athlete"]), key=len, reverse=True) if re.search(rf"\b{re.escape(a.lower())}\b", text)), None)
    if not athlete:
        raise Refusal("Name an athlete in this dataset, for example “calibrate " + str(min(tests["athlete"])) + " CMJ”.")
    present = sorted(set(tests.filter(tests["athlete"] == athlete)["metric"]))
    asked = next((m for m, words in ALIASES.items() if re.search(rf"\b({words})\b", text)), None) or next((m for m in present if m.lower() in text), None)
    if asked and asked not in present:
        raise Refusal(f"{athlete} has no {named(asked).lower()} tests.")
    metric = asked or present[0]
    known = next(iter((team.models.get(metric) or team.twins).values()), None) if team else None
    measure = dict(dose=lab.store.get(known, "twin")["dose"]) if known else {}   # the training measure the other models use
    return Proposal(question, f"Fit and validate a model of {named(metric).lower()} for {athlete}",
                    (Step("calibrate", dict(dataset=dataset, athlete=athlete, metric=metric, **measure), "Scores held-out tests against models without training"),))


def approve(lab: Lab, proposal: Proposal, accept_exploratory: bool = False, tick=lambda fraction: None) -> list[dict]:
    """Run exactly the approved steps; the event log names the assistant as the actor."""
    out = []
    for index, step in enumerate(proposal.steps):
        review = dict(question=proposal.question, interpretation=proposal.understood,
                      step=index+1, reason=step.why, exploratory=accept_exploratory)
        request = dict(step.request)
        if accept_exploratory and "accept_exploratory" in CAPABILITIES[step.capability][0].model_fields:
            request["accept_exploratory"] = True
        if step.capability == "research":
            reviewed = lab.look("research", request, tick)
            identity = sha256(canonical(reviewed).encode()).hexdigest()
            out.append(lab._perform("research", request, ACTOR, tick, approval=identity, review=review))
        else:
            out.append(lab._perform(step.capability, request, ACTOR, tick, review=review))
    return out


def with_scenarios(proposal: Proposal, scenarios: list[Scenario]) -> Proposal:
    """The researcher's edits to a comparison, before approval."""
    step = proposal.steps[0]
    if step.capability not in ("simulate", "squad"):
        raise Refusal("Only a scenario comparison can be edited here.")
    return replace(proposal, scenarios=tuple(scenarios), steps=(replace(step, request={**step.request, "scenarios": [s.model_dump(mode="json") for s in scenarios], "reference": scenarios[0].name}),))
