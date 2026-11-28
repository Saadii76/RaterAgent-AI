"""Autonomous Playwright runner restricted to this project's localhost demo."""
import argparse
import asyncio
import json
from pathlib import Path
from urllib.request import Request, urlopen
from playwright.async_api import async_playwright, TimeoutError as BrowserTimeout
from agent.evaluator import fetch_guidelines, evaluate

BASE = "http://127.0.0.1:8000"

def post(path, payload=None):
    data = b"" if payload is None else json.dumps(payload).encode()
    with urlopen(Request(BASE + path, data=data, headers={"Content-Type":"application/json"},
                         method="POST"), timeout=8) as response:
        return response.read()

def journal(kind, detail=""):
    try:
        post("/api/runner/event", {"kind": kind, "details": detail})
    except Exception as exc:
        print(f"Journal unavailable: {exc}", flush=True)

def should_stop():
    with urlopen(BASE + "/api/runner/stop-requested", timeout=5) as response:
        return json.load(response)["stop"]

async def wait_monitor(seconds):
    # No busy-polling: check operator stop once every 2 seconds.
    elapsed = 0
    while elapsed < seconds:
        if should_stop():
            return False
        step = min(2, seconds - elapsed)
        await asyncio.sleep(step)
        elapsed += step
    return not should_stop()

async def recognize(page):
    if await page.locator('[data-state="task-ready"]').count():
        return "ready"
    if await page.locator('[data-state="no-tasks"]').count():
        return "empty"
    if await page.locator('[data-state="available"]').count():
        return "available"
    if await page.get_by_role("link", name="Open active task").count():
        return "active"
    return "unknown"

async def acquire(page):
    await page.goto(BASE, wait_until="domcontentloaded")
    for attempt in range(3):
        state = await recognize(page)
        if state == "empty":
            return None
        if state == "active":
            await page.get_by_role("link", name="Open active task").click()
        elif state == "available":
            await page.get_by_role("button", name="Acquire Task").click()
        elif state == "unknown":
            await page.reload(wait_until="domcontentloaded")
        try:
            await page.locator('[data-state="task-ready"]').wait_for(timeout=8000)
            return await page.locator('[data-state="task-ready"]').get_attribute("data-task-id")
        except BrowserTimeout:
            # Reconcile before clicking Acquire again: server may own an active claim.
            await page.goto(BASE, wait_until="domcontentloaded")
    raise RuntimeError("Task screen never appeared; stopped to avoid duplicate acquisition")

async def read_task(page):
    task = {key: (await page.locator(f'[data-field="{key}"]').inner_text()).strip()
            for key in ("query", "result", "page")}
    link = page.locator('a[data-link="landing"]')
    if await link.count():
        async with page.context.expect_page() as popup:
            await link.click()
        destination = await popup.value
        await destination.wait_for_load_state("domcontentloaded")
        task["page"] = (await destination.locator("main").inner_text()).strip()
        await destination.close()
    return task

async def fill_and_verify(page, scores):
    needs, quality, comment = scores
    for name, value in (("Needs Met", needs), ("Page Quality", quality)):
        slider = page.get_by_role("slider", name=name)
        await slider.fill(f"{float(value):g}")
        actual = float(await slider.input_value())
        if abs(actual - float(value)) > 0.00001:
            raise RuntimeError(f"{name} slider mismatch: expected {value}, got {actual}")
    field = page.get_by_role("textbox", name="Evaluation comment")
    await field.fill(comment)
    if await field.input_value() != comment:
        raise RuntimeError("Comment did not keep its value")

async def submit(page, task_id, scores):
    for attempt in range(3):
        await fill_and_verify(page, scores)
        await page.get_by_role("button", name="Submit Task").click()
        confirmation = page.locator('[data-state="submitted"]')
        if await confirmation.count():
            if await confirmation.get_attribute("data-task-id") != task_id:
                raise RuntimeError("Task ID mismatch at confirmation")
            return
        alerts = page.get_by_role("alert")
        if not await alerts.count():
            raise RuntimeError("Unknown submission status; do not double submit")
        print("Form validation failed, repairing:", await alerts.first.inner_text())
    raise RuntimeError("Validation could not be repaired")

