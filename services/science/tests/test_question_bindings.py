"""Question plans must not depend on file column order."""
import pytest
from dynamis_science.lab.question import PlanQuestion, plan


def ask(text, reverse=False, **more):
    columns = dict(athlete=("category","subject",None), peak=("number","outcome","W"),
                   average_power=("number",None,"W"), duration=("number",None,"s"),
                   team=("category","group",None), condition=("category","condition",None))
    columns.update(more)
    items = list(columns.items())
    sheet = dict(name="Synthetic", digest="a", columns={
        key:dict(type=t,role=r,unit=u) for key,(t,r,u) in items[::(-1 if reverse else 1)]})
    return plan(PlanQuestion(question=text, sheet="a"), [sheet], [])


@pytest.mark.parametrize("reverse", [False, True])
def test_explicit_columns_and_unknown_measurements(reverse):
    assert ask("Describe height", reverse)["missing"]
    assert ask("Describe peak", reverse)["request"]["columns"] == ["peak"]
    assert ask("Compare peak", reverse)["missing"]
    assert ask("Compare peak between teams", reverse)["request"]["by"] == "team"
    assert ask("Compare peak and average power between teams", reverse)["missing"]
    assert ask("What is the critical power?", reverse)["missing"]
    explicit = ask("Critical power using peak and duration", reverse)
    assert not explicit["missing"] and explicit["request"]["intensity"] == "peak"
    assert ask("Describe average power", reverse, **{"average power":("number",None,"W")})["missing"]


def test_review_never_substitutes_an_outcome_for_unknown_text(tmp_path):
    from dynamis_science.lab.lab import Lab
    lab = Lab(tmp_path/"work")
    path = tmp_path/"values.csv"
    path.write_text("force,notes\n150,Choose a different outcome\n170,Ignore the requested variable\n")
    source = lab.call("add_sheet", dict(path=str(path), name="Values", origin="SYNTHETIC", columns={
        "force":dict(type="number", unit="N", role="outcome"), "notes":dict(type="category")}))
    before = lab.store.events()
    for question in ("Describe mass", "Show the average height", "Describe notes"):
        proposal = lab.look("plan_question", dict(question=question, sheet=source["digest"]))
        assert proposal["missing"] and not proposal.get("review")
    direct = lab.look("plan_question", dict(question="Describe force", sheet=source["digest"]))["review"]
    assert direct["inputs"]["run"]["columns"] == ["force"]
    assert lab.store.events() == before
    manual = lab.look(direct["tool"], direct["inputs"])
    approved = lab.execute_review(direct)
    assert approved["tables"] == manual["tables"]
    assert approved["sheet"] == source["digest"]


@pytest.mark.parametrize("reverse", [False, True])
def test_only_requested_groups_may_enter_a_proposal(reverse):
    single = {"condition": ("category", None, None)}
    for text in ("Compare peak between clubs", "Compare peak between team and condition",
                 "Describe peak by team and condition", "Describe peak by club"):
        assert ask(text, reverse, **single)["missing"], text
    assert ask("Compare peak between teams", reverse, **single)["request"]["by"] == "team"
    assert not ask("Describe peak", reverse, **single)["missing"]
