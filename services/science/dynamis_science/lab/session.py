"""What the workbench is looking at: who, which outcome, which day and which plans. No Qt, so it is testable.

It turns that state into the same capability requests the command line and the assistant use, and it
holds the question library: what staff ask, set up and ready to run, or honestly marked as not answerable.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

import polars as pl

from . import guide, squad
from .data import label
from .lab import Lab
from .response import Refusal
from .squad import PlanSpec, SquadScenario, Who

MAX_PLANS = 4
USUAL = "Usual week"


@dataclass
class View:
    """Everything undo restores."""
    metric: str = ""
    who: Who = field(default_factory=Who)
    group_by: str | None = None
    days: int = 14
    plans: tuple[SquadScenario, ...] = (SquadScenario(name=USUAL), SquadScenario(name="7-day taper", plan=PlanSpec(taper_days=7, taper_cut=0.35)))
    selected: int = 1
    exploratory: bool = False


class Session:
    def __init__(self, lab: Lab):
        self.lab, self.view, self.undo = lab, View(), []
        self._step: tuple = (None, 0.0)
        self._bodies: dict[str, dict] = {}
        found = lab.store.history("dataset/")
        self.dataset: str | None = found[0]["digest"] if found else None
        self.reload()

    # data and models ---------------------------------------------------------------------------

    def body(self, digest: str) -> dict:
        if digest not in self._bodies:
            self._bodies[digest] = self.lab.store.get(digest)
        return self._bodies[digest]

    def open(self, dataset: str) -> None:
        self.dataset, self.undo = dataset, []
        self.reload()
        self.view = View(metric=self.metrics[0] if self.metrics else "", group_by="position" if "position" in self.roster.columns else None)

    def reload(self) -> None:
        """Find the current models: the newest twin per athlete and outcome for this dataset, and the newest squad models."""
        self.roster = self.lab.roster(self.dataset) if self.dataset else pl.DataFrame({"athlete": []})
        self.models: dict[str, dict[str, str]] = {}
        self.pools: dict[str, str] = {}
        self.built: dict[tuple[str, str], dict[str, str]] = {}   # (outcome, training measure) -> athlete -> newest model
        for row in self.lab.store.history("twin/"):
            t = self.body(row["digest"])
            if t["dataset"] == self.dataset:
                self.built.setdefault((t["metric"], t["dose"]), {}).setdefault(t["athlete"], row["digest"])
        for (metric, _), found in self.built.items():   # one measure at a time: the one with most models, else the newest
            if len(found) > len(self.models.get(metric, {})):
                self.models[metric] = found
        for row in self.lab.store.history("pool/"):
            p = self.body(row["digest"])
            if p["dataset"] == self.dataset and set(p["twins"]) <= set(self.models.get(p["metric"], {}).values()):
                self.pools.setdefault(p["metric"], row["digest"])
        self.models = {m: dict(sorted(a.items())) for m, a in sorted(self.models.items())}
        if self.view.metric not in self.models:
            self.view.metric = next(iter(self.models), "")
        if self.view.group_by is None and "position" in self.roster.columns:
            self.view.group_by = "position"

    @property
    def metrics(self) -> list[str]:
        return list(self.models)

    @property
    def twins(self) -> dict[str, str]:
        return self.models.get(self.view.metric, {})

    def use(self, metric: str | None = None) -> list[str]:
        """The squad model for an outcome, when held-out tests support one."""
        found = self.pools.get(metric or self.view.metric)
        return [found] if found and self.body(found)["status"] == "SUPPORTED" else []

    def signal(self) -> bool:
        return bool(self.use()) or any(self.body(d)["status"] == "SUPPORTED" for d in self.twins.values())

    @property
    def now(self) -> date:
        """The day after the squad's records end."""
        return max(date.fromisoformat(self.body(d)["now"]) for d in self.twins.values())

    @property
    def on(self) -> date:
        return self.now + timedelta(self.view.days)

    # who ---------------------------------------------------------------------------------------

    def people(self, who: Who | None = None) -> list[str]:
        return squad.select(self.roster, list(self.twins), who or self.view.who)

    def categories(self) -> list[str]:
        return [c for c in self.roster.columns if c != "athlete" and not self.roster[c].dtype.is_numeric()]

    def choices(self) -> list[tuple[str, Who]]:
        """Everyone, each roster category, halves by body mass, then each athlete."""
        out = [("Everyone", Who())]
        for column in self.categories():
            out += [(f"{column.replace('_', ' ').capitalize()}: {v}", Who(where={column: [v]})) for v in self.roster[column].unique().drop_nulls().sort()]
        if "body_mass" in self.roster.columns and self.roster["body_mass"].dtype.is_numeric() and self.roster["body_mass"].drop_nulls().len() > 1:
            middle = round(self.roster["body_mass"].median())
            out += [(f"Body mass: under {middle} kg", Who(where={"body_mass": (0, middle - 0.001)})), (f"Body mass: {middle} kg and over", Who(where={"body_mass": (middle, 1000)}))]
        return out + [(a, Who(athletes=[a])) for a in self.twins]

    def who_label(self, who: Who | None = None) -> str:
        who = who or self.view.who
        named = next((name for name, w in self.choices() if w == who), None)
        if named:
            return named.split(": ")[-1]
        return ", ".join(who.athletes) if 0 < len(who.athletes) <= 3 else f"{len(self.people(who))} chosen athletes"

    # plans -------------------------------------------------------------------------------------

    def change(self, step: tuple | None = None, **values) -> None:
        """Every edit goes through here, so undo always restores the previous view. Quick repeats of the same ``step``, such as a moving slider, are one undo."""
        now = time.monotonic()
        if not (step and self.undo and step == self._step[0] and now - self._step[1] < 1):
            self.undo = [*self.undo[-39:], self.view]
        self._step = (step, now)
        if {"plans", "who", "days", "metric"} & set(values):
            values.setdefault("exploratory", False)
        self.view = View(**{**self.view.__dict__, **values})
        self.view.selected = min(self.view.selected, len(self.view.plans) - 1)

    def back(self) -> bool:
        if self.undo:
            self.view, self._step = self.undo.pop(), (None, 0.0)
            return True
        return False

    def spec(self) -> PlanSpec:
        """Settings of the selected plan; when it applies to some athletes only, they are held in its one rule."""
        plan = self.view.plans[self.view.selected]
        return plan.rules[0].plan if plan.rules else plan.plan

    def only(self) -> Who:
        plan = self.view.plans[self.view.selected]
        return plan.rules[0].who if plan.rules else Who()

    def edit(self, only: Who | None = None, name: str | None = None, **values) -> None:
        """Change the selected plan. Matches given as a count are placed on the usual match days."""
        if isinstance(values.get("matches"), int):
            values["matches"] = guide.match_days(self.now, self.on, values["matches"])
        before = self.spec()
        spec = PlanSpec.model_validate({**before.model_dump(), **values})
        moved = sorted(d for d in {*before.days, *spec.days} if before.days.get(d) != spec.days.get(d))
        only, old = self.only() if only is None else only, self.view.plans[self.view.selected]
        name = (name or "").strip() or old.name
        if name != old.name and name in {p.name for p in self.view.plans}:
            raise Refusal("Another plan already has that name.")
        new = SquadScenario(name=name, plan=spec) if only == Who() else SquadScenario(name=name, rules=[squad.Rule(who=only, plan=spec)])
        if new == old:   # a drag that has not moved the value yet is not a step to undo
            return
        self.change(step=(self.view.selected, *values, *moved) if values else None, plans=tuple(new if i == self.view.selected else p for i, p in enumerate(self.view.plans)))

    def add(self) -> None:
        if len(self.view.plans) >= MAX_PLANS:
            raise Refusal(f"Compare up to {MAX_PLANS} plans at a time.")
        names = {p.name for p in self.view.plans}
        name = next(n for i in range(2, 9) if (n := f"Plan {i}") not in names)
        self.change(plans=(*self.view.plans, SquadScenario(name=name, plan=PlanSpec(volume=0.9))), selected=len(self.view.plans))

    def remove(self) -> None:
        if self.view.selected:
            plans = tuple(p for i, p in enumerate(self.view.plans) if i != self.view.selected)
            self.change(plans=plans, selected=self.view.selected - 1)

    # requests ----------------------------------------------------------------------------------

    def _base(self) -> dict:
        return dict(on=self.on.isoformat(), who=self.view.who.model_dump(), accept_exploratory=self.view.exploratory)

    def compare(self) -> dict:
        plans = self.view.plans if len(self.view.plans) > 1 else (*self.view.plans, SquadScenario(name="Same again", plan=self.view.plans[0].plan))
        by = self.view.group_by if self.view.group_by in self.roster.columns else None
        return dict(**self._base(), twins=list(self.twins.values()), pools=self.use(), scenarios=[p.model_dump(mode="json") for p in plans], reference=plans[0].name, group_by=by)

    def rank(self, top: int, scale: str = "own", weights: dict[str, float] | None = None, plan: SquadScenario | None = None) -> dict:
        """``weights`` names the outcomes to combine; without it only the outcome on screen is compared."""
        metrics = list(weights) if weights else [self.view.metric]
        plan = plan or self.view.plans[self.view.selected]
        return dict(**self._base(), twins=[d for m in metrics for d in self.models[m].values()], pools=[p for m in metrics for p in self.use(m)], plan=plan.model_dump(mode="json"),
                    top=top, scale=scale, weights=weights or {})

    def single(self) -> tuple[str, dict]:
        """The one athlete on screen, and the request fields shared by the single-athlete tools."""
        people = self.people()
        if len(people) != 1:
            raise Refusal("Choose one athlete for this.")
        return people[0], dict(twin=self.twins[people[0]], pool=(self.use() or [None])[0], accept_exploratory=self.view.exploratory)

    def team(self) -> guide.Squad:
        return guide.Squad(self.twins, tuple(self.use()), self.view.who, self.view.days, self.now, self.models, {m: tuple(self.use(m)) for m in self.models})


