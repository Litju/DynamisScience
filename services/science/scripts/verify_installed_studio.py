"""Exercise the installed loopback Studio using synthetic inputs only."""
import base64
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib import parse, request


if not __debug__:
    raise RuntimeError("Assertions must be enabled")
folder=Path(sys.argv[1])
address=(folder/'studio-ready.txt').read_text('ascii')
assert address.endswith('/#pulse')
origin='http://'+parse.urlsplit(address).netloc
assert origin.startswith('http://127.0.0.1:')
def call(expect_refusal=False, **body):
    req=request.Request(parse.urljoin(address,'research'),json.dumps(body).encode(),{'Origin':origin,'Content-Type':'application/json'})
    with request.urlopen(req, timeout=300) as r:
        obj=json.load(r)
        assert ('refused' in obj) == expect_refusal, obj
        return obj
assets={}
for name in ['index.html','studio.js','live.js','research.js','pulse.js','world.js','kit.js','style.css','engine.js']:
    with request.urlopen(parse.urljoin(address,name)) as res:
        content=res.read()
        src=(Path(__file__).resolve().parents[1]/'dynamis_science/lab/studio'/name).read_text('utf8')
        if name=='index.html': src=src.replace('<html lang="en">','<html lang="en" data-live="1">')
        assert content==src.encode(),name
        assets[name]=hashlib.sha256(content).hexdigest()
print('Studio assets match')
call(do='start')
p=call(do='pulse',action='preview',request={})
assert not call(do='pulse',action='history')['runs']
r=call(do='pulse',action='freeze',request=p['request'],preview=p['preview'])
assert p['result']==r['result']
d=r['digest']
assert call(do='pulse',action='open',digest=d)['result']==r['result']
a=call(do='pulse',action='replay',digest=d)
assert a['matches'] and a['same_code']
path=call(do='export',digest=d,kind='.zip')['path']
with zipfile.ZipFile(path) as z:
    assert json.loads(z.read('objects/research-'+d+'.json'))['result']==r['result']
print('Study matched')
s=call(do='file',capability='add_sheet',file='grip.csv',data=base64.b64encode(b'grip\n10\n20\n30\n').decode(),request=dict(name='Grip',origin='SYNTHETIC',rights='Test',columns=dict(grip=dict(type='number',unit='N'))))
def publish(capability, inputs):
    body = dict(do="ask", capability=capability, request=inputs)
    preview = call(**body)
    saved = call(**body, keep=True, preview=preview["preview"])
    assert saved["tables"] == preview["tables"]
    assert call(do="records",action="replay",digest=saved["digest"])["matches"]
    return saved


step = dict(sheet=s["digest"],run=dict(method="describe",columns=["grip"]))
v = publish("analyse", step)
t = v["tables"][0]
assert t["rows"][0][t["head"].index("Mean")] == 20
sheet = call(do="file", capability="add_sheet", file="effects.csv",
             data=base64.b64encode(b"study,estimate,se\nA,0,1\nB,10,2\n").decode(),
             request=dict(name="Studies", origin="SYNTHETIC", rights="Synthetic fixture",
                          columns=dict(study=dict(type="category"), estimate=dict(type="number",unit="N"),
                                       se=dict(type="number",unit="N"))))
pool = dict(sheet=sheet["digest"], run=dict(method="synthesis",study="study",estimate="estimate",
            standard_error="se",independent_studies=True,heterogeneity=0))
plan = dict(question="Do the synthetic analyses reproduce?", steps=[step,pool])
flow = publish("workflow",plan)
review = call(do="review_workflow",request=plan)
assert flow == call(do="execute_workflow_review",review=review)


def cli(command, payload):
    source = folder / "cli-input.json"
    source.write_text(json.dumps(payload),encoding="utf-8")
    reply = subprocess.check_output([sys.executable, "-B", "-m", "dynamis_science.lab",
                                     str(folder), command, "@"+str(source)], timeout=90)
    return json.loads(reply)


