"""Safety and reliability checks for the opt-in live-page inspector.

All Playwright activity runs against mocked HTML, never a real rating site.
"""
import asyncio
import pytest

from agent.live_adapter import (
    allowed_url, action_from_label, exact_action, result_ids, validate_review,
    inspect_page, click_approved_submit, Snapshot
)
from agent.live_review import validate_evidence, render_review

def test_raterhub_domain_is_exact_and_https():
    assert allowed_url("https://www.raterhub.com/evaluation/rater/task/show")
    assert allowed_url("https://raterhub.com/")
    assert not allowed_url("https://raterhub.com.attacker.example/task")
    assert not allowed_url("http://www.raterhub.com/")
    assert not allowed_url("https://notraterhub.com/")
    assert not allowed_url("file:///etc/passwd")

def test_submit_buttons_are_not_confused():
    assert action_from_label("Submit") == "Submit"
    assert action_from_label("Submit and Stop Rating") == "Submit and Stop Rating"
    assert action_from_label("Cancel") == "Cancel"
    assert action_from_label("Submit Task") is None
    buttons=[{"text":"Submit", "visible":True, "enabled":True},
             {"text":"Submit and Stop Rating", "visible":True,"enabled":True},
             {"text":"Cancel", "visible":True,"enabled":True}]
    assert exact_action(buttons,"Submit")["text"]=="Submit"
    assert exact_action(buttons,"Submit and Stop Rating")["text"]=="Submit and Stop Rating"
    with pytest.raises(ValueError):
        exact_action(buttons + [buttons[0]], "Submit")

def test_result_ids_and_review_validation():
    assert result_ids("L1 something R1 something L2 another R3 and L2") == ["L1","L2","R1","R3"]
    row={"needs":3.5,"quality":None,
         "comment":"The result is tangential to the intent, and no Page Quality control exists."}
    validate_review({"L1":row},["L1"])
    with pytest.raises(ValueError):
        validate_review({"L1":row},["L1","R1"])
    with pytest.raises(ValueError):
        validate_review({"L1":dict(row,needs=3.25)},["L1"])

def test_evidence_requires_real_landing_text():
    payload={"query":"What should I do now?","results":[
        {"id":"L1","result":"A long discussion of related experiences and solutions",
         "page":"Visible user comments and detailed solutions about the specific problem",
         "page_reviewed":True}
    ]}
    assert len(validate_evidence(payload)) == 1
    with pytest.raises(ValueError):
        validate_evidence({"query":payload["query"],"results":[dict(payload["results"][0],page_reviewed=False)]})

def test_review_html_escapes_untrusted_sources():
    html = render_review({"query":"<script>alert(1)</script>","ratings":{
        "L1":{"needs":2,"quality":None,"comment":"<img src=x onerror=alert(1)>"},
    }})
    assert "<script>" not in html
    assert "<img " not in html
    assert "Not submitted" in html

def test_browser_inspector_never_clicks_and_requires_fresh_approval():
    async def scenario():
        from playwright.async_api import async_playwright
        document="""<html><title>RaterHub practice</title><body>
        <h1>Query: how to remove a stain</h1><section>L1 First result</section>
        <section>R1 Second result</section>
        <label>Needs Met L1<input id="L1-needs" type="range" min="1" max="5" step=".5" value="2"></label>
        <label>Page Quality L1<input id="L1-quality" type="range" min="1" max="5" step=".5" value="3"></label>
        <textarea id="L1-comment"></textarea>
        <label>Needs Met R1<input id="R1-needs" type="range" min="1" max="5" step=".5" value="2"></label>
        <label>Page Quality R1<input id="R1-quality" type="range" min="1" max="5" step=".5" value="3"></label>
        <textarea id="R1-comment"></textarea>
        <button onclick="window.clicked='submit'">Submit</button>
        <button onclick="window.clicked='stop'">Submit and Stop Rating</button>
        <button onclick="window.clicked='cancel'">Cancel</button>
        </body></html>"""
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True)
            context=await browser.new_context()
            async def mock(route):
                await route.fulfill(body=document,content_type="text/html")
            await context.route("https://www.raterhub.com/**",mock)
            page=await context.new_page()
            await page.goto("https://www.raterhub.com/evaluation/rater/task/show")
            snap=await inspect_page(page)
            assert set(snap.block_ids)=={"L1","R1"}
            assert len(snap.buttons)==3
            assert await page.evaluate("window.clicked || null") is None
            draft={b:{"needs":2,"quality":3,"comment":"The content only partly addresses the user's request."}
                   for b in snap.block_ids}
            with pytest.raises(PermissionError):
                await click_approved_submit(page,snap,draft,approval="YES")
            assert await page.evaluate("window.clicked || null") is None
            # The exact approval is still insufficient without a verified field map.
            with pytest.raises(RuntimeError):
                await click_approved_submit(page,snap,draft,approval="APPROVE Submit "+snap.url)
            assert await page.evaluate("window.clicked || null") is None
            mapping = {}
            for block, entry in draft.items():
                mapping[block] = {
                    "needs":f"#{block}-needs", "quality":f"#{block}-quality",
                    "comment":f"#{block}-comment"
                }
                await page.locator(mapping[block]["comment"]).fill(entry["comment"])
            # A changed comment blocks even a correctly approved click.
            await page.locator("#L1-comment").fill("A different, unapproved comment")
            with pytest.raises(RuntimeError):
                await click_approved_submit(page,snap,draft,
                    approval="APPROVE Submit "+snap.url, field_map=mapping)
            assert await page.evaluate("window.clicked || null") is None
            await page.locator("#L1-comment").fill(draft["L1"]["comment"])
            # Verify only the specifically approved action is clicked on a filled mock.
            await click_approved_submit(page,snap,draft,
                approval="APPROVE Submit "+snap.url, field_map=mapping)
            assert await page.evaluate("window.clicked") == "submit"
            # Do not allow a second click in an ambiguously submitted task tab.
            with pytest.raises(RuntimeError):
                await click_approved_submit(page,snap,draft,
                    approval="APPROVE Submit and Stop Rating "+snap.url,
                    field_map=mapping, mode="Submit and Stop Rating")
            assert await page.evaluate("window.clicked") == "submit"
            # A fresh, separately approved mock task may use the stop action.
            second = await context.new_page()
            await second.goto("https://www.raterhub.com/evaluation/rater/task/show")
            second_snap = await inspect_page(second)
            for block in draft:
                await second.locator(f"#{block}-comment").fill(draft[block]["comment"])
            await click_approved_submit(second,second_snap,draft,
                approval="APPROVE Submit and Stop Rating "+second_snap.url,
                field_map=mapping, mode="Submit and Stop Rating")
            assert await second.evaluate("window.clicked") == "stop"
            await browser.close()
    asyncio.run(scenario())