# question library ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Question:
    section: str
    title: str
    detail: str
    page: str = ""                                     # empty when it cannot be answered
    setup: Callable[[Session], dict] | None = None
    needs: tuple[str, ...] = ()                        # roster columns
    tool: str = ""


def _role(name: str) -> Callable[[Session], Who]:
    return lambda s: Who(where={"role": [name]})


def _busy(s: Session, name: str, days: int = 14, **plan) -> SquadScenario:
    return SquadScenario(name=name, plan=PlanSpec(**{**dict(matches=guide.match_days(s.now, s.now + timedelta(days), 4), minutes=90, match_rpe=8), **plan}))


def _plans(*plans: SquadScenario, **view) -> dict:
    return dict(who=Who(), days=14, selected=len(plans) - 1, plans=plans) | view


_usual = SquadScenario(name=USUAL)
_tall = lambda name, **k: SquadScenario(name=name, plan=PlanSpec(**k))  # noqa: E731
MATCH, HEAVY, BACK, AVAILABLE, CHANGED, GROUPS, ONE, LATER, NEVER = "Match week", "Heavy minutes", "Coming back", "Injuries and availability", "Has it changed?", "Groups", "One athlete", "Planned, not possible yet", "Questions it will not answer"
QUESTIONS = (
    Question(MATCH, "Who is best placed for the crucial match?", "Everyone, one week ahead", "sim", lambda s: _plans(_usual, days=7), tool="match"),
    Question(MATCH, "How many athletes will be below their usual level?", "Everyone, after four matches in two weeks", "sim", lambda s: _plans(_usual, _busy(s, "Cup run")), tool="below"),
    Question(MATCH, "Who could start in one position?", "One position, one week ahead", "sim",
             lambda s: _plans(_usual, days=7, who=Who(where={"position": [str(s.roster["position"].drop_nulls()[-1])]})), ("position",), "match"),
    Question(HEAVY, "How do we train the few who carry the most minutes?", "Starters, four matches in two weeks", "scenario",
             lambda s: _plans(_busy(s, "Usual training"), _busy(s, "Lighter training", volume=0.7, rest_after=1), who=_role("Starter")(s)), ("role",)),
    Question(HEAVY, "Rotate, or play the same team?", "Everyone, 90 against 60 minutes", "scenario", lambda s: _plans(_busy(s, "90 minutes each"), _busy(s, "60 minutes each", minutes=60))),
    Question(HEAVY, "Are the reserves doing enough?", "Reserves, with a top-up", "scenario", lambda s: _plans(_usual, _tall("Top-up +15%", volume=1.15), who=_role("Reserve")(s), days=28), ("role",)),
    Question(MATCH, "How long does a match take out of us?", "Everyone, tests by days since a match", "twin", lambda s: dict(who=Who()), tool="after"),
    Question(HEAVY, "Who needs a top-up, and who has done too much?", "Everyone, this week against own weeks", "twin", lambda s: dict(who=Who()), tool="load"),
    Question(BACK, "How do we rebuild load after time away?", "One athlete, three paces, four weeks", "scenario", lambda s: dict(who=Who(athletes=[_returning(s)]), days=28), tool="back"),
    Question(BACK, "Is this athlete back to their own level?", "Tests now against tests before", "scenario", lambda s: dict(who=Who(athletes=[_returning(s)]), days=14), tool="back"),
    Question(AVAILABLE, "How many athletes will be available?", "Everyone, eight weeks, by position", "sim", lambda s: dict(who=Who()), tool="available"),
    Question(AVAILABLE, "What would a prevention programme be worth?", "Same calendar, with and without", "sim", lambda s: dict(who=Who()), tool="available"),
    Question(AVAILABLE, "How often are we injured, and what does it cost?", "Per 1,000 hours, training and matches apart", "sim", lambda s: dict(who=Who()), tool="available"),
    Question(CHANGED, "Is this change real, or test noise?", "Every athlete’s latest tests", "twin", lambda s: dict(who=Who()), tool="change"),
    Question(CHANGED, "How often should we test?", "Chance of seeing a change, by number of tests", "twin", lambda s: dict(who=Who()), tool="change"),
    Question(CHANGED, "Did the programme work?", "One group against the others", "twin", lambda s: dict(who=max((w for _, w in s.choices()[1:]), key=lambda w: -abs(len(s.people(w)) - len(s.twins) / 2))), tool="programme"),
    Question(GROUPS, "Which shared week suits everyone, and who does it suit worst?", "Everyone, three plans", "scenario",
             lambda s: _plans(_usual, _tall("Lighter last 5 days", taper_days=5, taper_cut=0.4), _tall("Harder week", volume=1.12), selected=1, group_by=None)),
    Question(GROUPS, "Does a taper work differently by position?", "Everyone, by position", "scenario", lambda s: _plans(_usual, _tall("7-day taper", taper_days=7, taper_cut=0.35), group_by="position"), ("position",)),
    Question(GROUPS, "Do heavier and lighter athletes respond alike?", "Everyone, by body mass", "scenario", lambda s: _plans(_usual, _tall("Harder week", volume=1.12), group_by="body_mass"), ("body_mass",)),
    Question(ONE, "What does each athlete’s twin know?", "Every athlete’s tests and model", "twin", lambda s: dict(who=Who())),
    Question(ONE, "How long should this athlete’s taper be?", "One athlete, every length and depth", "sim", lambda s: _plans(_usual, who=Who(athletes=[_clearest(s)])), tool="taper"),
    Question(ONE, "Which sessions matter most before the match?", "One athlete, session by session", "sim", lambda s: _plans(_usual, who=Who(athletes=[_clearest(s)])), tool="miss"),
    Question(LATER, "What are our chances over the season?", "Needs a results file"),
    Question(LATER, "Does this work for this one athlete?", "Needs a randomised schedule"),
    Question(LATER, "How much high-speed running will an athlete deliver?", "Needs repeated match tracking"),
    Question(LATER, "Can this athlete make weight without losing strength?", "Needs a body-mass model"),
    Question(LATER, "Do forwards in general recover more slowly?", "Needs data from several teams"),
    Question(NEVER, "Which athlete will get injured?", "No published model can tell; squads can be simulated"),
    Question(NEVER, "Is this athlete cleared to return?", "A medical decision"),
    Question(NEVER, "Give me one readiness score", "It would hide what it is made of"),
    Question(NEVER, "What is the best possible plan?", "The model’s own optimum is unrealistic; compare plans you would really use"),
)


