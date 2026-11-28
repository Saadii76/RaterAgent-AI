"""Local synthetic rating interface: deliberately not a third-party integration."""
from dataclasses import dataclass
from threading import RLock
import os
import sqlite3
import json
from pathlib import Path
from html import escape
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, PlainTextResponse

app = FastAPI(title="RaterAgent AI demo")
lock = RLock()
GUIDELINES = """Demo evaluation guidelines:
1. Needs Met: 1=irrelevant, 3=partially answers, 5=direct and complete.
2. Page Quality: 1=poor, 3=mixed, 5=clear and supported.
3. Justify both ratings with direct evidence from the query, result and page text.
4. Never invent evidence, visits, or completed tests.
"""
@dataclass
class Task:
    id: str
    query: str
    result: str
    page: str
    done: bool = False
    needs: float | None = None
    quality: float | None = None
    comment: str = ""

items = [
    Task("DEMO-001", "How do I boil an egg?", "Simple instructions for boiling an egg, including minutes.", "Detailed food-safety and cooking instructions with a timing chart."),
    Task("DEMO-002", "Python dictionary tutorial", "A brief introduction to Python programming.", "An introductory article about Python but no examples of dictionaries."),
]
active = None
timer_running = False
events = []
STUCK_ONCE = False
VALIDATION_ONCE = False

# Durable synthetic queue checkpoint: no external service or private data.
DB_PATH = os.environ.get("RATERAGENT_DB", "rateragent.sqlite3")
db_directory = os.path.dirname(os.path.abspath(DB_PATH))
os.makedirs(db_directory, exist_ok=True)
DB = sqlite3.connect(DB_PATH, check_same_thread=False)
DB.execute("CREATE TABLE IF NOT EXISTS task_states (id TEXT PRIMARY KEY, done INTEGER, needs INTEGER, quality INTEGER, comment TEXT)")
DB.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT)")
DB.execute("CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL, kind TEXT NOT NULL, details TEXT NOT NULL)")
DB.execute("CREATE TABLE IF NOT EXISTS task_catalog (id TEXT PRIMARY KEY, query TEXT NOT NULL, result TEXT NOT NULL, page TEXT NOT NULL)")
old_catalog = DB.execute("SELECT id, query, result, page FROM task_catalog ORDER BY rowid").fetchall()
if old_catalog:
    items[:] = [Task(*entry) for entry in old_catalog]
DB.commit()
for item in items:
    stored = DB.execute("SELECT done, needs, quality, comment FROM task_states WHERE id=?", (item.id,)).fetchone()
    if stored:
        item.done, item.needs, item.quality, item.comment = bool(stored[0]), stored[1], stored[2], stored[3]
saved_active = DB.execute("SELECT value FROM metadata WHERE key='active'").fetchone()
if saved_active and any(x.id == saved_active[0] and not x.done for x in items):
    active = saved_active[0]

def persist():
    DB.execute("DELETE FROM task_catalog")
    for item in items:
        DB.execute("INSERT INTO task_catalog VALUES (?,?,?,?)", (item.id, item.query, item.result, item.page))
        DB.execute("INSERT OR REPLACE INTO task_states VALUES (?,?,?,?,?)", (item.id, int(item.done), item.needs, item.quality, item.comment))
    DB.execute("INSERT OR REPLACE INTO metadata VALUES ('active', ?)", (active or "",))
    DB.commit()

def frame(body):
    return f"""<!doctype html><html><head><title>RaterAgent Demo</title><style>
body{{font:16px system-ui;max-width:790px;margin:36px auto;line-height:1.6;color:#222}}
main{{padding:25px;border:1px solid #ccc;border-radius:12px}}
label{{display:block;margin-top:15px}}textarea{{width:100%}}
button{{padding:9px 18px;margin-top:16px}}.error{{color:#a00}}
</style></head><body><h1>RaterAgent AI / Synthetic Lab</h1><main>{body}</main></body></html>"""

