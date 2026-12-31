"""Hosted Windows installed Studio browser qualification. Only synthetic rehearsal data."""
import json
import sys
from pathlib import Path



def admission_review(page, folder):
    import hashlib

    def action(name):
        return lambda r: (r.url.endswith("/research") and r.request.method == "POST"
                          and r.request.post_data_json.get("capability") == name)

    raw = b"force\r\n12\r\nbroken\r\n24\r\n"
    sha = hashlib.sha256(raw).hexdigest()
    original = folder / "blobs" / sha
    assert not original.exists()
    with page.expect_response(action("read_file")):
        page.locator("#bring input").set_input_files(
            dict(name="SyntheticCellCheck.csv", mimeType="text/csv", buffer=raw))
    page.locator("#admission button.go").wait_for()
    assert not original.exists()
    with page.expect_response(action("add_sheet")) as refusal:
        page.locator("#admission button.go").press("Enter")
    message = refusal.value.json()["refused"]
    assert "quarantined" in message and not original.exists()
    page.locator("#tip", has_text=message).wait_for()
    page.locator("#stop-review").wait_for(state="hidden")
    page.get_by_label("Type of force", exact=True).select_option("number")
    page.get_by_label("Role of force", exact=True).select_option("outcome")
    page.get_by_label("Unit of force", exact=True).fill("N")
    page.locator("#admission [name=origin]").select_option("SYNTHETIC")
    page.locator("#admission [name=rights]").fill("Synthetic browser rehearsal")
    with page.expect_response(action("add_sheet")) as admitted, page.expect_response(action("view_sheet")) as opened:
        page.locator("#admission button.go").press("Enter")
    sheet = admitted.value.json()["digest"]
    view = opened.value.json()
    assert original.read_bytes() == raw and view["made"]["sha256"] == sha
    assert view["sheet"] == sheet and view["origin"] == "SYNTHETIC"
    assert view["numbers"] == [2, 3, 4] and view["head"] == [[12], [None], [24]]
    assert view["columns"]["force"]["unit"] == "N"
    assert view["set_aside"] == [dict(row=3, column="force", value="broken", reason="not a number")]
    page.locator("summary", has_text="could not be read").press("Enter")
    page.locator("li", has_text="Row 3, force").filter(has_text="broken").wait_for()
    return dict(sheet=sheet, original_sha256=sha, refusal=message, set_aside=view["set_aside"])


def reviewed_question(page, original):
    """Clarification cannot authorize a run. Compare a valid proposal with the manual result."""
    def response(task):
        return lambda r: (r.url.endswith("/research") and r.request.method == "POST"
                          and r.request.post_data_json.get("do") == task)
    def ask(question):
        field = page.locator("#q")
        field.fill(question)
        with page.expect_response(response("ask")) as proposal:
            field.press("Enter")
        return proposal.value.json()

    unknown = ask("Describe zzzqqq")
    assert unknown["missing"] and not unknown.get("review")
    page.locator("#say .answer", has_text="Still to choose").wait_for()
    assert not page.locator("[data-execute]").count()
    question_controls = controls(page, "ask")
    plan = ask("Describe grip")
    review = plan["review"]
    assert review["tool"] == "analyse" and review["inputs"] == original["request"]
    page.locator("#say .answer details summary", has_text="Review analyse").press("Enter")
    assert json.loads(page.locator("#say .answer details[open] pre").inner_text()) == original["request"]
    with page.expect_response(response("execute_review")) as approved:
        page.locator("[data-execute]").press("Enter")
    result = approved.value.json()
    for field in ("sheet", "method", "request", "tables", "checks", "cautions", "left_out"):
        assert original[field] == result[field], field
    page.locator("#method").wait_for()
    page.locator("#panel", has_text="Saved as " + result["digest"][:12]).wait_for()
    return dict(controls=question_controls, missing=unknown["missing"], approved=result["digest"], manual=original["digest"],
                mean=result["tables"][0]["rows"][0][result["tables"][0]["head"].index("Mean")])


def verify_numbers(page, result):
    """Check the first visible page against the frozen analysis before recalculating."""
    import math

    tables = page.locator("#sheet [data-result-table]").evaluate_all("""
        tables => tables.map(t => ({
            title: t.querySelector('h2').textContent,
            head: Array.from(t.querySelectorAll('thead th'), cell => cell.textContent),
            rows: Array.from(t.querySelectorAll('tbody tr'), row =>
                Array.from(row.cells, cell => cell.textContent))
        }))""")
    cells = 0
    for actual, expected in zip(tables, result["tables"], strict=True):
        assert actual["title"] == expected["title"] and actual["head"] == expected["head"]
        for shown, row in zip(actual["rows"], expected["rows"][:500], strict=True):
            for value, source in zip(shown, row, strict=True):
                if type(source) in (float, int):
                    assert value.strip(), (expected["title"], source)
                    number = float(value.replace("−", "-").replace(",", ""))
                    # Studio prints whole units above 1000, two significant digits
                    # below .001 and four significant digits elsewhere.
                    magnitude = abs(source)
                    if float(source).is_integer():
                        assert number == source, (value, source)
                    else:
                        digits = 2 if magnitude < .001 else 4
                        step = 1 if magnitude >= 1000 else 10 ** (math.floor(math.log10(magnitude)) + 1 - digits)
                        assert abs(number - source) <= step * .50000001, (value, source)
                    cells += 1
                else:
                    text = "" if source is None else ("yes" if source else "no") if isinstance(source, bool) else str(source)
                    assert value == text, (value, text)
    checks = page.locator("#sheet > p").all_text_contents()
    for shown, check in zip(checks, result["checks"], strict=True):
        assert shown.startswith(check["name"] + ": ")
    return dict(numeric_cells=cells, checks=len(checks), page_limit=500)


