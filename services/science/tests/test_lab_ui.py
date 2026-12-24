"""The native workbench, driven through its real controls on a small synthetic squad."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))  # real widths without a screen

from datetime import timedelta  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from dynamis_science.lab import session, synthetic  # noqa: E402
from dynamis_science.lab.lab import Lab  # noqa: E402
from dynamis_science.lab.response import Refusal  # noqa: E402
from dynamis_science.lab.session import QUESTIONS, Session  # noqa: E402
from dynamis_science.lab.squad import SquadScenario, Who  # noqa: E402
from dynamis_science.lab.ui import look, marks  # noqa: E402
from dynamis_science.lab.ui.window import HOME, Window, settle  # noqa: E402


RECORDS = ("load", "after", "change", "programme", "back", "available")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Files chosen on the Data page, a dataset added and every model built, all through the window."""
    app = QApplication.instance() or QApplication([])
    look.apply(app, dark=False)
    files = synthetic.generate_squad(tmp_path_factory.mktemp("source"), positions={"Centre back": (3, 85, 39.0), "Winger": (3, 72, 41.0), "Goalkeeper": (2, 88, 38.0)}, noise_scale=0.6, injured=True)
    window = Window(str(tmp_path_factory.mktemp("lab") / "workspace"))
    window.resize(1440, 900)
    window.show()
    settle(window)
    page = window.pages["data"]
    assert window.here == "data" and page.head.text() == "Add training and test data to begin"
    page.add.click()
    assert "Choose a training file" in said(window)
    for role in ("exposures", "tests", "roster", "injuries"):
        page.take(role, str(files[role]))
    page.name.setText("Test squad")
    page.add.click()
    settle(window)
    assert page.build_button.text() == "Build 16 models"
    page.build_button.click()
    settle(window, 240)
    assert window.here == "questions" and len(window.session.models) == 2
    yield window
    window.close()


@pytest.fixture
def window(built):
    built.session.open(built.session.dataset)
    built.card.hide()
    built.pages["sim"].scale, built.pages["sim"].mix = "own", {}
    for page in ("twin", "scenario"):
        built.pages[page].tool = HOME[page]
    built.pages["scenario"].difference, built.pages["scenario"].lowest = True, False
    built.go("questions")
    return built


def said(window) -> str:
    return " ".join(x.text() for x in window.card.findChildren(type(window.state)) if x.text())


def press(window, title: str) -> None:
    settle(window)   # a button just added is shown on the next turn of the event loop
    next(b for b in window.findChildren(QPushButton) if b.text() == title and b.isVisible()).click()
    settle(window)


def cells(table, column: int) -> list[str]:
    return [table.item(r, column).text() for r in range(table.rowCount())]


def test_every_question_opens_its_lab_with_an_answer(window):
    for q in QUESTIONS:
        if not q.page or session.available(window.session, q):
            assert q.page or q.detail
            continue
        try:
            session.ask(Session(window.session.lab), q)
        except Refusal:
            continue
        window.answer(q)
        settle(window)
        page = window.pages[window.here]
        assert window.here == q.page and page.head.text() and "wrong" not in page.head.text() + said(window), q.title


def test_the_page_shows_the_numbers_of_the_engine(window):
    window.change(who=Who(where={"position": ["Winger"]}))
    window.go("scenario")
    settle(window)
    page = window.pages["scenario"]
    out = window.session.lab.call("squad", window.session.compare())
    overall = out["result"]["groups"][0]["scenarios"][1]["percent"]
    mean = sum(r["scenarios"][1]["percent"]["mean"] for r in out["result"]["athletes"]) / len(out["result"]["athletes"])
    assert overall["mean"] == pytest.approx(mean, abs=1e-6)
    assert session.signed(overall["mean"], "%") in page.head.text()
    shown = dict(zip(cells(page.ladder, 0), cells(page.ladder, 2)))
    for r in out["result"]["athletes"]:
        assert shown[f"{r['athlete']}, winger"] == marks.number(r["scenarios"][1]["percent"]["mean"], 1, True) + "%"