assert cli("workflow",plan) == flow
assert cli("review_workflow",plan) == review
assert cli("execute_workflow_review",review) == flow
assert flow["tables"][-2]["rows"][0][0] == 2
with zipfile.ZipFile(call(do="export", digest=flow["digest"], kind=".zip")["path"]) as archive:
    for item in (sheet,s):
        assert "objects/sheet-" + item["digest"] + ".json" in archive.namelist()
evidence = dict(studio=assets,study=d,analysis=v["digest"],mean=20,workflow=flow["digest"],
                pooled=2,reviewed_cli_studio_parity=True,all_replayed=True,study_same_code=True)
mapping = dict(subject="id", session="visit", trial="attempt", clock="t", clock_unit="ms",
               channels=dict(force_left_n=dict(source="left", unit="kN"), force_right_n=dict(source="right", unit="N")),
               sampling_hz=1000, instrument="Test plate", protocol="Static", calibration="Synthetic scale",
               orientation="Vertical positive, zero unloaded")
samples = "id,visit,attempt,t,left,right\n" + "".join(f"007,01,003,{i},{.1+i/100},150\n" for i in range(4))
raw = dict(do="file", file="plate.csv", data=base64.b64encode(samples.encode()).decode())
seen = call(**raw, capability="read_file", request=dict(force=mapping))
admission = dict(force=mapping, force_review=seen["force"]["review"], name="Synthetic plate",
                 origin="SYNTHETIC", rights="Synthetic fixture", allow_export=False)
plate = call(**raw, capability="add_sheet", request=admission)["digest"]
wave = call(do="ask", capability="view_sheet", request=dict(sheet=plate, waveform_trial="003"))["waveform"]
assert wave["rows"][-1] == [.003, 130, 150]
trace = publish("analyse", dict(sheet=plate, run=dict(method="trace", outcome="force_left_n",
                                                     maximum_gap_seconds=.0011)))
impulse = trace["tables"][0]["rows"][0][-1]
assert abs(impulse - .345) < 1e-12
assert call(do="result", digest=trace["digest"])["tables"] == trace["tables"]
evidence.update(recording=plate, window=trace["digest"], impulse_Ns=impulse)

# Repeat the trial across people and sessions. The second page has a known 0.345 N s integral.
repeated = samples + "".join(f"008,01,003,{i},0.23,160\n" for i in range(4))
repeated += "".join(f"007,02,003,{i},{.1+max(0,i-500)/100},170\n" for i in range(504))
raw = dict(do="file", file="sessions.csv", data=base64.b64encode(repeated.encode()).decode())
seen = call(**raw, capability="read_file", request=dict(force=mapping))
repeat = call(**raw, capability="add_sheet", request=dict(
    admission, force_review=seen["force"]["review"], name="Repeated sessions"))["digest"]
refusal = call(do="ask", capability="view_sheet", request=dict(sheet=repeat, waveform_trial="003"),
               expect_refusal=True)
assert "ambiguous" in refusal["refused"]
evidence["repeated"] = repeat