def verify_plots(page, result):
    """Check the user-facing labels, sampled marks and interval count on fallback graphics."""
    import math

    assert page.locator("#numbers").get_attribute("aria-pressed") == "false"
    assert page.locator("#numbers").evaluate("node => node === document.activeElement")
    cautions = page.locator("#say li").all_text_contents()
    for warning in result["cautions"]:
        assert warning in cautions, warning
    plots = (result.get("panels") or {}).get("plots", [])
    description = result.get("description") or {}
    # Grouped descriptions draw one additional forest per nonempty column.
    # These are row means. Person-level intervals belong to Numbers only.
    if result["method"] == "describe" and description.get("by") and not plots:
        assert description["schema"] == "description/1"
        plots = []
        for item in description["items"]:
            points = [dict(estimate=g["row_mean"]) for g in item["groups"] if g["row_mean"] is not None]
            if points:
                plots.append(dict(title="Row means by " + description["by"], unit=item.get("unit"),
                                  kind="forest", points=points))
    drawings = page.locator('#board .card svg[role="img"]').evaluate_all("""
        svgs => svgs.filter(s => s.getAttribute('aria-label')?.includes('. Dots show estimates'))
                    .map(s => ({label: s.getAttribute('aria-label'), visible: !!s.getClientRects().length,
                                marks: Array.from(s.querySelectorAll('g > title'), t => t.textContent),
                                intervals: s.querySelectorAll('g > line').length}))""")
    assert len(drawings) == len(plots), (result["method"], [d["label"] for d in drawings], len(plots))
    for actual, plot in zip(drawings, plots, strict=True):
        title = plot["title"] + (" (" + plot["unit"] + ")" if plot.get("unit") else "")
        assert actual["visible"] and actual["label"].startswith(title + ". "), title
        points = plot["points"]
        if plot["kind"] == "forest":
            shown = points[:40]
        else:
            stride = math.ceil(len(points) / 800)
            shown = [p for i, p in enumerate(points) if i % stride == 0 or i == len(points) - 1]
        assert len(actual["marks"]) == len(shown) > 0, title
        for mark, point in zip(actual["marks"], shown, strict=True):
            parts = mark.split(" · ")
            for field, label in (("estimate", "Estimate "), ("observation", "Observed ")):
                values = [v[len(label):] for v in parts if v.startswith(label) and v != label + "unavailable"]
                assert [float(v) for v in values] == ([] if point.get(field) is None else [point[field]]), (title, field, mark)
        intervals = 0
        if plot.get("interval") and 0 < (plot.get("level") or 0) < 1:
            for p, mark in zip(shown, actual["marks"], strict=True):
                if all(p.get(k) is not None for k in ("estimate", "lower", "upper")):
                    assert p["lower"] <= p["upper"]
                    interval = mark.split(" · Estimate ")[-1].split(" · ")[1]
                    assert list(map(float, interval.split(" to "))) == [p["lower"], p["upper"]], (title, mark)
                    intervals += 1
        assert actual["intervals"] == intervals, title
        if intervals:
            assert "Lines show " + plot["interval"] + " " in actual["label"]
    return dict(cautions=len(result["cautions"]), plots=len(plots),
                intervals=sum(d["intervals"] for d in drawings), keyboard_return=True)


def journey_receipts(evidence):
    """Partial observations only. Synthetic fixture setup and installed interaction are distinct."""
    registry, variants = evidence["registry"], evidence["variants"]
    assert len(registry) == 57 and len(variants) == 13
    for case in [*registry.values(), *variants.values()]:
        assert case["form_recalculation_matches"] and case["cli_review_matches"]
        assert case["unknown_option_refused"] and len(case["export_sha256"]) == 64
        assert case["display"]["keyboard_return"] and case["sheet"] and case["workflow"]
    assert evidence["experiment"]["observed_session"] == 1 and evidence["carryover"]["displayed"] == 4
    assert evidence["individual"]["results"] and evidence["scenario_controls"]["exact_payload"]
    assert evidence["canvas_review"]["replayed"] and evidence["table_edit"]["replayed"]
    assert evidence["aligned_mean"]["replayed"] and registry["describe"]["agent_question"]["mean"] == 20
    assert variants["bayesian_persons_shared"]["display"]["intervals"] > 0

    def partial(issue, methods, options, observations, remaining):
        return dict(status="partial", issue=issue, remaining=remaining,
                    results={m: registry[m]["digest"] for m in methods},
                    variants={m: variants[m]["digest"] for m in options},
                    observations=observations)

    return {
        "measurement_change": partial("RES-983", ["reliability", "paired_agreement"], [],
                                      ["admission_review"], "Protocol-specific meaningful change decision"),
        "longitudinal_intervention": partial("RES-1077", ["interrupted", "trend", "mixed"],
                                             ["growth", "bayesian_persons_shared"], [],
                                             "End-to-end intervention chronology and identification review"),
        "registered_crossover": partial("RES-994", [], [], ["experiment", "carryover"],
                                        "Interactive registration through complete N-of-1 analysis"),
        "multimodal_functional": partial("RES-1078", ["trace", "functional", "sensor_fusion"],
                                         ["registered_curves", "sensor_fusion"], ["grid", "aligned_mean"],
                                         "Cross-device provenance and distribution stress review"),
        "individual_twin": partial("RES-1079", ["learned_twin", "exposure_twin"], [],
                                   ["individual"], "Interactive recalibration across revisions"),
        "endurance_recovery": partial("RES-1003", ["capacity", "work_balance"],
                                      ["work_balance", "heart_variability"], ["cycling"],
                                      "Changing recovery dynamics and spectral boundary interpretation"),
        "robust_scenarios": partial("RES-1080", ["timetable", "multifidelity"],
                                    ["timetable", "multifidelity"], ["scenario_controls"],
                                    "Adverse-shift decision and uncertainty review"),
        "canvas_agent": partial("RES-1081", ["describe"], [],
                                ["canvas_review", "table_edit", "historical_versions"],
                                "Independent walkthrough and complete workflow parity"),
    }