def test_a_slider_changes_the_plan_and_undo_restores_it(window):
    window.go("scenario")
    settle(window)
    page = window.pages["scenario"]
    before, start = page.head.text(), window.session.view
    for value in (18, 16, 14):  # one movement: steps of five percent
        page.dials["volume"].slider.setValue(value)
    settle(window)
    assert window.session.spec().volume == 0.7 and page.head.text() != before
    window.undo.click()
    settle(window)
    assert window.session.view == start and page.head.text() == before


def test_dragging_a_bar_changes_that_day_and_nothing_else(window):
    window.change(plans=(SquadScenario(name="Usual week"), SquadScenario(name="Mine")), selected=1)
    window.go("scenario")
    settle(window)
    page, s = window.pages["scenario"], window.session
    chart = page.chart
    load = list(chart.plans[chart.selected]["load"])
    day = next(d for d in range(3, len(load)) if load[d] > 0)
    window.book.currentWidget().ensureWidgetVisible(chart)

    def at(height):
        scene = chart.low.vb.mapViewToScene(QPointF(day, height))
        return QPointF(chart.mapFromScene(scene))

    def send(kind, where, held=Qt.MouseButton.LeftButton):
        QApplication.sendEvent(chart.viewport(), QMouseEvent(kind, where, chart.viewport().mapToGlobal(where), Qt.MouseButton.LeftButton, held, Qt.KeyboardModifier.NoModifier))
    steps = len(s.undo)
    send(QEvent.Type.MouseButtonPress, at(load[day] * 0.9))
    for share in (0.95, 0.9, 0.8):
        send(QEvent.Type.MouseMove, at(load[day] * share))
        settle(window)
    send(QEvent.Type.MouseButtonRelease, at(load[day] * 0.8), Qt.MouseButton.NoButton)
    settle(window)
    when = s.now + timedelta(days=day)
    assert list(s.spec().days) == [when] and s.spec().days[when] == pytest.approx(0.8, abs=0.03)
    assert not page.result["left_out"]  # otherwise the average is over fewer athletes
    after = chart.plans[chart.selected]["load"]
    assert after[day] == pytest.approx(0.8 * load[day], rel=0.04)
    assert [x for i, x in enumerate(after) if i != day] == pytest.approx([x for i, x in enumerate(load) if i != day])
    assert len(s.undo) == steps + 1 and page.dragging is None
    press(window, "Undo single-day edits")
    assert not s.spec().days


def test_the_chart_works_from_the_keyboard(window):
    window.go("scenario")
    settle(window)
    chart = window.pages["scenario"].chart
    chart.at_day = 0
    load = chart.plans[chart.selected]["load"]
    target = next(d for d in range(1, len(load)) if load[d] > 0)
    for _ in range(target):
        QTest.keyClick(chart, Qt.Key.Key_Right)
    QTest.keyClick(chart, Qt.Key.Key_Down)
    settle(window)
    assert list(window.session.spec().days.values()) == [0.9]


def test_beyond_recorded_loads_is_refused_until_accepted(window):
    window.change(who=Who(athletes=["P01"]))
    window.go("scenario")
    window.edit(volume=2.0)
    settle(window)
    page = window.pages["scenario"]
    assert "cannot be made" in page.head.text() and page.work.isHidden()
    press(window, "Show as exploratory")
    assert page.head.text().startswith("Exploratory: ") and not page.work.isHidden()
    window.edit(volume=0.9)  # a new plan needs its own consent
    settle(window)
    assert not window.session.view.exploratory and "Exploratory" not in page.head.text()


def test_a_plan_can_apply_to_some_athletes_only(window):
    window.go("scenario")
    page = window.pages["scenario"]
    window.edit(only=Who(where={"position": ["Winger"]}), volume=0.7)
    settle(window)
    shown = dict(zip(cells(page.ladder, 0), cells(page.ladder, 2)))
    assert all(v == "0.0%" for k, v in shown.items() if k.startswith("P") and "centre back" in k)
    assert any(v != "0.0%" for k, v in shown.items() if k.startswith("P") and "winger" in k)
    assert page.only.currentText() == "Position: Winger only"