def qualify_routes(call, report):
    """Cross the installed HTTP surface and source CLI entry point on the same synthetic workspace."""
    import hashlib
    import io
    from contextlib import redirect_stdout
    from dynamis_science.lab.__main__ import main

    for method, item in report.items():
        print("Reviewing", method, flush=True)
        digest = item["digest"]
        opened = call(do="result", digest=digest)
        step = opened["request"]
        invalid = dict(step, run=dict(step["run"], unsupported_option=True))
        refusal = call(do="ask", capability="analyse", request=invalid, expect_refusal=True)
        assert "unsupported_option" in refusal["refused"], refusal
        plan = dict(question="Reproduce the synthetic "+method+" result", steps=[step])
        review = call(do="review_workflow", request=plan)
        stream = io.StringIO()
        with redirect_stdout(stream):
            assert main([str(folder), "review_workflow", json.dumps(plan)]) == 0
        cli = json.loads(stream.getvalue())
        if method == "random_slopes":
            from review_parity import compare
            compare(folder, plan, review, cli, opened)
        assert cli == review, method
        flow = call(do="execute_workflow_review", review=review)
        assert [t["rows"] for t in flow["tables"]] == [t["rows"] for t in opened["tables"]]
        assert call(do="records", action="replay", digest=flow["digest"])["matches"]
        archive = Path(call(do="export", digest=digest, kind=".zip")["path"])
        with zipfile.ZipFile(archive) as z:
            assert "objects/sheet-"+item["sheet"]+".json" in z.namelist()
            payload = z.read("objects/analyse-" + digest + ".json")
            archived = json.loads(payload)
            for field in ("sheet", "method", "request", "tables", "checks", "left_out"):
                assert archived[field] == opened[field], (method, field)
            item.update(method=opened["method"], result_file_sha256=hashlib.sha256(payload).hexdigest())
            assert z.testzip() is None
        item.update(workflow=flow["digest"], cli_review_matches=True, unknown_option_refused=True,
                    export_sha256=hashlib.sha256(archive.read_bytes()).hexdigest())


def table_workflow():
    payload = b"group,force\nA,1\nA,2\nA,3\nB,4\nB,6\nB,8\nC,5\nC,8\nC,11\n"
    source = call(do="file", capability="add_sheet", file="groups.csv", data=base64.b64encode(payload).decode(),
                  request=dict(name="Canvas groups", origin="SYNTHETIC", rights="Synthetic fixture",
                               columns=dict(group=dict(type="category"), force=dict(type="number", unit="N"))))["digest"]
    first = dict(sheet=source, run=dict(method="describe", columns=["force"], by="group"))
    second = dict(sheet=source, input=dict(source=1, table=1, columns={key: dict(type="number", unit="N") for key in ("Mean", "SD")}),
                  run=dict(method="describe", columns=["Mean"]))
    plan = dict(question="Summarize three synthetic groups", steps=[first, second],
                links=[dict(role="methodologist", note="", requires=[]),
                       dict(role="computational", note="Retain the frozen units", requires=[1])])
    saved = publish("workflow", plan)
    table = saved["tables"][-1]
    assert abs(table["rows"][0][table["head"].index("Mean")]-16/3) < 1e-12
    return saved["digest"]