@app.get("/", response_class=HTMLResponse)
def queue():
    with lock:
        if active:
            return frame(f'<p>Active task: {escape(active)}</p><a href="/task/{escape(active)}">Open active task</a>')
        if all(t.done for t in items):
            return frame('<h2 data-state="no-tasks">No tasks available</h2>')
        return frame('<h2 data-state="available">Tasks available</h2><form action="/acquire" method="post"><button>Acquire Task</button></form>')

@app.post("/acquire")
def acquire():
    global active, STUCK_ONCE
    with lock:
        if not active:
            candidate = next((x for x in items if not x.done), None)
            if candidate:
                active = candidate.id
                events.append("acquired:" + active)
        persist()
        if STUCK_ONCE:
            STUCK_ONCE = False
            events.append("simulated_stuck_acquisition")
            return HTMLResponse(frame("<h2>Loading task ...</h2>"))
        return RedirectResponse("/task/" + active if active else "/", status_code=303)

def task_ui(t, error=""):
    warning = f'<div role="alert" class="error">{escape(error)}</div>' if error else ""
    return frame(f"""<h2 data-state="task-ready" data-task-id="{t.id}">Task {t.id}</h2>
<p><b>Query</b> <span data-field="query">{escape(t.query)}</span></p>
<p><b>Result</b> <span data-field="result">{escape(t.result)}</span></p>
<p><b>Page</b> <span data-field="page">{escape(t.page)}</span></p>
<p><a href="/page/{t.id}" target="_blank" data-link="landing">Open landing page</a></p>
{warning}<form action="/submit/{t.id}" method="post">
<label>Needs Met <input name="needs" aria-label="Needs Met" type="range" min="1" max="5" step="0.5" value="{t.needs or 3}"></label>
<label>Page Quality <input name="quality" aria-label="Page Quality" type="range" min="1" max="5" step="0.5" value="{t.quality or 3}"></label>
<label>Evaluation comment <textarea name="comment" aria-label="Evaluation comment" required>{escape(t.comment)}</textarea></label>
<button>Submit Task</button></form>""")

@app.get("/task/{task_id}", response_class=HTMLResponse)
def task(task_id: str):
    with lock:
        t = next((x for x in items if x.id == task_id), None)
        if t is None or t.done or active != task_id:
            raise HTTPException(404, "Not active")
        return task_ui(t)

@app.get("/page/{task_id}", response_class=HTMLResponse)
def landing_page(task_id: str):
    t = next((x for x in items if x.id == task_id), None)
    if t is None:
        raise HTTPException(404, "Unknown landing page")
    return frame(f"<h2>Landing page preview</h2><p>{escape(t.page)}</p>")

@app.post("/submit/{task_id}", response_class=HTMLResponse)
def submit(task_id: str, needs: float = Form(...), quality: float = Form(...), comment: str = Form("")):
    global active, VALIDATION_ONCE
    with lock:
        t = next((x for x in items if x.id == task_id), None)
        if not t or t.done or active != task_id:
            raise HTTPException(409, "Already submitted or not active")
        t.needs, t.quality, t.comment = needs, quality, comment
        persist()
        if VALIDATION_ONCE:
            VALIDATION_ONCE = False
            events.append("simulated_validation_error:" + task_id)
            return task_ui(t, "Simulated validation failure: check fields and retry.")
        if not 1 <= needs <= 5 or not 1 <= quality <= 5 or (needs * 2) % 1 or (quality * 2) % 1 or len(comment.strip()) < 25:
            events.append("invalid:" + task_id)
            return task_ui(t, "Ratings must be 1-5; comment must be at least 25 characters.")
        t.done = True
        active = None
        persist()
        events.append("submitted:" + task_id)
        return frame(f'<h2 data-state="submitted" data-task-id="{task_id}">Submission confirmed</h2><a href="/">Next task</a>')