def test_match_day_order_follows_the_chosen_comparison(window):
    window.answer(QUESTIONS[0])
    settle(window)
    page = window.pages["sim"]
    chances = [page.table.item(r, 2).data(marks.MARK)[1] for r in range(1, page.table.rowCount())]
    assert chances == sorted(chances, reverse=True)
    top = " ".join(page.head.text().replace(",", "").split(" most ")[0].split())
    assert all(cells(page.table, 0)[i].split(",")[0] in top for i in range(1, page.top + 1))
    press(window, "Raw")
    assert "cm" in cells(page.table, 4)[1]
    press(window, "Combine outcomes")
    assert "your weights" in page.sub.text() and page.weights.findChildren(type(page.places))
    page.table.cellClicked.emit(1, 0)
    settle(window)
    assert window.here == "scenario" and len(window.session.people()) == 1


def test_single_athlete_tools_ask_for_one_athlete(window):
    page = window.pages["sim"]
    for tool, title in (("taper", "Choose one athlete"), ("miss", "Choose one athlete"), ("matters", "Choose one athlete")):
        window.go("sim", tool)
        settle(window)
        assert page.head.text() == title and not page.save.isEnabled()
    press(window, "P02")
    if "cannot" in page.head.text():  # the range reaches below this athlete's recorded loads
        press(window, "Show as exploratory")
    assert "matters" in page.head.text() and page.table.rowCount() == 5, [x.text() for x in page.notice.findChildren(type(window.state))]
    window.go("sim", "taper")
    settle(window)
    cell = next((r, c) for r in range(page.table.rowCount()) for c in range(2, page.table.columnCount()) if page.table.item(r, c).data(marks.VALUE))
    page.table.cellClicked.emit(*cell)
    settle(window)
    assert window.here == "scenario" and "taper" in window.session.view.plans[1].name


def test_a_late_answer_never_replaces_a_newer_question(window):
    window.answer(QUESTIONS[0])                         # starts calculating
    window.change(who=Who(athletes=["P01"]))            # refused at once
    settle(window)
    assert window.pages["sim"].head.text() == "Choose more athletes"


def test_the_assistant_proposes_and_the_person_decides(window):
    events = len(window.session.lab.store.events(1000))
    window.line.setText("4 matches for the wingers, with lighter training")
    QTest.keyClick(window.line, Qt.Key.Key_Return)
    assert "Assistant proposal" in said(window) and "P04, P05 and P06" in said(window)
    assert len(window.session.lab.store.events(1000)) == events  # nothing ran
    press(window, "Edit as my plan")
    assert window.here == "scenario" and len(window.session.people()) == 3 and len(window.session.spec().matches) == 4
    assert len(window.session.lab.store.events(1000)) == events
    window.ask("who is best placed among the wingers")
    press(window, "Run")
    assert window.here == "sim" and "saved it as" in said(window)
    assert window.session.lab.store.events(1)[0]["actor"] == "assistant"
    window.ask("will this training injure the wingers")
    assert "injur" in said(window).lower() and not any(b.text() == "Run" and b.isVisible() for b in window.findChildren(QPushButton))


def test_saved_results_can_be_recomputed_and_checked(window):
    window.go("scenario")
    settle(window)
    press(window, "Save result")
    assert "Saved as" in said(window)
    window.go("evidence")
    page = window.pages["evidence"]
    assert cells(page.table, 0)[0] == "Plan comparison"
    press(window, "Recompute and compare")
    assert any("Every number matches" in x.text() for x in page.notice.findChildren(type(window.state)))
    press(window, "Check every file")
    assert any("intact" in x.text() for x in page.notice.findChildren(type(window.state)))


def test_reopening_a_workspace_restores_its_models(window):
    again = Session(Lab(window.session.lab.store.folder))
    assert again.models == window.session.models and again.pools == window.session.pools


@pytest.mark.parametrize("dark", [False, True])
def test_pages_fit_a_small_window_and_text_is_readable(window, dark):
    app = QApplication.instance()
    look.apply(app, dark)
    try:
        def light(name):
            channel = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in look.token(name).getRgbF()[:3]]
            return 0.2126 * channel[0] + 0.7152 * channel[1] + 0.0722 * channel[2]
        def contrast(a, b):
            low, high = sorted((light(a), light(b)))
            return (high + 0.05) / (low + 0.05)
        for ground in ("bg", "panel", "raised", "notice"):
            assert contrast("ink", ground) >= 7 and contrast("soft", ground) >= 4.5, ground
        assert min(contrast(f"c{i}", "bg") for i in range(4)) >= 2.4  # each line also has a named button and table column
        window.resize(980, 620)
        for q in (*QUESTIONS[:3], *(q for q in QUESTIONS if q.tool in RECORDS)):
            window.answer(q)
            settle(window)
            area = window.pages[window.here].view
            assert area.widget().minimumSizeHint().width() <= area.viewport().width(), q.title
    finally:
        window.resize(1440, 900)
        look.apply(app, dark=False)