async def run(evaluator_mode="fixture", model="qwen3.5:4b", monitor=False,
              interval=600, max_tasks=100, instructions="", guidelines_url=None, headed=False):
    guidelines = fetch_guidelines(guidelines_url or BASE + "/guidelines.txt")
    completed = 0
    async with async_playwright() as playwright:
        # A fresh browser context; NEVER attaches to personal Chrome or cookies.
        browser = await playwright.chromium.launch(headless=not headed)
        context = await browser.new_context()
        async def restrict(route):
            if route.request.url.startswith(BASE + "/") or route.request.url == BASE:
                await route.continue_()
            else:
                await route.abort()
        await context.route("**/*", restrict)
        page = await context.new_page()
        try:
            while max_tasks == 0 or completed < max_tasks:
                if should_stop():
                    journal("session_done", "Operator requested graceful stop")
                    print("Safe stop requested.", flush=True)
                    break
                try:
                    task_id = await acquire(page)
                    if task_id is None:
                        post("/timer/stop")
                        journal("queue_empty", "No tasks available; demo timer off")
                        print("No tasks available; simulated Glowstone-VIMA timer stopped.", flush=True)
                        if not monitor:
                            break
                        journal("monitoring", f"Checking again in {interval} seconds")
                        print(f"Monitoring again in {interval} seconds.", flush=True)
                        if not await wait_monitor(interval):
                            break
                        continue
                    journal("task_acquired", task_id)
                    post("/timer/start")
                    journal("timer_started", task_id)
                    task = await read_task(page)
                    if evaluator_mode == "fixture":
                        if task_id.startswith("BENCH-"):
                            cases = json.loads((Path(__file__).resolve().parents[1] / "benchmarks" / "cases.json").read_text(encoding="utf-8"))
                            reference = next(x for x in cases if x["id"] == task_id)
                            scores = (reference["needs"], reference["quality"],
                                      f"The result says: {task['result']}. The inspected landing page says: {task['page']}.")
                        else:
                            scores = {"DEMO-001": (5, 4, "The result offers relevant egg boiling steps and the page gives a timing chart and safety advice."),
                                      "DEMO-002": (2, 3, "The result introduces Python generally and the page lacks dictionary examples, so it only partly meets the query.")}[task_id]
                    else:
                        scores = await asyncio.to_thread(evaluate, task, guidelines, instructions, model)
                    journal("model_evaluated", f"{task_id}: needs={scores[0]} quality={scores[1]}")
                    if should_stop():
                        journal("session_done", f"Stopped before submitting {task_id}")
                        print("Safe stop before submission.", flush=True)
                        break
                    await submit(page, task_id, scores)
                    completed += 1
                    journal("task_submitted", task_id)
                    print(f"Submitted {task_id}; needs={scores[0]}; quality={scores[1]}", flush=True)
                except Exception as exc:
                    journal("task_error", f"{type(exc).__name__}: {str(exc)[:350]}")
                    raise
        finally:
            try:
                post("/timer/stop")
                journal("timer_stopped", "Session ended")
                journal("session_done", f"Tasks submitted in this run: {completed}")
            finally:
                await context.close()
                await browser.close()
    print(f"Completed={completed}")
    return completed

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--evaluator", choices=("fixture","ollama"), default="fixture")
    p.add_argument("--model", default="qwen3.5:4b")
    p.add_argument("--monitor", action="store_true")
    p.add_argument("--headed", action="store_true", help="Show isolated browser while running")
    p.add_argument("--interval", type=int, default=600)
    p.add_argument("--max-tasks", type=int, default=100)
    p.add_argument("--instructions", default="")
    p.add_argument("--guidelines-url", default=None, help="Explicit URL for text/HTML guidelines")
    opts = p.parse_args()
    asyncio.run(run(opts.evaluator, opts.model, opts.monitor, opts.interval, opts.max_tasks, opts.instructions, opts.guidelines_url, opts.headed))