@app.get("/guidelines.txt", response_class=PlainTextResponse)
def guidelines():
    return GUIDELINES

@app.post("/timer/{action}")
def timer(action: str):
    global timer_running
    if action not in {"start", "stop"}:
        raise HTTPException(400)
    requested = action == "start"
    if timer_running != requested:
        timer_running = requested
        events.append("demo_timer:" + action)
    return {"simulated_project": "Glowstone-VIMA", "running": timer_running}

@app.get("/audit")
def audit():
    return {"events": events, "timer_running": timer_running, "remaining": sum(not x.done for x in items), "completed": [x.id for x in items if x.done]}

@app.post("/simulate/stuck-once")
def simulate_stuck():
    global STUCK_ONCE
    STUCK_ONCE = True
    return {"stuck_next_acquisition": True}

@app.post("/simulate/validation-once")
def simulate_validation():
    global VALIDATION_ONCE
    VALIDATION_ONCE = True
    return {"reject_next_submission_once": True}

@app.post("/reset")
def reset(request: Request):
    from app.console import runner_state
    if runner_state(request)["running"]:
        raise HTTPException(409, "Stop the agent before resetting tasks")
    global active, timer_running, STUCK_ONCE, VALIDATION_ONCE
    active = None
    timer_running = False
    STUCK_ONCE = False
    VALIDATION_ONCE = False
    events.clear()
    items[:] = [
        Task("DEMO-001", "How do I boil an egg?", "Simple instructions for boiling an egg, including minutes.", "Detailed food-safety and cooking instructions with a timing chart."),
        Task("DEMO-002", "Python dictionary tutorial", "A brief introduction to Python programming.", "An introductory article about Python but no examples of dictionaries."),
    ]
    for t in items:
        t.done = False
        t.needs = t.quality = None
        t.comment = ""
    persist()
    return {"reset": True}

# Loopback-only operator interface
from app.console import router as operator_router
app.include_router(operator_router)

@app.post("/api/benchmark/load")
def load_benchmark(request: Request):
    from app.console import _local_only, _record
    _local_only(request)
    from app.console import runner_state
    if runner_state(request)["running"]:
        raise HTTPException(409, "Stop the agent before loading a new benchmark")
    global active, timer_running
    with lock:
        examples = json.loads((Path(__file__).resolve().parents[1] / "benchmarks" / "cases.json").read_text(encoding="utf-8"))
        if not (10 <= len(examples) <= 500):
            raise HTTPException(400, "Unexpected benchmark size")
        active = None
        timer_running = False
        items[:] = [Task(e["id"],e["query"],e["result"],e["page"]) for e in examples]
        persist()
    _record("benchmark_loaded", str(len(items)) + " synthetic cases")
    return {"loaded": len(items), "description": "Synthetic benchmark, reference ratings not expert-validated"}

@app.get("/api/benchmark/report")
def benchmark_report(request: Request):
    from app.console import _local_only
    _local_only(request)
    cases = json.loads((Path(__file__).resolve().parents[1] / "benchmarks" / "cases.json").read_text(encoding="utf-8"))
    labels = {e["id"]: e for e in cases}
    completed = [t for t in items if t.id in labels and t.done]
    score_both = sum(t.needs == labels[t.id]["needs"] and t.quality == labels[t.id]["quality"] for t in completed)
    score_needs = sum(t.needs == labels[t.id]["needs"] for t in completed)
    score_quality = sum(t.quality == labels[t.id]["quality"] for t in completed)
    n = len(completed)
    return {"total": len(cases), "evaluated": n, "both_exact": score_both,
            "needs_exact": score_needs, "quality_exact": score_quality,
            "both_accuracy": round(score_both/n, 3) if n else None,
            "needs_accuracy": round(score_needs/n, 3) if n else None,
            "quality_accuracy": round(score_quality/n, 3) if n else None,
            "caveat": "Hand-written synthetic reference labels; not a blinded expert quality assessment."}