def reopen_registry(page, registry):
    """Use visible Studio controls and the immutable identities returned by this same install."""
    reopened = []
    for method, receipt in registry.items():
        if receipt.get("unavailable"):
            continue
        digest = receipt["digest"]
        print("Reopening", method, digest[:12], flush=True)
        page.locator('#rail [data-go="records"]').click()
        field = page.locator("[data-evidence-search]")
        field.fill(digest)
        page.locator(f'#evidence-index [data-record="{digest}"]').click()
        def action(name):
            return lambda response: (response.url.endswith("/research") and response.request.method == "POST"
                                     and response.request.post_data_json.get("do") == name)
        with page.expect_response(action("result")) as stored:
            page.locator(f'[data-open-record="{digest}"]').click()
        original = stored.value.json()
        assert original["digest"] == digest and original["sheet"] == receipt["sheet"]
        assert original["method"] == receipt["method"]
        assert original["request"]["run"]["method"] == original["method"]
        page.locator("#method").wait_for()
        page.locator("#panel").get_by_text("Saved as " + digest[:12] + ".", exact=True).wait_for()
        numbers = page.locator("#numbers")
        if numbers.get_attribute("aria-pressed") != "true":
            numbers.click()
        page.locator("#sheet [data-result-table]").first.wait_for()
        count = page.locator("#sheet [data-result-table]").count()
        assert count >= 1 and count == receipt.get("tables", count), (method, count)
        receipt["display"] = verify_numbers(page, original)
        page.keyboard.press("Escape")
        receipt["display"].update(verify_plots(page, original))
        with page.expect_response(action("ask"), timeout=240000) as computed:
            page.locator("#method button.go").click()
        fresh = computed.value.json()
        assert "refused" not in fresh, (method, fresh.get("refused"))
        for key in ("sheet", "method", "request", "tables", "checks", "cautions", "left_out",
                    "estimates", "levels", "panels", "description", "diagnostics"):
            assert original.get(key) == fresh.get(key), (method, key)
        page.locator("[data-keep]").wait_for()
        receipt["form_recalculation_matches"] = True
        if method == "describe":
            receipt["agent_question"] = reviewed_question(page, original)
            assert receipt["agent_question"]["mean"] == 20
        reopened.append(method)
    return reopened


def reopen_studies(page, evidence):
    experiment, cycling = evidence["experiment"], evidence["cycling"]
    studies = {**{key: experiment[key] for key in ("registration", "result")},
               **{key: cycling[key] for key in ("model", "search", "comparison")}}
    for name, digest in studies.items():
        print("Opening installed study", name, flush=True)
        page.locator('#rail [data-go="records"]').click()
        page.locator("[data-evidence-search]").fill(digest)
        page.locator(f'#evidence-index [data-record="{digest}"]').click()
        page.locator(f'[data-open-record="{digest}"]').click()
        page.locator(f'#panel [data-export][data-digest="{digest}"]').first.wait_for(state="attached")
        if name in {"registration", "result"}:
            page.locator("[data-fork-design]").wait_for()
            if name == "result":
                assert page.locator("#judge [data-open]").input_value() == experiment["sheet"]
                detail = page.locator("[data-conduct-detail]")
                detail.locator("summary").press("Enter")
                detail.get_by_text("R1 · session 1", exact=True).wait_for()
                detail.get_by_text("Condition differs", exact=False).wait_for()
                assert detail.locator("div.rule").count() == experiment["deviations"]
                experiment["observed_session"] = 1
                detail.locator("summary").press("Enter")
                for key, value in {"session": "session", "outcome": "power", "received": "given"}.items():
                    assert page.locator(f'#judge [data-f="{key}"] select').input_value() == value
                assert not page.locator('#judge [data-f="masking_confirmed"] input').is_checked()
                page.locator('[data-trial="'+experiment["registration"]+'"]').first.wait_for(state="attached")
        else:
            page.get_by_text("Validation · "+cycling["model"][:12], exact=True).wait_for(state="attached")
            if name != "model":
                page.get_by_text("Scenario assumptions · "+cycling["model"][:12], exact=True).wait_for(state="attached")
        if page.locator("#numbers").get_attribute("aria-pressed") != "true":
            page.locator("#numbers").click()
        page.locator("#sheet [data-result-table]").first.wait_for()
        page.keyboard.press("Escape")
    digest = evidence["carryover"]["result"]
    page.locator('#rail [data-go="records"]').click()
    page.locator("[data-evidence-search]").fill(digest)
    page.locator(f'#evidence-index [data-record="{digest}"]').click()
    page.locator(f'[data-open-record="{digest}"]').click()
    panel = page.locator("[data-carryover]")
    panel.wait_for()
    assert panel.get_by_text("Conditional 95% interval", exact=False).count() == 4
    evidence["carryover"]["displayed"] = 4
    return list(studies)