def test_every_control_has_a_name(window):
    from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QSlider, QTableWidget
    for page in window.pages:
        window.go(page)
        settle(window)
        for kind in (QComboBox, QLineEdit, QSlider, QTableWidget, QPushButton, QCheckBox):
            for w in window.findChildren(kind):
                if w.isVisible():
                    words = w.accessibleName() or (w.text() if hasattr(w, "text") else "") or getattr(w, "placeholderText", str)()
                    assert words, (page, w)


def test_stopping_a_build_keeps_the_window_usable(window, tmp_path):
    other = Window(str(tmp_path / "stopped"))
    other.show()
    other.add_sample()
    settle(other)
    other.pages["data"].build_button.click()
    QTest.qWait(400)
    other.pages["data"].stop.click()
    settle(other, 60)
    assert "Stopped" in said(other) and other.pages["data"].build_button.isEnabled() and other.pages["data"].bar.isHidden()
    other.close()


def test_our_names_keep_qt_methods():
    """Our attributes must not hide Qt methods: painting calls them and fails far from the cause."""
    from PySide6.QtWidgets import QMainWindow
    ours = set(vars(Window)) - {"closeEvent", "resizeEvent", "staticMetaObject"} - {n for n in vars(Window) if n.startswith("__")}
    assert not ours & set(dir(QMainWindow))


# repairs from the independent window review --------------------------------------------------------

def test_simulations_say_when_they_go_beyond_the_data_and_ask_again_for_another_plan(window):
    window.session.change(plans=(SquadScenario(name="Usual"), SquadScenario(name="Double", plan=dict(volume=2.0))), selected=1)
    window.go("sim", "match")
    settle(window)
    window.change(exploratory=True)
    settle(window)
    page = window.pages["sim"]
    assert page.head.text().startswith("Exploratory: ") and "Beyond what the data supports" in shown(page.notice)
    window.select(0)
    settle(window)
    assert not window.session.view.exploratory and not page.head.text().startswith("Exploratory")


def shown(widget) -> list[str]:
    return [x.text() for x in widget.findChildren(QLabel)]


def test_a_shorter_date_drops_later_matches_from_the_picture(window):
    window.answer(next(q for q in QUESTIONS if q.title.startswith("How do we train the few")) if "role" in window.session.roster.columns else QUESTIONS[4])
    settle(window)
    window.change(days=7)
    settle(window)
    chart = window.pages["scenario"].chart
    assert len(chart.plans[0]["load"]) == 7 and window.card.isHidden()


def test_the_page_shows_what_the_assistant_ran(window):
    window.session.view.days = 14
    window.ask("who is best placed in 7 days for peak pull force")
    window.change(metric="CMJ_HEIGHT", days=21)
    assert not window.card.isHidden(), said(window)
    press(window, "Run")
    settle(window)
    page = window.pages["sim"]
    assert window.session.view.metric == "IMTP_PEAK_FORCE" and window.session.view.days == 7 and page.tool == "match"
    saved = window.session.lab.store.get(window.session.lab.store.history("rank/")[0]["digest"])
    assert page.request()[1][0].model_dump(mode="json") == saved["request"]
    window.ask("how many players will be below usual after 2 matches")
    assert "Count who" in said(window), said(window)
    press(window, "Run")
    settle(window)
    assert page.tool == "below"


def test_a_choice_the_data_cannot_answer_is_explained(window):
    window.session.change(who=Who(where={"club": ["x"]}))
    window.go("scenario")
    settle(window)
    assert window.pages["scenario"].head.text() == "Nothing to show for this choice" and any("no column" in x for x in shown(window.pages["scenario"].notice))


def test_an_unmoved_drag_is_not_a_step_to_undo(window):
    window.go("scenario")
    settle(window)
    steps, day = len(window.session.undo), window.session.now
    for _ in range(5):
        window.session.edit(days={day: 0.5})
    assert len(window.session.undo) == steps + 1