def test_live_page_state_classification_is_conservative():
    from agent.live_adapter import page_state
    available=[{"text":"Acquire if available","enabled":True,"visible":True}]
    task=[{"text":"Submit","enabled":True,"visible":True},
          {"text":"Submit and Stop Rating","enabled":True,"visible":True}]
    assert page_state(available,"Welcome to Rater Hub")=="available"
    assert page_state(task,"R1 example result")=="task"
    assert page_state([], "No tasks are currently available")=="empty"
    assert page_state([], "Loading your current task...")=="unknown"
    assert page_state([dict(available[0], visible=False)],"Welcome")=="unknown"

def test_ten_block_coverage_requires_all_comments():
    from agent.live_adapter import validate_review
    blocks=[f"L{i}" for i in range(1,6)]+[f"R{i}" for i in range(1,6)]
    review={k:{"needs":2.5,"quality":3.0,"comment":"This page addresses only part of the specific user question."}
            for k in blocks}
    validate_review(review,blocks)
    del review["R5"]
    with pytest.raises(ValueError):
        validate_review(review,blocks)

def test_supervised_fill_requires_explicit_approval_and_verified_mapping():
    async def scenario():
        from playwright.async_api import async_playwright
        from agent.live_adapter import fill_review_fields
        document="""<html><body><p>L1 Synthetic rating block</p>
        <input id="nm" type="range" step=".5" min="1" max="5" value="3">
        <input id="pq" type="range" step=".5" min="1" max="5" value="3">
        <textarea id="comment"></textarea><button>Submit</button></body></html>"""
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True)
            context=await browser.new_context()
            await context.route("https://www.raterhub.com/**",
                lambda route: route.fulfill(body=document, content_type="text/html"))
            page=await context.new_page()
            await page.goto("https://www.raterhub.com/evaluation/rater/task/show")
            snap=await inspect_page(page)
            rating={"L1":{"needs":4.5,"quality":2.5,
                           "comment":"The result addresses several aspects of the request but the page has weak sourcing."}}
            mapping={"L1":{"needs":"#nm","quality":"#pq","comment":"#comment"}}
            with pytest.raises(PermissionError):
                await fill_review_fields(page,snap,rating,mapping,approval="OK")
            assert await page.locator("#nm").input_value()=="3"
            with pytest.raises(RuntimeError):
                await fill_review_fields(page,snap,rating,
                    {"L1":{"needs":"#nonexistent","quality":"#pq","comment":"#comment"}},
                    approval="APPROVE FILL "+snap.url)
            assert await page.locator("#pq").input_value()=="3"
            await fill_review_fields(page,snap,rating,mapping,
                approval="APPROVE FILL "+snap.url)
            assert await page.locator("#nm").input_value()=="4.5"
            assert await page.locator("#pq").input_value()=="2.5"
            assert await page.locator("#comment").input_value()==rating["L1"]["comment"]
            await browser.close()
    asyncio.run(scenario())