def canvas_review(page, digest):
    page.locator('#rail [data-go="records"]').click()
    page.locator("[data-evidence-search]").fill(digest)
    page.locator(f'#evidence-index [data-record="{digest}"]').click()
    page.locator('[data-wf="fork"]').click()
    page.locator('[data-wf="choose"][data-index="1"]').click()
    page.locator('[data-wf-link="1"]').check()
    page.locator('[data-wf="preview"]').click()
    freeze = page.locator('[data-wf="freeze"]')
    freeze.wait_for()
    page.locator('[data-wf-text="question"]').fill("Does the revised synthetic workflow still agree?")
    assert not freeze.count()
    page.locator('[data-wf="review"]').click()
    page.get_by_role("button", name="Approve reviewed workflow").wait_for()
    with page.expect_response(lambda response: response.url.endswith("/research") and
                              response.request.method == "POST" and
                              response.request.post_data_json.get("do") == "execute_workflow_review") as frozen:
        freeze.click()
    body = frozen.value.json()
    assert body["digest"] != digest
    assert body["tables"][-2]["rows"][0][0] == 2
    replay = page.locator(f'[data-recompute="{body["digest"]}"]')
    replay.click()
    page.get_by_text("Scientific payload matches exactly", exact=True).wait_for()
    return dict(parent=digest, fork=body["digest"], invalidated=True, reviewed=True, replayed=True)


def aligned_mean(page, digest):
    """Consume a frozen registered curve through the same control a researcher uses."""
    from math import fsum, isclose

    page.locator('#rail [data-go="records"]').click()
    page.locator("[data-evidence-search]").fill(digest)
    page.locator(f'#evidence-index [data-record="{digest}"]').click()
    page.locator('[data-wf="fork"]').click()
    page.locator('[data-wf="summary"][data-index="0"]').click()
    dependency = page.locator('[data-wf-link="1"][value="1"]')
    dependency.wait_for()
    assert dependency.is_checked() and dependency.is_disabled()
    page.locator('[data-wf="review"]').click()
    review = page.locator('[data-reviewed-step="2"]')
    review.locator("summary").click()
    assert "Numbers from step 1 via aligned_time_mean" in review.inner_text()
    reviewed = list(map(float, review.locator("tbody td").all_text_contents()))
    with page.expect_response(lambda r: r.url.endswith("/research") and r.request.method == "POST"
                              and r.request.post_data_json.get("do") == "execute_workflow_review") as result:
        page.get_by_role("button", name="Approve reviewed workflow").click()
    saved = result.value.json()
    first, child = saved["evidence_graph"]["analyses"]
    assert child["input"] == dict(port="aligned_time_mean", source=1, receipt=first["receipt"])
    rows = saved["tables"][0]["rows"]
    start, end, *values = saved["tables"][-1]["rows"][0]
    assert reviewed == [start, end, *values]
    times = [start, *(r[0] for r in rows), end]
    assert start == rows[0][0] and end == rows[-1][0] and len(values) == 3
    for col, got in enumerate(values, 1):
        check = fsum(row[col]*(times[j+2]-times[j])/2 for j, row in enumerate(rows))/(end-start)
        assert isclose(got, check, abs_tol=1e-12, rel_tol=1e-12)
    page.locator(f'[data-recompute="{saved["digest"]}"]').click()
    page.get_by_text("Scientific payload matches exactly", exact=True).wait_for()
    return dict(parent=digest, fork=saved["digest"], points=len(rows), values=values, replayed=True)


def edit_table_step(page, digest):
    page.locator('#rail [data-go="records"]').click()
    page.locator("[data-evidence-search]").fill(digest)
    page.locator(f'#evidence-index [data-record="{digest}"]').click()
    page.locator('[data-wf="fork"]').click()
    page.locator('[data-wf="choose"][data-index="1"]').click()
    page.locator('[data-wf="editTable"]').click()
    method = page.locator("[data-port-method]")
    assert method.input_value() == "describe"
    assert page.locator('#method [data-f="columns"] input[value="Mean"]').is_checked()
    method.select_option(value="count")
    page.locator('#method [data-f="columns"] input[value="Mean"]').wait_for(state="detached")
    method.select_option(value="describe")
    page.locator("[data-port-fields] summary").click()
    page.locator('[data-port-use="Mean"]').uncheck()
    page.locator('#method [data-f="columns"] input[value="Mean"]').wait_for(state="detached")
    assert page.locator('[data-port-use="SD"]').is_checked()
    page.locator('#method [data-f="columns"] input[value="SD"]').check()
    page.get_by_role("button", name="Apply table edit").click()
    page.locator('[data-wf="review"]').click()
    with page.expect_response(lambda response: response.url.endswith("/research") and
                              response.request.method == "POST" and
                              response.request.post_data_json.get("do") == "execute_workflow_review") as frozen:
        page.get_by_role("button", name="Approve reviewed workflow").click()
    saved = frozen.value.json()
    assert saved["digest"] != digest and len(saved["request"]["steps"]) == 2
    assert saved["request"]["steps"][1]["run"]["columns"] == ["SD"]
    assert set(saved["request"]["steps"][1]["input"]["columns"]) == {"SD"}
    assert saved["request"]["links"][1]["note"] == "Retain the frozen units"
    table = saved["tables"][-1]
    assert table["rows"][0][table["head"].index("Mean")] == 2
    nodes = saved["evidence_graph"]["analyses"]
    assert nodes[1]["input"]["receipt"] == nodes[0]["receipt"]
    page.locator(f'[data-recompute="{saved["digest"]}"]').click()
    page.get_by_text("Scientific payload matches exactly", exact=True).wait_for()
    return dict(parent=digest, fork=saved["digest"], source_receipt=nodes[0]["receipt"], mean_sd=2, replayed=True)


