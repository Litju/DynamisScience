from datetime import date, timedelta

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.studio import research
from dynamis_science.lab.studio.conduct import inspect_conduct


def test_conduct_follows_registration_and_original_revision(tmp_path):
    lab = Lab(tmp_path / "lab")
    dates = [(date.today()+timedelta(days=i+3)).isoformat() for i in range(16)]
    request = dict(name="Rides", question="Does heat training raise power?", design="one person",
                   conditions=["Cool","Heat"], persons=["R1"], pairs=8, outcome="power", unit="W",
                   smallest=5, noise=4, seed=284, masking="assessor", washout_days=1,
                   rest="Overnight recovery", measurement_dates=dates)
    plan = lab.call("register_experiment", request)
    path = tmp_path/"rides.csv"
    data = ["who,session,day,given,power"]
    for who, n, condition in reversed(plan["tables"][0]["rows"]):
        actual = condition if n != 1 else "Different"
        data.append(f"{who},{n},{dates[n-1]},{actual},{300+n%5}")
    path.write_text("\n".join(data)+"\n", encoding="utf8")
    fields = dict(who=dict(type="category", role="subject"), session=dict(type="integer", role="trial"),
                  day=dict(type="date", role="time"), given=dict(type="category", role="condition"),
                  power=dict(type="number", role="outcome", unit="W"))
    sheet = lab.call("add_sheet",dict(path=str(path), name="Rides", origin="SYNTHETIC", columns=fields))
    args = dict(experiment=plan["digest"], sheet=sheet["digest"], outcome="power",
                session="session", received="given", masking_confirmed=True)
    out = research.ask(lab,dict(capability="analyse_experiment",request=args,keep=True))
    detail = out["conduct_detail"]
    assert not out["kept"] and detail["flagged"] == 1 and not detail["extra"]
    row, = detail["sessions"]
    assert (row["person"],row["session"],row["received"],row["reasons"]) == ("R1",1,["Different"],["Condition differs"])
    assert row["date"] == dates[0]
    saved = lab.store.get(out["digest"], "analyse_experiment")
    assert "conduct_detail" not in saved
    assert inspect_conduct(lab, saved | dict(sheet="another")) is None
    assert inspect_conduct(lab, saved | dict(tables=[])) is None
    path.write_text("\n".join(data[:-1])+"\n", encoding="utf8")
    revised = lab.call("add_sheet",dict(path=str(path), name="Revised rides", origin="SYNTHETIC", columns=fields))
    assert revised["digest"] != sheet["digest"]
    assert research.result(lab,out["digest"],"analyse_experiment")["conduct_detail"] == detail
    assert lab.call("replay",dict(digest=out["digest"]))["matches"]