def qualify_variants():
    from installed_cases import source
    from scripts.qualify_gaps import COLUMNS
    from test_schedule_risk import sample as risk_sample, RUN as risk_run, FIELDS as risk_fields
    from test_positive_hierarchy import sample as ratio_sample, OPTIONS as ratio_options, FIELDS as ratio_fields
    from test_refinement import fixture as split_sample, FIELDS3 as split_fields, OPTIONS3 as split_options
    from test_adjustment_graph import sample as contrasts, FIELDS as cf, OPTIONS as co, GRAPH
    from test_mi_delta import sample, OPTIONS as delta
    from test_positive_filter import sample as sensors, OPTIONS as positive
    from scripts.qualify_multimodal import COLUMNS as sensor_fields, traces
    from test_reserved_people import sample as people_sample, FIELDS as person_fields, OPTIONS as person_options
    from test_nn_spectrum import series
    from test_partitions import observations, OPTIONS as changes
    from test_recovery_trials import trials, OPTIONS as recovery, FIELDS

    nn = series(.1, 1.27)
    fields = {key: COLUMNS[key] for key in nn.columns if key != "protocol"}
    fields["protocol"] = dict(type="category", role="protocol")
    beats = dict(interval="rr", recording="day", beat="beat", welch_spectrum=True,
                 stationary_resting_nn_reviewed=True)
    import numpy as np
    import polars as pl

    time = np.tile(np.arange(16.), 16)
    people = np.repeat(np.arange(16), 16)
    growth = pl.DataFrame(dict(person=["P"+str(i) for i in people], day=time,
        height=6+time-.04*time**2+(people-7.5)/5+np.random.default_rng(70217).normal(0,.25,len(time))))
    growth_fields = dict(person=dict(type="category", role="subject"),
                         day=dict(type="number", unit="day", role="time"),
                         height=dict(type="number", unit="cm"))
    sensor_data, _ = sensors()
    curves = traces(np.random.default_rng(378100), [("A",1.)]*12+[("B",1.5)]*12)
    variants = {}
    for method, frame, columns, options in (
            ("timetable", risk_sample(483701), risk_fields, {k:v for k,v in risk_run.items() if k!="method"}),
            ("multifidelity", split_sample(), split_fields, split_options),
            ("registered_curves", curves, {k:sensor_fields[k] for k in curves.columns},
             dict(outcome="y", landmarks=["p1","p2"], by="g", maximum_gap=.02, draws=1000, landmark_error_bound=.01, gaussian_grid=True, exchangeable_people_reviewed=True)),
            ("standardize", contrasts(), cf, dict(co, adjustment_graph=GRAPH)),
            ("bayesian_persons", ratio_sample()[0], ratio_fields, ratio_options),
            ("bayesian_persons", people_sample(), person_fields, person_options),
            ("bayesian_persons", people_sample(), person_fields, dict(person_options, shared_level_probability=.5)),
            ("growth", growth, growth_fields,
             dict(common_time_origin=True, outcome="height", conditional_posterior=True)),
            ("sensor_fusion", sensor_data, {k: sensor_fields[k] for k in sensor_data.columns}, dict(positive, fusion_cutoff=8.5)),
            ("imputed", sample(), {k: COLUMNS[k] for k in ("who", "x", "y")}, delta),
            ("heart_variability", nn, fields, beats),
            ("change_point", observations(), {k: COLUMNS[k] for k in ("t","y")}, changes),
            ("work_balance", trials(1.35), FIELDS, recovery)):
        label = "bayesian_persons_log" if "log_ratio_reference" in options else method
        if "shared_level_probability" in options:
            label = "bayesian_persons_shared"
        data = base64.b64encode(source(columns, frame.rows())).decode()
        revision = call(do="file", file=label+".csv", capability="add_sheet", data=data,
                        request=dict(name="Variant "+label, origin="SYNTHETIC",
                                     rights="Synthetic", columns=columns))["digest"]
        saved = publish("analyse", dict(sheet=revision, run=dict(method=method, **options)))
        opened = call(do="result", digest=saved["digest"])
        assert len(opened["panels"]["plots"]) >= 2
        if label == "registered_curves":
            observed, count, draws, probability, *_ = opened["tables"][-2]["rows"][0]
            assert probability == (count+1)/(draws+1)
            null = opened["panels"]["plots"][-1]
            assert len(null["points"]) == 101 and all(p["observation"] == observed for p in null["points"])
        if label == "bayesian_persons_shared":
            plots = opened["panels"]["plots"]
            assert len(plots)==6 and "Model average" in plots[4]["title"]
            for point,row in zip(plots[4]["points"],opened["tables"][-2]["rows"],strict=True):
                assert [point[k] for k in ("observation","estimate","lower","upper")] == row[2:6]
        variants[label] = dict(sheet=revision, digest=saved["digest"], tables=len(opened["tables"]))
    qualify_routes(call, variants)
    return variants


if "--registry" in sys.argv:
    from installed_cases import check_carryover, check_experiment, check_model_plans, verify_registry

    evidence["studies"] = sheet["digest"]
    evidence["experiment"] = check_experiment(call)
    evidence["carryover"] = check_carryover(call)
    evidence["registry"] = verify_registry(call, publish, evidence)
    unavailable = {name: case["refusal"] for name, case in evidence["registry"].items() if case.get("unavailable")}
    assert not unavailable, unavailable
    evidence["cycling"] = check_model_plans(call, publish)
    qualify_routes(call, evidence["registry"])
    evidence["variants"] = qualify_variants()
    evidence["table_workflow"] = table_workflow()
Path(sys.argv[2]).write_text(json.dumps(evidence,indent=2))