def test_equal_plans_claim_no_effect(window):
    s = window.session
    s.change(plans=(SquadScenario(name="A"), SquadScenario(name="B")), selected=1)
    title, words = session.describe(s, s.lab.preview("squad", window.request("squad", **s.compare())))
    assert "same result" in words and "below zero" not in words


def test_plan_button_keeps_the_keyboard_and_enter_opens_a_row(window):
    window.activateWindow()
    window.go("scenario")
    settle(window)
    plans = window.pages["scenario"].plans
    first = next(b for b in plans.findChildren(QPushButton) if b.isCheckable())
    first.setFocus()
    first.click()
    settle(window)
    held = QApplication.focusWidget()
    assert held in plans.findChildren(QPushButton) and held.isChecked()
    window.go("sim", "match")
    settle(window)
    table = window.pages["sim"].table
    table.setFocus()
    table.setCurrentCell(1, 0)
    name = table.item(1, 0).data(marks.VALUE)
    QTest.keyClick(table, Qt.Key.Key_Return)
    settle(window)
    assert window.here == "scenario" and window.session.people() == [name]


def test_small_axis_steps_get_enough_decimals():
    assert [marks.places(marks.ticks(*x)) for x in ((0, 0.04), (0, 0.4), (-3, 5), (0, 900))] == [2, 1, 0, 0]


def test_question_cards_show_all_their_words_in_a_small_window(window):
    window.resize(980, 620)
    for _ in range(5):   # words, cards and page settle in turn
        settle(window)
    for b in window.pages["questions"].view.findChildren(QPushButton):
        for words in b.findChildren(QLabel):
            assert words.height() >= words.heightForWidth(words.width()), words.text()
    window.resize(1440, 900)


def test_one_athlete_that_cannot_be_modelled_does_not_stop_the_squad(window, monkeypatch):
    lab, asked = window.session.lab, []

    def call(name, request, **kwargs):
        asked.append(name)
        if name == "calibrate" and request["athlete"] == "P01":
            raise Refusal("Too few tests.")
        return {}
    monkeypatch.setattr(lab, "call", call)
    window.build_models([("P01", "CMJ_HEIGHT"), ("P02", "CMJ_HEIGHT")], "session_rpe")
    settle(window)
    assert asked.count("calibrate") == 2 and "pool" in asked and "P01, jump height: Too few tests." in said(window)


def test_roster_columns_matched_by_hand_are_used(tmp_path):
    files = synthetic.generate_squad(tmp_path, positions={"Winger": (2, 72, 41.0)})
    text = files["roster"].read_text("utf-8")
    files["roster"].write_text(text.replace("athlete", "who is it", 1), "utf-8")
    lab = Lab(tmp_path / "w")
    base = dict(name="x", origin="SYNTHETIC", **{k: str(files[k]) for k in ("exposures", "tests", "roster")})
    with pytest.raises(Refusal):
        lab.call("import_data", base)
    out = lab.call("import_data", dict(**base, roster_columns={"athlete": "who is it"}))
    assert lab.roster(out["digest"])["athlete"].to_list() == ["P01", "P02"]


# answers from the records -------------------------------------------------------------------------------

def open_records(window, tool: str, **change):
    q = next(q for q in QUESTIONS if q.tool == tool)
    window.answer(q)
    if change:
        window.change(**change)
    settle(window)
    settle(window)
    page = window.pages[window.here]
    return page, page.records


def answer_of(window, records) -> dict:
    from dynamis_science.lab.ui.records import CAPABILITY
    name = CAPABILITY[records.tool]
    return window.session.lab.preview(name, window.request(name, **records.request()))["result"]


def test_each_record_question_shows_the_engines_numbers(window):
    page, r = open_records(window, "load")
    found = answer_of(window, r)["athletes"]
    assert [t.split(",")[0] for t in cells(r.table, 0)[1:]] == [x["athlete"] for x in found]
    assert cells(r.table, 3)[1] == f"{found[0]['week']:,.0f} of {found[0]['usual']:,.0f}" and not page.split.isVisible()

    page, r = open_records(window, "after")
    assert cells(r.table, 0)[1:] == [str(x["days"]) for x in answer_of(window, r)["rows"]]

    page, r = open_records(window, "change")
    found = answer_of(window, r)
    beyond = sum(x["low95"] > 0 or x["high95"] < 0 for x in found["athletes"])
    assert page.head.text().startswith(f"{beyond} of {len(found['athletes'])} athletes") and r.more.rowCount() == len(found["testing"])

    page, r = open_records(window, "available")
    found = answer_of(window, r)
    assert f"{found['seasons'][0]['available']['mean']:.0f} of 8 available" in page.head.text() and cells(r.table, 0) == [x["name"] for x in found["seasons"]]
    assert not window.day.isVisible() and window.who.isVisible()