def controls(page, route):
    """Count names from the browser accessibility tree, including keyboard-only actions."""
    counts, missing = {}, []
    for role in ("button", "combobox", "textbox", "searchbox", "checkbox", "radio", "slider", "spinbutton"):
        counts[role] = page.get_by_role(role).count()
        empty = page.get_by_role(role, name="", exact=True)
        for index in range(empty.count()):
            missing.append([role, empty.nth(index).evaluate(
                "(el) => [el.tagName, el.id, el.name, el.closest('[data-f]')?.dataset.f]")])
    print("Installed control names", route, counts, ascii(missing), flush=True)
    assert counts["button"] >= 9 and not missing, (route, missing)
    return counts


def palette_contrast(tokens):
    """WCAG relative luminance on Studio's opaque canvas and base panel composite."""
    def rgba(value):
        raw = bytes.fromhex(value.strip().removeprefix("#"))
        return tuple(c/255 for c in raw)

    def brightness(rgb):
        return sum(w*(x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4)
                   for w, x in zip((.2126,.7152,.0722), rgb, strict=True))

    def ratio(a, b):
        lo, hi = sorted([brightness(a), brightness(b)])
        return (hi+.05)/(lo+.05)

    background = rgba(tokens["bg"])
    *glass, opacity = rgba(tokens["glass"])
    panel = [opacity*a+(1-opacity)*b for a,b in zip(glass, background, strict=True)]
    evidence = {}
    for key, limit in (("ink",7), ("soft",4.5)):
        evidence[key] = min(ratio(rgba(tokens[key]), base) for base in (background,panel))
        assert evidence[key] >= limit, (key, evidence)
    for key in ("c1","c2","c3","c4"):
        evidence[key] = ratio(rgba(tokens[key]), background)
        assert evidence[key] >= 2.4, (key, evidence)
    return evidence


def workspace_controls(page, output):
    """Check the installed shell from Data Studio, without relying on service responses."""
    import hashlib
    expected = ["Questions", "Data Studio", "Statistics", "Models & Digital Twins", "Experiments",
                "Scenario Lab", "Simulation Lab", "Research Canvas", "Evidence"]
    buttons = page.locator("#rail button")
    assert buttons.all_text_contents()[:9] == expected
    buttons.nth(1).focus()
    for key, label in (("Home", expected[0]), ("ArrowRight", expected[1]), ("End", buttons.last.inner_text()),
                       ("ArrowLeft", buttons.nth(buttons.count()-2).inner_text())):
        page.keyboard.press(key)
        assert page.locator("#rail button:focus").inner_text() == label
    lamp = page.locator("#lamp")
    initial = lamp.get_attribute("aria-pressed")
    images, contrast = {}, {}
    for _ in range(2):
        lamp.press("Enter")
        page.locator("#grid").wait_for()
        dark = lamp.get_attribute("aria-pressed") == "true"
        assert dark == ("dark" in (page.locator("html").get_attribute("class") or "").split())
        mode = "dark" if dark else "light"
        colors = page.locator("html").evaluate("""el => Object.fromEntries(
            ['bg','glass','soft','ink','c1','c2','c3','c4'].map(key =>
                [key, getComputedStyle(el).getPropertyValue('--'+key)]))""")
        contrast[mode] = palette_contrast(colors)
        image = page.screenshot(path=output / f"studio-{mode}.png", animations="disabled")
        assert image.startswith(b"\x89PNG") and len(image) > 1024
        images[mode] = hashlib.sha256(image).hexdigest()
    assert len(set(images.values())) == 2 and lamp.get_attribute("aria-pressed") == initial
    return dict(workspaces=expected, key_navigation=True, screenshots=images, contrast=contrast)