def _clearest(s: Session) -> str:
    """The athlete whose own tests show the training signal most clearly."""
    return max(s.twins, key=lambda a: s.body(s.twins[a])["gate"]["gain"])


def _returning(s: Session) -> str:
    """Whoever is out, or came back last, for a week or more; without an injury file, the first athlete."""
    found = s.lab.injuries(s.dataset).filter(pl.col("athlete").is_in(list(s.twins)))
    long = found.filter(pl.col("returned").is_null() | ((pl.col("returned") - pl.col("date")).dt.total_days() >= 7)).sort(pl.col("returned").fill_null(date.max), "date")
    return str(long["athlete"][-1]) if len(long) else next(iter(s.twins))


def available(s: Session, q: Question) -> str:
    """Why a question cannot be opened on this dataset; empty when it can."""
    if not q.page:
        return q.detail
    if not s.twins:
        return "Build the athletes’ models first."
    missing = [c for c in q.needs if c not in s.roster.columns]
    return f"Needs a {missing[0].replace('_', ' ')} column in the roster." if missing else ""


def ask(s: Session, q: Question) -> None:
    if reason := available(s, q):
        raise Refusal(reason)
    values = q.setup(s)
    if not s.people(values.get("who", Who())):
        raise Refusal("No athlete in this dataset matches that question.")
    s.change(**values)


