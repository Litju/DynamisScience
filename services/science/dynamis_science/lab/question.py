"""A question in plain words becomes a typed request that a person can read and change. Nothing is run here.

No language model is used: words are matched against the methods of the lab and the names in the workspace. So it works offline, gives the
same answer every time, and text can never do more than fill in a form. What it does not understand, it says.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import Field

from .sheets import role
from .squad import Request

DECLINED = [
    (r"\b(injur\w*|get hurt|strain|tear)\b.*\b(who|risk|predict|likely|chance|will)\b|\b(who|risk|predict|likely|chance|will)\b.*\b(injur\w*|get hurt)\b", "Who will get injured cannot be told from such data: no published model has held up elsewhere. The Availability lab works with squad rates instead."),
    (r"\b(can|may|should|is|are)\b.*\b(play|fit to play|cleared?|return to play)\b", "Whether a person may play is a shared medical decision. The Return lab shows how far they are from their own level."),
    (r"\b(diagnos\w*|treat(ment)? for|medicat\w*|dose of|prescri\w*)\b", "This is a medical question, and the lab does not answer those."),
    (r"\b(acute.?chronic|acwr|safe load|danger zone|readiness score)\b", "There is no safe load ratio or readiness score that holds. The Load lab shows a person's load against their own past weeks."),
]
INTENTS = [  # first match wins: the narrow ones stand first
    ("visits", r"\b(visit change|compare visits|changes? across visits|visits for)\b"),
    ("trace", r"\b(processed trace|force trace|velocity trace|trace summary)\b"),
    ("capacity", r"\b(critical (power|speed)|w ?prime|w['′]|d['′]|anaerobic work capacity)"),
    ("reliability", r"\b(reliab\w*|typical error|repeatab\w*|test.?retest|icc|smallest detectable|noise of)\b"),
    ("search", r"\b(best plan|find (a|the) plan|optim\w*|best way to train|plan that)\b"),
    ("project", r"\b(what (would )?happens? if|what if|if (we|they|he|she|i) (train|do|did|run|cut|add|stop|rest))\b"),
    ("experiment", r"\b(randomi\w*|experiment|trial|does .* work|how many (persons|people|athletes|subjects) do (we|i) need|sample size|power analysis)\b"),
    ("fit", r"\b(respond\w*|response (to|of)|effect of .* (on|over)|depends? on .* over time|fad(e|es|ing)|model)\b"),
    ("place", r"\bcompared? (to|with) (others|persons|people|athletes) (like|alike|of the same)\b|\bnormal for\b|\bagainst others\b"),
    ("adjust", r"\b(adjust\w*|held equal|same (size|mass|weight|age)|taking .* into account|allowing for|corrected for)\b"),
    ("compare", r"\b(compare|differen\w*|between (the )?(groups?|teams?|sexes|conditions?)|(higher|lower|better|worse|stronger|faster|more|less) (in|than)|versus|vs)\b"),
    ("relate", r"\b(relat\w*|correlat\w*|associat\w*|link\w*|go(es)? with|together)\b"),
    ("trend", r"\b(over time|trend|develop\w*|progress\w*|chang\w* since)\b"),
    ("describe", r"\b(describe|summar\w*|average|mean|spread|typical|distribution|range|how (high|low|much|many))\b"),
]

SPEED, SPAN = ("W", "W/kg", "m/s", "km/h"), ("s", "min")


class TwinSelection(Request):
    dataset: Annotated[str, Field(min_length=1, max_length=128)]
    athlete: Annotated[str, Field(min_length=1, max_length=128)]
    metric: Annotated[str, Field(min_length=1, max_length=128)]
    dose: Literal["volume_load", "session_rpe", "sets"]


# These actions always need explicit choices. A question never supplies a file
# path, selects evidence on the user's behalf or moves a revision pointer.
WORKFLOWS = (
    (r"\b(?:calibrat\w*|refit)\b.*\btwins?\b", "calibrate", "ask",
     ["dataset", "person", "metric", "exposure"], "Choose the source and measurements. Review the fit settings before saving a twin."),
    (r"\bexport\b.*\b(?:report|brief|record|result|evidence)s?\b", "export", "briefs",
     ["saved record"], "Choose one saved record to export with its lineage. Files go to this workspace's exports folder."),
    (r"\b(?:write|draft|create|prepare|compose)\b.*\bbrief\b", "write_brief", "briefs",
     ["question", "saved results", "conclusion"], "Choose supporting evidence and write your own interpretation. Each source keeps its original cautions."),
    (r"\b(?:reopen|restore|view|show)\b.*\b(?:previous|earlier|older|history|revision)\b", "restore_sheet", "sheet",
     ["sheet revision"], "Inspect an earlier sheet before deciding whether to make it current."),
    (r"\bcompare\b.*\b(?:models|model revisions|model versions)\b", "compare_models", "models",
     ["model revisions"], "Compare consecutive revisions of the same model against later observations."),
)


class PlanQuestion(Request):
    """Turn a question in plain words into a request that can be read, changed and then run. It runs nothing."""
    question: Annotated[str, Field(min_length=3, max_length=500)]
    sheet: str | None = None        # the sheet to look at first
    model: str | None = None
    twin: TwinSelection | None = None


def _words(name: str) -> str:
    return re.sub(r"[\W_]+", " ", name.lower()).strip()


def mentioned(text: str, names: list[str]) -> list[str]:
    """Names that stand in the text as whole words, in the order in which they are mentioned; longer names win over shorter ones inside them."""
    found, left = [], f" {_words(text)} "
    for n in sorted(names, key=lambda n: -len(_words(n))):
        w = _words(n)
        hit = re.search(rf" {re.escape(w)}(e?s)? ", left) if w else None
        if hit:
            found.append((hit.start(), n))
            left = left[:hit.start()] + " " + "·" * (hit.end() - hit.start() - 2) + " " + left[hit.end():]
    return [n for _, n in sorted(found)]


def numbers(text: str) -> dict:
    """Percent changes and days, only where the words around them say what they are."""
    out, t = {}, text.lower()
    if m := re.search(r"(\d+(?:\.\d+)?) ?(?:%|percent) (more|less|fewer|higher|lower)", t) or re.search(r"(more|less|cut|increase|reduce|add)\D{0,25}?(\d+(?:\.\d+)?) ?(?:%|percent)", t):
        a, b = m.groups()
        value, word = (float(a), b) if a[0].isdigit() else (float(b), a)
        out["percent"] = max(0., 100 - value) if word in ("less", "fewer", "lower", "cut", "reduce") else 100 + value
    elif re.search(r"\b(stop|no training|rest completely|do nothing)\b", t):
        out["percent"] = 0.
    if m := re.search(r"(\d+) ?(day|week|month)s?\b", t):
        out["days"] = int(m[1]) * dict(day=1, week=7, month=30)[m[2]]
    return out


def plan(r: PlanQuestion, sheets: list[dict], models: list[dict]) -> dict:
    """sheets: digest, name, columns. models: digest, name, outcome, exposures. The first of each is the one the person has open."""
    for pattern, why in DECLINED:
        if re.search(pattern, r.question.lower()):
            return dict(understood=False, declined=True, say=why, missing=[])
    for pattern, tool, screen, missing, message in WORKFLOWS:
        if re.search(pattern, r.question.lower()):
            selected = tool == "calibrate" and r.twin is not None
            return dict(understood=True, declined=False, capability=tool, screen=screen,
                        missing=[] if selected else list(missing), say=message,
                        request=r.twin.model_dump() if selected else {})
    intent = next((k for k, p in INTENTS if re.search(p, r.question.lower())), None)
    if intent is None:
        return dict(understood=False, declined=False, say="This question was not understood. Name what you measured, and say compare, relate, describe, or what would happen if.", missing=[])
    if intent == "experiment":
        return dict(understood=True, declined=False, screen="trials", say="Register an experiment: say who, which two conditions, and which difference matters. Chance then decides who gets what.", missing=["who", "conditions", "smallest difference"], capability="register_experiment", request={})
    n, missing = numbers(r.question), []
    if intent in ("project", "search"):
        if not models:
            return dict(understood=True, declined=False, screen="models", say="This needs a fitted model first. Fit one on repeated tests and what the persons were exposed to.", missing=["model"], capability="fit_model", request={})
        variables = list(dict.fromkeys(
            [v for m in models for v in (m["outcome"], *m["exposures"])]
            + [c for s in sheets for c, spec in s["columns"].items()
               if spec["type"] in ("number", "integer") and spec["role"] not in ("subject", "time")]
        ))
        named = {_words(v) for v in mentioned(r.question, variables)}
        compatible = [m for m in models if named <= {_words(v) for v in (m["outcome"], *m["exposures"])}]
        if selected := next((m for m in compatible if m["digest"] == r.model), None):
            compatible = [selected]
        if len(compatible) != 1:
            capability = "search_plans" if intent == "search" else "project_model"
            say = ("More than one model fits those variables. Choose the model to use."
                   if compatible else "No fitted model contains all the named variables. Choose or fit a compatible model.")
            return dict(understood=True, declined=False, screen="models", capability=capability,
                        request={}, say=say, missing=["which model"],
                        model_choices=[{k: m[k] for k in ("digest", "name")} for m in compatible])
        m = compatible[0]
        only = mentioned(r.question, m["exposures"])
        if intent == "search":
            goal = "lower" if re.search(r"\b(lower|less|reduce|minimi\w*|lowest)\b", r.question.lower()) else "higher"
            days = n.get("days", 28)
            if not 1 <= days <= 365:
                return dict(understood=False, declined=True, missing=["duration"], say="Choose a duration from 1 to 365 days.")
            phases = [7] * (days // 7) if days % 7 == 0 and 7 <= days <= 56 else [days] if days <= 120 else [days // 4 + int(i < days % 4) for i in range(4)]
            return dict(understood=True, declined=False, screen="models", capability="search_plans", request=dict(model=m["digest"], goal=goal, phases=phases), say=f"Look for the plan that makes {m['outcome']} as {'low' if goal == 'lower' else 'high'} as possible in the model “{m['name']}”. Check the limits: they decide much of the answer.", missing=[])
        days = n.get("days", 28)
        if "percent" not in n:
            missing.append("how much more or less")
        change = n.get("percent", 120.)
        phase = dict(days=days, percent=change) | (dict(only=only[0]) if len(only) == 1 and len(set(m["exposures"])) > 1 else {})
        return dict(understood=True, declined=False, screen="models", capability="project_model", missing=missing, say=f"Compare going on as usual with {change:g}% of usual {only[0] if only else ' and '.join(dict.fromkeys(m['exposures']))} for {days} days, in the model “{m['name']}”.",
                    request=dict(model=m["digest"], days=days, plans=[dict(name="As usual", phases=[dict(days=days, percent=100)]), dict(name=f"{change:g}% of usual", phases=[phase])]))
    if not sheets:
        return dict(understood=True, declined=False, screen="sheet", say="There is no sheet yet. Bring in a table first.", missing=["sheet"], capability="add_sheet", request={})
    # Only an explicit selection may break a tie between equally matching sheets.
    hits = [mentioned(r.question, list(s["columns"])) for s in sheets]
    # critical power needs an intensity and a duration, whether they are named or not
    fits = lambda s: intent == "capacity" and all(any(x["unit"] in u for x in s["columns"].values()) for u in (SPEED, SPAN))       # noqa: E731
    scores = [(fits(sheet), len(hit)) for sheet, hit in zip(sheets, hits)]
    tied = [i for i, score in enumerate(scores) if score == max(scores)]
    best = next((i for i in tied if sheets[i]["digest"] == r.sheet), None)
    if best is None:
        if len(tied) > 1:
            return dict(understood=True, declined=False, screen="sheet", capability="view_sheet", request={},
                        missing=["which sheet"], say="Several sheets match. Open the intended revision and ask again.")
        best = tied[0]
    s, named = sheets[best], hits[best]
    c = s["columns"]
    spellings = [_words(x) for x in c]
    if any(spellings.count(_words(x)) > 1 for x in named):
        return dict(understood=True, declined=False, screen="sheet", capability="view_sheet", request={},
                    missing=["distinct column names"], say="Several columns have the same spoken name. Choose them manually.")
    number = [x for x in named if c[x]["type"] in ("number", "integer") and c[x]["role"] not in ("subject", "time")]
    group = [x for x in named if c[x]["type"] in ("category", "boolean") and c[x]["role"] != "subject"]
    who, when = role(c, "subject"), role(c, "time")
    request: dict = dict(method=intent)
    if intent == "fit":
        after = re.search(r"\bof (.+?) on (.+)", r.question.lower())
        out = next((x for x in number if after and mentioned(after[2], [x])), next((x for x in number if c[x]["role"] != "exposure"), None))
        load = [x for x in number if x != out]
        if out and load and (by := [x for x in group if x in named]):       # a group that may change the response
            missing = [w for w, v in (("a subject column", who), ("a time column", when)) if not v]
            return dict(understood=True, declined=False, screen="stats", capability="analyse", missing=missing, sheet=s["digest"], request=dict(method="respond", outcomes=[out], exposures=load[:1], moderators=by[:2]),
                        say=f"See whether the response of {out} to {load[0]} depends on {' and '.join(by[:2])}, from the sheet {s['name']}.")
        missing = [w for w, v in (("what is measured", out), ("what the persons were exposed to", load), ("a subject column", who), ("a time column", when)) if not v]
        return dict(understood=True, declined=False, screen="models", capability="fit_model", missing=missing, sheet=s["digest"], request=dict(name=f"{out or s['name']} and {', '.join(load) or 'time'}", outcome=out, exposures=[dict(column=x) for x in load[:3]]),
                    say=f"Fit a model of {out or 'a measurement'} in {s['name']}{f' with {chr(44).join(load)} as exposure' if load else ''}, and judge it on later tests.")
    if intent in ("visits", "trace"):
        from .domains import UNITS
        if len(number) == 1:
            request["outcome"] = number[0]
        else:
            missing.append("one numeric outcome")
        if not who or not when or not role(c, "protocol"):
            missing.append("subject, time and protocol roles")
        if intent == "visits":
            domains = mentioned(r.question, list(UNITS))
            if len(domains) == 1:
                request["domain"] = domains[0]
            else:
                missing.append("one performance domain")
            say = "Compare the first and last observed visits for each person"
        else:
            gaps = re.findall(r"\b(?:maximum|max) gap (\d+(?:\.\d+)?) (s|seconds?|ms|milliseconds?)\b", r.question.lower())
            if len(gaps) == 1 and 0 < float(gaps[0][0]) <= 86400:
                request["maximum_gap_seconds"] = float(gaps[0][0]) / (1000 if gaps[0][1].startswith("m") else 1)
            else:
                missing.append("one maximum gap in seconds or milliseconds")
            if not role(c, "trial"):
                missing.append("trial column")
            say = "Summarize the observed trace within each trial"
    elif intent == "describe":
        request["columns"] = number
        missing = [] if request["columns"] else ["which column"]
        if len(group) == 1:
            request["by"] = group[0]
        elif group or re.search(r"\b(by|for each|in each|per|within)\b", r.question.lower()):
            missing.append("one grouping column")
        say = f"Describe {', '.join(request['columns']) or 'a column'}{f' for each {group[0]}' if 'by' in request else ''}"
    elif intent == "relate":
        request["columns"] = number
        missing = [] if len(number) > 1 else ["two number columns"]
        say = f"Relate {' and '.join(number) or 'two columns'}"
    elif intent in ("compare", "adjust"):
        out = number[0] if number and (len(number)==1 or intent=="adjust") else None
        if intent == "compare" and len(group) > 1:
            group = []
        request |= dict(outcome=out, by=group[0] if group else None) | (dict(equal=number[1:] + [g for g in group[1:]]) if intent == "adjust" else {})
        missing = [w for w, v in (("what to compare", out), ("which groups or conditions", group), *([("what to hold equal", request["equal"])] if intent == "adjust" else [])) if not v]
        say = f"Compare {out or 'a measurement'} between the values of {group[0] if group else 'a group column'}" + (f", with {', '.join(request['equal'])} held equal" if request.get("equal") else "")
    elif intent == "place":
        request |= dict(outcome=number[0] if number else None, equal=number[1:], within=group[0] if group else None)
        missing = ([] if number else ["what to compare"]) + ["which person"]
        say = f"Place one person among others alike in {number[0] if number else 'a measurement'}"
    elif intent == "reliability":
        candidates = [x for x in c if c[x]["role"] == "trial"]
        trials = candidates[0] if len(candidates)==1 else None
        number = [x for x in number if x not in candidates]
        request |= dict(outcome=number[0] if len(number)==1 else None, trials=trials)
        missing = [w for w, v in (("what is measured", request["outcome"]), ("which column holds the trial", trials)) if not v]
        say = f"Reliability of {request['outcome'] or 'a measurement'} between trials"
    elif intent == "capacity":
        def unit(*units):
            choices = [x for x in c if c[x]["unit"] in units and c[x]["type"] in ("number","integer")
                       and c[x]["role"] not in ("subject","trial","time")]
            explicit = [x for x in choices if x in named]
            eligible = explicit or [x for x in choices if c[x]["role"] != "exposure"]
            return eligible[0] if len(eligible)==1 else None
        request |= dict(intensity=unit(*SPEED), duration=unit(*SPAN))
        missing = [w for w, v in (("a column with power or speed and its unit", request["intensity"]), ("a column with duration and its unit", request["duration"])) if not v]
        say = "Critical power or speed of each person"
    else:
        request |= dict(outcome=number[0] if number else None)
        missing = ([] if number else ["what is measured"]) + ["which person"]
        say = f"Follow {number[0] if number else 'a measurement'} of one person over time"
    return dict(understood=True, declined=False, screen="stats", capability="analyse", sheet=s["digest"], request={k: v for k, v in request.items() if v is not None}, missing=missing, say=f"{say}, from the sheet {s['name']}.")