def scenario_controls(page, address, individual):
    """Reopen the persisted model, edit the reference and inspect actual engine requests."""
    twin = individual["twin"]
    twins = {twin, individual["comparison_twin"]}
    page.goto(address)
    page.reload()
    page.locator('[data-pulse-view="forecast"][aria-pressed=true]').wait_for(state="attached")
    page.locator("#rail[aria-disabled=true]").wait_for(state="detached")
    plan = page.locator('#rail [data-go="plan"]')
    plan.wait_for()
    def comparison(action):
        with page.expect_response(lambda r: r.url.endswith("/look") and
                                  r.request.post_data_json["kind"] == "squad") as reply:
            action()
        result = reply.value.json()
        request = reply.value.request.post_data_json["request"]
        assert set(request["twins"]) == twins and "refused" not in result, result.get("refused")
        page.locator("#say[aria-busy=true]").wait_for(state="detached")
        return request["scenarios"], result["result"]["timeline"]

    original, initial = comparison(plan.click)
    assert len(original) == 2
    reference = page.locator('[data-plan="0"]')
    reference.press("Enter")
    page.locator('[data-plan="0"][aria-pressed=true]:focus').wait_for()
    headline = page.locator("#say").inner_text()
    volume = page.locator('[data-dial="share"]')
    width = volume.bounding_box()["width"]
    # The track runs between the centres of the 20px thumbs at 40 and 160 percent.
    changed, fitted = comparison(lambda: volume.click(position={"x":10+(width-20)/4, "y":11}))
    assert changed[0]["plan"]["volume"] == .7 and changed[1] == original[1]
    assert fitted[0]["load"] != initial[0]["load"] and fitted[1]["load"] == initial[1]["load"]
    assert page.locator("#say").inner_text() != headline
    page.locator("#back").click()
    assert volume.input_value() == "100" and page.locator("#say").inner_text() == headline

    day = next(i for i, v in enumerate(initial[0]["load"]) if i and v > 0)
    page.locator("[data-day-picker]").select_option(str(day))
    dial = page.locator('[data-dial="daily"]')
    for percent in (95, 90):
        edited, timeline = comparison(lambda: dial.press("ArrowDown"))
        assert edited[1] == original[1] and list(edited[0]["plan"]["days"].values()) == [percent/100]
        for i, (a,b) in enumerate(zip(initial[0]["load"], timeline[0]["load"], strict=True)):
            expected = a*percent/100 if i == day else a
            assert abs(b-expected) < 1e-6, (i,a,b,expected)
    page.locator("[data-day-reset]").click()
    assert dial.input_value() == "100"
    for _ in range(5):
        page.locator("[data-day-reset]").press("Enter")
    page.locator("#back").click()
    assert dial.input_value() == "90"
    page.locator("[data-day-reset]").click()
    page.locator('[data-plan="1"]').press("Enter")
    equal, paired = comparison(lambda: page.locator('[data-dial="td"]').press("Home"))
    assert equal[0]["plan"] == equal[1]["plan"] and paired[0]["load"] == paired[1]["load"]
    summary = page.locator("#say").inner_text()
    assert "same result" in summary and "below zero" not in summary
    page.locator("#back").click()
    assert page.locator('[data-dial="td"]').input_value() == "7"
    reference.press("Enter")
    with page.expect_response(lambda r:r.url.endswith("/save")) as published:
        page.locator("[data-save]").click()
    saved = published.value.json()
    assert "refused" not in saved and saved["result"]["timeline"]==initial
    digest = saved["digest"]
    page.locator("#tip",has_text="Saved as "+digest[:12]).wait_for()
    match = page.locator('#say [data-go="match"]')
    with page.expect_response(lambda r: r.url.endswith("/look") and
                              r.request.post_data_json["kind"] == "rank") as reply:
        match.press("Enter")
    def verify_rank(response):
        outcome = response.json()["outcomes"][0]
        ranked = sorted(outcome["athletes"], key=lambda r: (-r["chance_top"], r["expected_rank"]))
        assert len(ranked) == 2
        page.locator('#sheet h2', has_text="Chance of the top").wait_for()
        page.locator("#say[aria-busy=true]").wait_for(state="detached")
        header = page.locator('#sheet thead th').nth(3)
        assert header.is_visible() and header.text_content() == "Expected (" + outcome["unit"] + ")"
        for i, row in enumerate(ranked):
            cells = page.locator("#sheet tbody tr").nth(i).locator("td").all_text_contents()
            assert cells[0] == row["athlete"]
            chance = row["chance_top"]
            expected = ("under 1%" if chance < .01 else "over 99%" if chance > .99
                        else f"{int(100*chance+.5)}%")
            assert cells[2] == expected
            assert abs(float(cells[3].replace("\u2212","-").rstrip("%")) - row["mean"]) <= .050001
            assert list(map(int, cells[4:])) == [row["rank_low95"], row["rank_high95"]]
        return [r["athlete"] for r in ranked]

    own_order = verify_rank(reply.value)
    with page.expect_response(lambda r: r.url.endswith("/look") and
                              r.request.post_data_json["kind"] == "rank" and
                              r.request.post_data_json["request"]["scale"] == "units") as raw:
        page.locator('[data-scale="units"]').press("Enter")
    order = verify_rank(raw.value)
    buttons = page.locator('#sheet [data-scenario]')
    assert buttons.all_text_contents() == order
    buttons.nth(1).press("Enter")
    page.locator('#rail [data-go="plan"][aria-current=true]').wait_for()
    page.locator("#say[aria-busy=true]").wait_for(state="detached")
    assert page.locator('[data-scope="who"]').input_value() == "one:"+order[1]
    page.locator('#rail [data-go="records"]').click()
    page.locator("[data-evidence-search]").fill(digest)
    page.locator(f'#evidence-index [data-record="{digest}"]').click()
    page.locator("#say .scope",has_text="Plan comparison").wait_for()
    numbers = page.locator("#numbers")
    if numbers.get_attribute("aria-pressed") != "true":
        numbers.click()
    page.locator("#sheet [data-result-table]").first.wait_for()
    assert page.locator("#sheet [data-result-table]").count() == 2
    assert all(who["athlete"] in page.locator("#sheet").inner_text() for who in saved["result"]["athletes"])
    page.keyboard.press("Escape")
    def ledger_action(action):
        return lambda r:(r.url.endswith("/research") and r.request.method=="POST"
                         and r.request.post_data_json.get("action")==action)
    with page.expect_response(ledger_action("replay")) as replay:
        page.locator(f'[data-recompute="{digest}"]').press("Enter")
    receipt = replay.value.json()
    assert receipt["replayed"]==digest and receipt["matches"] and receipt["exact_payload"]
    page.locator("#say",has_text="payload matches exactly").wait_for()
    with page.expect_response(ledger_action("integrity"),timeout=120000) as check:
        page.locator("[data-integrity]").press("Enter")
    verified = check.value.json()
    assert verified["sqlite"]=="ok" and not verified["missing"] and not verified["damaged"]
    page.locator("[data-check-result]",has_text="Workspace intact").wait_for()
    return dict(saved=digest, exact_payload=True, integrity=verified, twin=twin, own_order=own_order, ranked=order, opened=order[1], selected=0, reference_volume=.7, comparison_unchanged=True,
                undo=True, repeat_reset=True, equal_plans=True, keyboard_day=day, day_percent=90, restored=True)