# words --------------------------------------------------------------------------------------------

def decimals(unit: str) -> int:
    return {"N": 0, "m/s": 3}.get(unit, 1)


def signed(x: float, unit: str) -> str:
    places = decimals(unit)
    text = f"{x:+.{places}f}" if abs(x) >= 0.5 * 10**-places else f"{0:.{places}f}"
    return text.replace("-", "−") + ("%" if unit == "%" else f" {unit}")


def outcome(s: Session, result: dict) -> tuple[str, dict, str]:
    """The number a comparison is about: (unit, selected plan's interval against the reference, who). One athlete is in test units, a group in percent."""
    rows, k = result["result"]["athletes"], min(s.view.selected, len(result["result"]["athletes"][0]["scenarios"]) - 1)
    if len(rows) == 1:
        return result["unit"], rows[0]["scenarios"][k]["difference"], rows[0]["athlete"]
    return "%", result["result"]["groups"][0]["scenarios"][k]["percent"], f"{s.who_label()}, average of {len(rows)}"


def scatter(s: Session, result: dict) -> float:
    """Typical scatter of one test around the model, in the unit of ``outcome``."""
    out = []
    for row in result["result"]["athletes"]:
        t = s.body(s.twins[row["athlete"]])
        sigma = t["parameters"]["sigma"]["median"]
        out.append(sigma if len(result["result"]["athletes"]) == 1 else 100 * sigma * len(t["series"]["value"]) / sum(t["series"]["value"]))
    return sum(out) / len(out)


def describe(s: Session, result: dict) -> tuple[str, str]:
    plan, first = s.view.plans[s.view.selected], s.view.plans[0]
    prefix = "Exploratory: " if result["status"] == "EXPLORATORY" else ""
    if not s.view.selected:
        return f"{prefix}{plan.name} is the reference", "Every other plan is measured against it. Select another plan to see its effect."
    unit, found, who = outcome(s, result)
    title = f"{prefix}{plan.name}: {signed(found['mean'], unit)} against {first.name.lower()}"
    low, high = (round(found[end], decimals(unit)) for end in ("low95", "high95"))   # the claim must match the numbers on screen
    zero = "The two plans give the same result." if low == high == 0 else "All of it is above zero." if low > 0 else "All of it is below zero." if high < 0 else "It includes zero."
    text = f"{who}, {label(s.view.metric).lower()} on {s.on:%A %d %B}. 95% interval {signed(found['low95'], unit)} to {signed(found['high95'], unit)}. {zero}"
    if abs(found["mean"]) < (noise := scatter(s, result)):
        text += f" The change is smaller than the scatter of one test, ±{signed(noise, unit).lstrip('+')}."
    return title, text