def test_a_return_plan_starts_from_what_the_athlete_already_does(window):
    page, r = open_records(window, "back")
    found = answer_of(window, r)
    athlete = found["athlete"]
    assert athlete in page.head.text() and window.session.people() == [athlete] and r.weeks.isVisible()
    assert r.values["first"] >= min(50, 100 * found["last_week"] - 2.5)
    before = cells(r.table, 2)
    r.dials["ramp"].slider.setValue(0)
    settle(window)
    assert cells(r.table, 0)[0] == "Your plan" and cells(r.table, 2)[0] != before[0]
    window.change(who=Who())
    settle(window)
    assert page.head.text() == "This needs a different choice" and not r.save.isEnabled()


def test_a_programme_says_when_nobody_is_compared_and_asks_for_real_dates(window):
    page, r = open_records(window, "programme", who=Who(where={"position": ["Centre back", "Goalkeeper"]}))
    if page.head.text().endswith("cannot be answered yet"):
        assert "At least" in " ".join(x.text() for x in page.notice.findChildren(type(window.state)))
    r.against.setCurrentIndex(r.against.count() - 1)
    r.against.activated.emit(r.against.currentIndex())
    settle(window)
    assert "Nobody is there to compare with" in page.sub.text() and "starting point" in page.sub.text()
    r.start.setDate(r.start.date().addDays(-3))
    settle(window)
    assert "starting point" not in page.sub.text()


def test_record_answers_are_saved_and_recomputed_like_any_other(window):
    for tool in ("change", "available"):
        page, r = open_records(window, tool)
        press(window, "Save result")
        assert "Saved as" in said(window)
        window.go("evidence")
        evidence = window.pages["evidence"]
        assert cells(evidence.table, 0)[0] == dict(change="Real change", available="Availability")[tool]
        press(window, "Recompute and compare")
        assert any("Every number matches" in x.text() for x in evidence.notice.findChildren(type(window.state)))


def test_leaving_a_record_tool_brings_the_models_back(window):
    page, r = open_records(window, "load")
    page.tabs.buttons["models"].click() if hasattr(page.tabs, "buttons") else page.switch("models")
    settle(window)
    assert page.split.isVisible() and not r.view.isVisible()
    open_records(window, "back")
    window.answer(QUESTIONS[0])
    window.go("scenario", "plans")
    settle(window)
    assert window.pages["scenario"].work.isVisible() and not window.pages["scenario"].records.view.isVisible()


@pytest.mark.parametrize("question, page, tool", [
    ("how many will be available over 6 weeks", "sim", "available"), ("who needs a top up", "twin", "load"), ("has anyone really changed", "twin", "change"),
    ("how many days to recover after a match", "twin", "after"), ("return plan for {back} over 3 weeks", "scenario", "back")])
def test_the_assistant_runs_record_questions_and_the_page_shows_the_same(window, question, page, tool):
    back = session._returning(window.session)
    window.ask(question.format(back=back))
    assert "Assistant proposal" in said(window), said(window)
    press(window, "Run")
    settle(window)
    shown = window.pages[page]
    assert window.here == page and shown.tool == tool, said(window)
    from dynamis_science.lab.ui.records import CAPABILITY
    saved = window.session.lab.store.history(CAPABILITY[tool])[0]
    run, mine = window.session.lab.store.get(saved["digest"])["request"], shown.records.request()
    if tool == "back":
        assert run["athlete"] == mine["athlete"] == back and str(mine["match"]) == run["match"] and mine["ramps"][0] == run["ramps"][0]
    if tool == "available":
        assert str(mine["on"]) == run["on"] and [str(d) for d in mine["seasons"][0]["matches"]] == run["seasons"][0]["matches"]