def historical_versions(page, output):
    """Only create a new synthetic report archive within this disposable rehearsal."""
    from contextlib import closing
    from hashlib import sha256
    import os
    import sqlite3

    assert output.resolve() == Path(os.environ["DYNAMISSCIENCE_QA_RUN_ROOT"]).resolve()
    root = output/"synthetic-archive"
    root.mkdir(exist_ok=False)
    folder = root/"research"
    folder.mkdir()
    archive = folder/"research.db"
    with closing(sqlite3.connect(archive)) as db:
        db.execute("CREATE TABLE report_versions(entity_id TEXT, version INTEGER, status TEXT, "
                   "content_hash TEXT, document TEXT, created_at TEXT)")
        for version, title in enumerate(("Initial draft", "Revised draft"),1):
            frozen = dict(study_id="synthetic", title=title, data_revision=2**58+version)
            canonical = json.dumps(frozen,sort_keys=True,separators=(",",":"))
            checksum = sha256(canonical.encode()).hexdigest()
            document = json.dumps(dict(version=version,entity_id="synthetic",status="FROZEN",
                                       content_hash=checksum,frozen_content=frozen))
            db.execute("INSERT INTO report_versions VALUES ('synthetic',?,'FROZEN',?,?,'2026-01-01')",
                       (version,checksum,document))
        db.commit()
    before = sha256(archive.read_bytes()).hexdigest()
    page.locator('#rail [data-go="records"]').click()
    page.locator("[data-science-library]").press("Enter")
    library = page.locator("#say")
    library.get_by_role("heading",name="Historical scientific library").wait_for()
    for key in ("MET-CMJ-IMPULSE", "METH-LONG", "MODEL-FITNESS-FATIGUE", "MODEL-BAYES"):
        item = library.locator("details").filter(has=page.locator("summary",has_text=key))
        item.locator("summary").press("Enter")
        detail = item.locator("pre").inner_text()
        assert key in detail
        if key=="MODEL-BAYES":
            assert "UNAVAILABLE" in detail
        elif key=="MODEL-FITNESS-FATIGUE":
            assert "PROTOTYPE" in detail and "known_limitations" in detail
    page.locator("[data-close-archive]").press("Enter")
    page.locator('[data-archive-page="0"]').press("Enter")
    page.locator('[data-archive-index="0"]').press("Enter")
    page.locator("#say h1",has_text="Revised draft").wait_for()
    page.locator("[data-compare-archive]").press("Enter")
    comparison = page.get_by_role("region",name="Frozen version comparison")
    comparison.wait_for()
    shown = comparison.inner_text()
    assert all(x in shown for x in ("Initial draft","Revised draft",str(2**58+1),str(2**58+2)))
    with page.expect_download() as exported:
        page.locator('[data-report-download="document"]').press("Enter")
    data = exported.value.path().read_bytes()
    assert data == document.encode()
    page.locator("[data-close-archive]").press("Enter")
    assert sha256(archive.read_bytes()).hexdigest()==before
    return dict(archive=before,library_checked=4,selected=2,compared=1,document_sha256=sha256(data).hexdigest())


