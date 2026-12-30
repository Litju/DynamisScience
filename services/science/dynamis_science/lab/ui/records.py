"""Answers that come from the records themselves: load, recovery, real change, programmes, availability and return.

One panel with its own controls, table and chart. The lab pages host it as extra tools beside their models.
"""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QCheckBox, QComboBox, QDateEdit

from .. import guide
from ..data import DOSES
from ..response import Refusal
from ..session import label
from ..squad import Who
from . import marks
from .parts import Dial, button, choose, grid, row, stack, text

TITLES = dict(load="Load", after="After a match", change="Real change", programme="Programme", back="Return", available="Availability")
CAPABILITY = dict(load="load_check", after="after_match", change="real_change", programme="programme", back="return_plan", available="availability")
WORDS = {"below": "Below", "within": "Usual", "above": "Above"}


class Records:
    """``page`` supplies the heading, the notice line and the session; ``tool`` says which answer is on screen."""

    def __init__(self, page):
        self.page, self.window, self.s, self.tool = page, page.window, page.s, ""
        redraw = lambda key: lambda v: self.set(**{key: v})  # noqa: E731
        self.values = dict(weeks=8, minutes=45, latest=1, baseline=8, smallest=5, first=50, ramp=4, matches=2, ahead=8, keep=75)
        dial = lambda key, title, low, high, step, words: Dial(title, low, high, step, words, redraw(key))  # noqa: E731
        self.dials = dict(
            weeks=dial("weeks", "Compared with", 4, 26, 1, lambda v: f"the {v} weeks before"), minutes=dial("minutes", "Counts as a match from", 15, 90, 15, lambda v: f"{v} minutes"),
            latest=dial("latest", "Tests averaged as “now”", 1, 6, 1, lambda v: "the latest" if v == 1 else f"the latest {v}"), baseline=dial("baseline", "Compared with", 4, 20, 1, lambda v: f"the {v} tests before"),
            smallest=dial("smallest", "Smallest change that matters", 1, 20, 1, lambda v: f"{v}%"), first=dial("first", "First week", 10, 100, 5, lambda v: f"{v}% of usual"),
            ramp=dial("ramp", "Weeks to reach usual", 0, 12, 1, lambda v: str(v) if v else "Straight back"), matches=dial("matches", "Matches a week", 0, 2, 1, str),
            ahead=dial("ahead", "Weeks ahead", 1, 40, 1, str), keep=dial("keep", "Short below", 50, 100, 5, lambda v: f"{v}% of a group"))
        self.own = QCheckBox("Use only this squad’s record")
        self.random = QCheckBox("Athletes were assigned at random")
        for box in (self.own, self.random):
            box.clicked.connect(lambda: self.window.refresh())
        self.against = QComboBox()
        self.against.setAccessibleName("Compared with")
        self.against.activated.connect(lambda: self.window.refresh())
        self.start, self.end = QDateEdit(), QDateEdit()
        for name, box in (("Programme started", self.start), ("Programme ended", self.end)):
            box.setAccessibleName(name)
            box.setCalendarPopup(True)
            box.setDisplayFormat("d MMM yyyy")
            box.setKeyboardTracking(False)
            box.dateChanged.connect(self.dates_given)
        self.period = stack(text("Started", wrap=False), self.start, text("Ended", wrap=False), self.end, text("Compared with", wrap=False), self.against, self.random, spacing=4)
        self.save = button("Save result", self.keep)
        self.said = text(role="small")
        self.table, self.more = marks.table("Results"), marks.table("Details")
        self.table.cellActivated.connect(self.open_athlete)
        self.weeks, self.ahead = marks.WeekChart(), marks.AheadChart()
        self.caption, self.foot = text(role="head"), text(role="small")
        self.side = stack(*self.dials.values(), self.own, self.period, self.said, self.save, None)
        main = stack(self.weeks, self.ahead, self.table, self.caption, self.more, self.foot, None)
        self.view = self.split = row(main, self.side, spacing=24)
        self.view.hide()
        self.dated = self.met = None

    def set(self, **values) -> None:
        self.values |= values
        self.window.refresh()

    def adopt(self, asked: dict) -> None:
        """Settings from an approved assistant request, so the page shows what was run."""
        self.values |= {k: asked[k] for k in ("weeks", "minutes", "latest", "baseline", "smallest") if k in asked}
        if "ramps" in asked:
            self.met = asked["athlete"]
            self.values |= dict(first=round(100 * asked["ramps"][0]["first"]), ramp=asked["ramps"][0]["weeks"])
        if "seasons" in asked:
            days = (date.fromisoformat(asked["on"]) - self.s.now).days
            self.values |= dict(ahead=days // 7, matches=round(len(asked["seasons"][0]["matches"]) / (days / 7)))
            self.own.setChecked(asked.get("rates") == "own")

    def leave(self) -> None:
        self.tool = ""
        self.view.hide()

    def dates_given(self) -> None:
        self.given = True
        self.window.refresh()

    def _dates(self) -> None:
        """A sensible six-week window to begin with; afterwards the dates are the person's own."""
        if self.dated == self.s.dataset:
            return
        self.dated, self.given = self.s.dataset, False
        for box, back in ((self.start, 49), (self.end, 7)):
            box.blockSignals(True)
            d = self.s.now - timedelta(back)
            box.setDate(QDate(d.year, d.month, d.day))
            box.blockSignals(False)

    def comparison(self) -> list[tuple[str, Who | None]]:
        """Everyone else, any one group without these athletes, or nobody."""
        chosen = set(self.s.people())
        rest = [a for a in self.s.twins if a not in chosen]
        groups = [(name, w) for name, w in self.s.choices()[1:] if not w.athletes and (found := self.s.people(w)) and not set(found) & chosen]
        return [*([("Everyone else", Who(athletes=rest))] if rest else []), *groups, ("Nobody", None)]

    def load(self, tool: str) -> None:
        s = self.s
        self.tool = tool
        self.window.forget("page")
        self.view.show()
        shown = dict(load=("weeks",), after=("minutes",), change=("latest", "baseline", "smallest"), programme=("smallest",), back=("first", "ramp"), available=("matches", "ahead", "keep"))[tool]
        for key, dial in self.dials.items():
            dial.setVisible(key in shown)
            dial.put(self.values[key])
        self.own.setVisible(tool == "available")
        self.period.setVisible(tool == "programme")
        for w in (self.table, self.more, self.weeks, self.ahead, self.caption):
            w.hide()
        self.foot.setText("")
        self.said.setText("")
        self.save.setEnabled(False)
        self.page.warn()
        self._dates()
        if tool == "programme":
            options, held = self.comparison(), self.against.currentData()
            choose(self.against, options, held if held in [w for _, w in options] and self.against.count() else options[0][1])
        try:
            request = self.window.request(CAPABILITY[tool], **self.request())
        except (Refusal, ValueError) as error:
            self.page.say("This needs a different choice")
            choices = [button(a, lambda a=a: self.window.change(who=Who(athletes=[a]))) for a in s.people()[:24]] if tool == "back" else []
            return self.page.warn(*([text(str(error)), grid(choices, 8)] if choices else [text(str(error).splitlines()[0])]))
        self.window.work("page", lambda: s.lab.preview(CAPABILITY[tool], request), self.show, self.refuse)

    def dose(self) -> str:
        return self.s.body(next(iter(self.s.twins.values())))["dose"]

    def request(self) -> dict:
        s, v = self.s, self.values
        base = dict(dataset=s.dataset)
        who = s.view.who.model_dump()
        if self.tool == "load":
            return base | dict(dose=self.dose(), who=who, weeks=v["weeks"])
        if self.tool == "after":
            return base | dict(metric=s.view.metric, who=who, minutes=v["minutes"])
        if self.tool == "change":
            return base | dict(metric=s.view.metric, who=who, latest=v["latest"], baseline=v["baseline"], smallest=v["smallest"])
        if self.tool == "programme":
            against = self.against.currentData()
            return base | dict(metric=s.view.metric, who=who, against=against and against.model_dump(), start=self.start.date().toString("yyyy-MM-dd"), end=self.end.date().toString("yyyy-MM-dd"),
                               randomised=self.random.isChecked(), smallest=v["smallest"])
        if self.tool == "back":
            people = s.people()
            if len(people) != 1:
                raise Refusal("Choose the one athlete who is coming back.")
            first, weeks = v["first"] / 100, v["ramp"]
            ramps = [dict(name="Your plan", first=first, weeks=weeks), dict(name="Two weeks longer", first=first, weeks=weeks + 2)] + ([dict(name="Straight back", first=1, weeks=0)] if weeks else [])
            return base | dict(athlete=people[0], dose=self.dose(), match=s.on, ramps=ramps)
        on, k = s.now + timedelta(7 * v["ahead"]), v["matches"]
        play = lambda n: [d for d in guide.match_days(s.now, on, 999) if n == 2 or n == 1 and d.weekday() == 5]  # noqa: E731
        name = lambda n: ("No matches", "One match a week", "Two matches a week")[n]  # noqa: E731
        seasons = [dict(name=name(k), matches=play(k)), dict(name="Same, with prevention programme", matches=play(k), programme=True), *([dict(name=name(k - 1), matches=play(k - 1))] if k else [])]
        by = s.view.group_by if s.view.group_by in s.categories() else None
        return base | dict(on=on, who=who, seasons=seasons, group_by=by, rates="own" if self.own.isChecked() else "football", keep=v["keep"] / 100)

    def refuse(self, error) -> None:
        self.page.say(f"{self.s.who_label()}: this cannot be answered yet")
        self.page.refused(error)

    def show(self, out: dict) -> None:
        self.save.setEnabled(True)
        found = out["result"]
        self.foot.setText(" ".join(x["message"] for x in out["limits"]))
        getattr(self, f"show_{self.tool}")(found)
        if gone := found.get("left_out"):
            self.page.left_out([dict(x, acceptable=False) for x in gone])

    def keep(self) -> None:
        self.window.keep(CAPABILITY[self.tool], self.window.request(CAPABILITY[self.tool], **self.request()))

    def open_athlete(self, r: int, c: int) -> None:
        item = self.table.item(r, 0)
        if a := item and item.data(marks.VALUE):
            self.window.change(who=Who(athletes=[a]))
            self.window.go("scenario", "plans")

    def _who(self, athlete: str) -> dict:
        return dict(text=self.window.named(athlete), value=athlete)

    # answers -------------------------------------------------------------------------------------

    def show_load(self, r: dict) -> None:
        rows = r["athletes"]
        count = lambda state: sum(x["state"] == state and not x["out"] for x in rows)  # noqa: E731
        low, high = count("below"), count("above")
        many = lambda n: f"{n} athlete{'' if n == 1 else 's'}"  # noqa: E731
        self.page.say(f"{many(low) if low else 'Nobody'} did less than in any recent week, {high or 'none'} did more" if low or high else "Everyone’s last seven days look like their own recent weeks",
                      f"{DOSES[self.dose()][0]} in the seven days to {date.fromisoformat(r['now']) - timedelta(1):%A %d %B}, against each athlete’s own weeks with training.")
        most = max(x["week"] / x["usual"] for x in rows)
        top = max(1.6, *(x["high"] / x["usual"] for x in rows), most) * 1.05
        lines = [["", dict(text="Percent of usual week", mark=("axis", 0.0, 100 * top, "%")), "", "", "", ""]]
        for x in rows:
            share = 100 * x["week"] / x["usual"]
            state = "Out injured" if x["out"] else WORDS[x["state"]]
            lines.append([self._who(x["athlete"]), dict(text=f"{share:.0f}% of usual; own weeks {100 * x['low'] / x['usual']:.0f}% to {100 * x['high'] / x['usual']:.0f}%", mark=("interval", 0.0, 100 * top, [(share, share, share, 0)], True, (100 * x["low"] / x["usual"], 100 * x["high"] / x["usual"]))),
                          dict(text=state, bold=state != "Usual"), f"{x['week']:,.0f} of {x['usual']:,.0f}", f"{x['match_minutes_28']:.0f}", x["matches_14"]])
        marks.fill(self.table, [("Athlete", 170, False), ("This week against own weeks (grey)", 0, False), ("", 100, False), (f"Load, {r['unit']}", 120, True), ("Match min, 28 d", 115, True), ("Matches, 14 d", 100, True)], lines, 32)
        self.table.show()

    def show_after(self, r: dict) -> None:
        rows, last = r["rows"], r["reference"]
        lower = [x for x in rows if x["high95"] < 0]
        name = label(self.s.view.metric)
        self.page.say(f"{name} is {marks.number(-lower[0]['mean'], 1)}% lower {self._days(lower[0]['days'])} after a match" if lower else f"No clear drop in {name.lower()} after matches",
                      f"{r['athletes']} athletes, each against their own tests {last} days after a match.")
        ends = [v for x in rows for v in (x["low95"], x["high95"])]
        low, high = min(-2.0, *ends) * 1.1, max(2.0, *ends) * 1.1
        marks.fill(self.table, [("Days after a match", 150, False), ("Difference from own later tests, 95% interval", 0, False), ("", 90, True), ("Tests", 80, True), ("Athletes", 80, True)], [
            ["", dict(text="Percent", mark=("axis", low, high, "%")), "", "", ""], *([str(x["days"]), dict(text=f"{marks.number(x['mean'], 1, True)}% ({marks.number(x['low95'], 1, True)} to {marks.number(x['high95'], 1, True)})", mark=("interval", low, high, [(x["low95"], x["mean"], x["high95"], 0)])),
             "Reference" if x["days"] == last else marks.number(x["mean"], 1, True) + "%", x["tests"], x["athletes"]] for x in rows)])
        self.table.show()

    @staticmethod
    def _days(n: int) -> str:
        return "one day" if n == 1 else f"{n} days"

    def show_change(self, r: dict) -> None:
        t, changed = r["test"], lambda x: x["low95"] > 0 or x["high95"] < 0
        rows = sorted(r["athletes"], key=lambda x: (not changed(x), x["mean"]))
        real = [x for x in rows if changed(x)]
        expected = r["expected_false"]
        name = label(self.s.view.metric).lower()
        self.page.say(f"{len(real)} of {len(rows)} athletes changed beyond test noise" if len(rows) > 1 else f"{rows[0]['athlete']}: {'a real change' if real else 'no change beyond test noise'} in {name}",
                      f"{name.capitalize()}, latest against each athlete’s own earlier tests." + (f" About {expected:.0f} would be flagged by chance alone." if expected >= 0.5 else ""))
        ends = [v for x in rows for v in (x["low95"], x["high95"])]
        low, high = min(0.0, *ends) * 1.05, max(0.0, *ends) * 1.05
        lines = [["", "", dict(text="Percent of own usual", mark=("axis", low, high, "%")), "", ""]]
        for x in rows:
            n = len(x["series"])
            lines.append([self._who(x["athlete"]), dict(text=f"{n} test days", mark=("tests", list(enumerate(x["series"])), max(1, n - 1), self.values["latest"])),
                          dict(text=f"{marks.number(x['mean'], 1, True)}% ({marks.number(x['low95'], 1, True)} to {marks.number(x['high95'], 1, True)})", mark=("interval", low, high, [(x["low95"], x["mean"], x["high95"], 0)])),
                          marks.number(x["mean"], 1, True) + "%", dict(text=x["verdict"].capitalize(), bold=x in real)])
        marks.fill(self.table, [("Athlete", 170, False), ("Tests compared", 130, False), ("Change, 95% interval", 0, False), ("", 70, True), ("What can be said", 195, False)], lines, 32)
        self.table.show()
        smallest = self.values["smallest"]
        self.caption.setText(f"How many tests to see a {smallest}% change")
        marks.fill(self.more, [("Tests averaged as “now”", 190, False), ("Chance of seeing a true change of that size", 0, False), ("", 90, True)], [
            [str(x["tests"]), dict(text=marks.chance(x["chance_seen"]), mark=("meter", x["chance_seen"])), marks.chance(x["chance_seen"])] for x in r["testing"]], 28)
        self.caption.show()
        self.more.show()
        self.said.setText(f"One test day varies by ±{marks.number(t['noise'], 1)}% around an athlete’s level. Two single tests must differ by {marks.number(t['detectable'], 1)}% to be told apart."
                          + (f" {t['icc']:.0%} of the spread between tests in this squad is real difference between athletes." if t["icc"] is not None else ""))

    def show_programme(self, r: dict) -> None:
        first = "" if self.given else " The dates are only a starting point: set when the programme really began and ended."
        e, name = r["effect"], label(self.s.view.metric).lower()
        size = f"{marks.number(e['mean'], 1, True)}% (95% interval {marks.number(e['low95'], 1, True)} to {marks.number(e['high95'], 1, True)})"
        if r["compared"]:
            clear = e["verdict"].split(",")[0]
            self.page.say(f"They gained more {name} than the others" if clear == "higher" else f"They gained less {name} than the others" if clear == "lower" else "No difference that matters between the groups" if clear.startswith("no change") else "The groups cannot be told apart",
                          f"Difference in change: {size}, for the same starting level. {r['groups']['followed']} athletes against {r['groups']['others']}.{first}")
        else:
            self.page.say(f"They changed by {size}", "Nobody is there to compare with, so this is a change and not the programme’s effect." + first)
        every = [x["change"] for x in r["athletes"]]
        reach = max(1.0, *(abs(v) for v in every)) * 1.1
        rows = sorted(r["athletes"], key=lambda x: (not x["followed"], -x["change"]))
        d = marks.digits(self.s.body(next(iter(self.s.twins.values())))["unit"])
        marks.fill(self.table, [("Athlete", 170, False), ("Group", 120, False), ("Change, percent", 0, False), ("Before", 90, True), ("After", 90, True), ("", 80, True)], [
            ["", "", dict(text="Percent", mark=("axis", -reach, reach, "%")), "", "", ""], *([self._who(x["athlete"]), "Followed it" if x["followed"] else "Did not", dict(text=f"{marks.number(x['change'], 1, True)}%", mark=("interval", -reach, reach, [(x["change"],) * 3 + (0 if x["followed"] else 1,)])),
             marks.number(x["before"], d), marks.number(x["after"], d), marks.number(x["change"], 1, True) + "%"] for x in rows)], 30)
        self.table.show()
        if x := r["response"]:
            self.said.setText(f"Do athletes respond differently? The spread beyond the other group is {marks.number(x['sd'], 1)}% (95% interval {marks.number(x['low95'], 1)} to {marks.number(x['high95'], 1)}). "
                              + ("It is clear." if x["low95"] > 0 else "It includes zero, so there is no evidence that some respond and others do not."))

    def show_back(self, r: dict) -> None:
        share = min(100, 5 * round(20 * r["last_week"]))
        if self.met != r["athlete"]:   # begin where the athlete already is; after that the dial is the person's own
            self.met = r["athlete"]
            if share > self.values["first"]:
                return self.set(first=share)
        mine, on = r["options"][0], date.fromisoformat(r["match"])
        day = lambda x: f"{(d := date.fromisoformat(x)).day} {d:%B}"  # noqa: E731
        self.page.say(f"By {on:%A %d %B}, {r['athlete']} would be back to {mine['four_weeks']:.0%} of their usual four-week load",
                      f"Away {r['days_away']} days from {day(r['away'])}" + (f", training again since {day(r['back'])}" if r["back"] else ", not training yet") + f". Found from {r['basis']}. Usual week: {r['usual_week']:,.0f} {r['unit']} in {r['sessions_a_week']} sessions; last week: {r['last_week']:.0%} of it.")
        self.weeks.show_weeks(r["before"], r["usual_week"], [(o["name"], o["dose"]) for o in r["options"]], f"Load per week, {r['unit']}")
        self.weeks.show()
        marks.fill(self.table, [("Plan", 0, False), ("Sessions by the match", 150, True), ("Four-week load", 120, True), ("Largest weekly rise", 140, True), ("Load rebuilt by", 130, True)], [
            [o["name"], o["sessions"], f"{o['four_weeks']:.0%}", f"{o['rise']:.0%} of usual" if o["rise"] > 0 else "None", day(o["rebuilt"])] for o in r["options"]])
        self.table.show()
        rows = [x for x in r["levels"] if "percent" in x]
        self.caption.setText("Tests since the return, against their own level before" if rows else "No test since the return can be compared yet")
        self.caption.show()
        if rows:
            low, high = min(90.0, *(x["low95"] for x in rows)) - 2, max(105.0, *(x["high95"] for x in rows)) + 2
            marks.fill(self.more, [("Test", 170, False), ("Percent of own earlier level, 95% interval", 0, False), ("", 80, True), ("Chance within 5% or above", 190, True)], [
                ["", dict(text="Percent", mark=("axis", low, high, "%")), "", ""], *([label(x["metric"]), dict(text=f"{x['percent']:.0f}% ({x['low95']:.0f} to {x['high95']:.0f})", mark=("interval", low, high, [(x["low95"], x["percent"], x["high95"], 0)], True, (99.8, 100.2))),
                 f"{x['percent']:.0f}%", marks.chance(x["chance_near"])] for x in rows)])
            self.more.show()
        self.said.setText("In men’s professional football, the first match after 8 or more days out had 1.9 times the usual injury rate, and each extra session before it went with 7% lower odds. That is a group average, not this athlete’s risk.")

    def show_available(self, r: dict) -> None:
        first, n = r["seasons"][0], r["squad"]
        a = first["available"]
        short = first["groups"][0]
        self.page.say(f"About {a['mean']:.0f} of {n} available on an average day, {a['low80']:.0f} to {a['high80']:.0f} likely",
                      f"{first['name']} until {date.fromisoformat(r['on']):%A %d %B}. " + (f"Chance that some match finds fewer than {short['need']} fit: {marks.chance(short['short'])}." if short["short"] is not None else ""))
        self.ahead.show_ahead(self.s.now, [(x["name"], x["timeline"]) for x in r["seasons"]], n)
        self.ahead.show()
        gap = lambda x: "Reference" if not x["against_first"] else f"{marks.number(x['against_first']['mean'], 0, True)} ({marks.number(x['against_first']['low80'], 0, True)} to {marks.number(x['against_first']['high80'], 0, True)})"  # noqa: E731
        span = lambda x: f"{x['mean']:.0f} ({x['low80']:.0f} to {x['high80']:.0f})"  # noqa: E731
        marks.fill(self.table, [("Calendar", 0, False), ("Injuries", 95, True), ("Days lost", 125, True), ("Days against the first", 160, True), ("Chance of fewer days", 150, True)], [
            [x["name"], span(x["injuries"]), span(x["days_lost"]), gap(x), marks.chance(x["against_first"]["fewer"]) if x["against_first"] else ""] for x in r["seasons"]])
        self.table.show()
        groups = [[g["group"], f"{g['need']} of {g['size']}", *(dict(text=marks.chance(x["groups"][i]["short"]), mark=None) for x in r["seasons"])] for i, g in enumerate(first["groups"]) if g["short"] is not None]
        if groups:
            self.caption.setText("Chance that at least one match finds a group short")
            self.caption.show()
            marks.fill(self.more, [("Group", 0, False), ("Short below", 110, True), *((x["name"].replace("prevention ", ""), 150, True) for x in r["seasons"])], groups, 30)
            self.more.show()
        said = []
        for x in r["record"]["settings"]:
            own = f"{marks.number(x['rate'], 1)} (95% interval {marks.number(x['low95'], 1)} to {marks.number(x['high95'], 1)})" if x["rate"] is not None else "no hours on record"
            said.append(f"{x['setting'].capitalize()}: {x['injuries']} injuries on record, {own} per 1,000 hours, {x['days_lost']} days lost. Elite men’s football: {x['published']}.")
        self.said.setText("The grey band and all ranges are 80%. " + " ".join(said) + ("" if r["record"]["settings"][0]["injuries"] + r["record"]["settings"][1]["injuries"] else " No injury file was imported, or it has none for these athletes."))


__all__ = ["CAPABILITY", "TITLES", "Records"]