def walk(folder, evidence, output):
    from playwright.sync_api import sync_playwright
    address = (folder / "studio-ready.txt").read_text("ascii")
    assert address.startswith("http://127.0.0.1:") and address.endswith("#pulse")
    errors = []
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", args=["--disable-webgl"])
        try:
            page = browser.new_page(viewport={"width": 911, "height": 480}, reduced_motion="reduce")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.set_default_timeout(20000)
            page.goto(address.removesuffix("#pulse") + "#sheet")
            page.locator("#grid").wait_for()
            evidence["shell"] = workspace_controls(page, output)
            evidence["admission_review"] = admission_review(page, folder)
            picker = page.locator("#say select[data-open]").first
            if picker.input_value() != evidence["repeated"]:
                picker.select_option(value=evidence["repeated"])
            grid = page.locator('#grid[aria-rowcount="513"]')
            grid.wait_for()
            page.locator("#stop-review").wait_for(state="hidden")
            evidence["controls"] = {"sheet": controls(page, "sheet")}
            header = grid.locator('[data-col="force_right_n"]')
            header.click()
            grid.locator('[data-col="force_right_n"].col').wait_for()
            page.locator("[data-distribution]").press("Enter")
            frequencies = page.locator("[data-distribution-summary] tbody td:last-child")
            frequencies.last.wait_for(state="attached")
            counts = [int(n) for n in frequencies.all_text_contents()]
            assert len(counts)==12 and counts[0]==4 and counts[6]==4 and counts[-1]==504 and sum(counts)==512
            assert "missing 0 (0.0%)" in page.locator("[data-variable-summary]").inner_text()
            evidence["distribution"] = dict(sheet=evidence["repeated"], column="force_right_n", counts=counts)
            def final_page(response):
                if not response.url.endswith("/research") or response.request.method != "POST":
                    return False
                query = response.request.post_data_json
                return query.get("capability") == "view_sheet" and query["request"].get("offset") == 400

            with page.expect_response(final_page) as response:
                grid.evaluate("(element) => { element.scrollTop = element.scrollHeight; }")
            query = response.value.request.post_data_json["request"]
            assert query["sheet"] == evidence["repeated"] and query["limit"] == 200
            part = response.value.json()
            assert part["sheet"] == query["sheet"] and len(part["head"]) == 112
            right = list(part["columns"]).index("force_right_n")
            assert part["head"][0][right] == 170
            last = part["head"][-1][right]
            grid.locator('[aria-rowindex="513"] .col', has_text=str(int(last))).wait_for()
            assert grid.locator("#body [role=row]").count() < 200
            evidence["grid"] = dict(column="force_right_n", offset=400, page_rows=112, last=last,
                                    sheet=query["sheet"], total=512)
            selector = page.locator("#waveform select")
            selector.select_option(label="007 · 02 · 003")
            page.locator("#waveform button").click()
            page.locator("#wave-range").wait_for()
            page.locator('[data-window-start="500"]').click()
            page.locator("#wave-range", has_text="501–504 of 504").wait_for()
            assert selector.locator("option:checked").inner_text() == "007 · 02 · 003"
            assert page.locator("#wave-scope").input_value() == "page"
            page.locator("#sheet summary", has_text="Sample values").click()
            assert page.locator("#sheet tbody tr").count() == 4
            page.locator('[data-wave-analysis="force_left_n"]').click()
            assert page.locator('#method [data-f="outcome"] select').input_value() == "force_left_n"
            gap = page.locator('#method [data-f="maximum_gap_seconds"] input')
            gap.fill("0.0011")
            gap.press("Enter")
            page.locator("[data-keep]").wait_for()
            page.locator("[data-keep]").click()
            page.get_by_text("Saved as ", exact=False).first.wait_for()
            if page.locator("#numbers").get_attribute("aria-pressed") != "true":
                page.locator("#numbers").click()
            page.locator("#sheet tbody").first.wait_for()
            assert "0.345" in page.locator("#sheet").inner_text()
            page.keyboard.press("Escape")
            page.locator('button[data-way=""]').click()
            page.get_by_text("Search all methods", exact=True).click()
            search = page.locator("[data-method-search]")
            search.fill("sensor_fusion")
            hits = page.locator('details [data-way]:not([hidden])')
            assert hits.count() == 1 and hits.first.get_attribute("data-way") == "sensor_fusion"
            hits.first.click()
            page.locator('#method [data-f="channel"]').wait_for(state="attached")
            evidence["controls"]["stats"] = controls(page, "stats")
            for key in ["localPlan", "localSim", "models", "trials", "canvas", "records"]:
                button = page.locator(f'#rail [data-go="{key}"]')
                button.focus()
                page.keyboard.press("Enter")
                page.locator(f'#rail [data-go="{key}"][aria-current="true"]').wait_for(state="attached")
                page.locator("#stop-review").wait_for(state="hidden")
                assert button.evaluate("(element) => element === document.activeElement"), key
                evidence["controls"][key] = controls(page, key)
                assert "Statistics could not start" not in page.locator("#say").inner_text()
            page.locator('[data-evidence-search]').wait_for()
            reopened = reopen_registry(page, evidence["registry"])
            evidence["variant_forms"] = reopen_registry(page, evidence["variants"])
            linked = reopen_studies(page, evidence)
            evidence["canvas_review"] = canvas_review(page, evidence["workflow"])
            evidence["table_edit"] = edit_table_step(page, evidence["table_workflow"])
            evidence["aligned_mean"] = aligned_mean(page, evidence["variants"]["registered_curves"]["workflow"])
            from installed_twins import twin_checks

            evidence["individual"] = twin_checks(folder, address)
            for tool, digest in evidence["individual"]["results"].items():
                page.locator('#rail [data-go="records"]').click()
                field = page.locator("[data-evidence-search]")
                field.fill(digest)
                page.locator(f'#evidence-index [data-record="{digest}"]').click()
                page.locator(f'[data-saved-twin="{digest}"]').click()
                page.get_by_text("Conditional simulations only. No causal effect or training prescription follows.",
                                 exact=True).wait_for()
                page.get_by_text("Engine inputs and full output", exact=True).click()
                page.locator("details[open] pre").filter(has_text=digest).first.wait_for()
                print("Reopened installed", tool, flush=True)
                page.locator('#rail [data-go="canvas"]').click()
                page.locator("[data-evidence-search]").wait_for(state="detached")
            evidence["scenario_controls"] = scenario_controls(page, address, evidence["individual"])
            evidence["historical_versions"] = historical_versions(page, output)
            assert not errors, errors
            evidence["journeys"] = journey_receipts(evidence)
            return dict(browser=browser.version, viewport=page.viewport_size, reduced_motion=True,
                        webgl=False, sample_rows=4, saved_window=True, method_search=True, keyboard_routes=6,
                        reopened=reopened, linked=linked)
        except Exception:
            print("Studio page errors", ascii(errors))
            print("Studio screen", ascii(page.locator("body").inner_text()[:1800]))
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    path = Path(sys.argv[2])
    evidence = json.loads(path.read_text())
    evidence["browser"] = walk(Path(sys.argv[1]), evidence, path.parent)
    path.write_text(json.dumps(evidence, indent=2))
