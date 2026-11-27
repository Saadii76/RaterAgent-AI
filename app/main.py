"""Local synthetic rating interface: deliberately not a third-party integration."""
from dataclasses import dataclass
from threading import RLock
from html import escape
from fastapi import FastAPI, Form, HTTPException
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
    needs: int | None = None
    quality: int | None = None
    comment: str = ""

items = [
    Task("DEMO-001", "How do I boil an egg?", "Simple instructions for boiling an egg, including minutes.", "Detailed food-safety and cooking instructions with a timing chart."),
    Task("DEMO-002", "Python dictionary tutorial", "A brief introduction to Python programming.", "An introductory article about Python but no examples of dictionaries."),
]
active = None
timer_running = False
events = []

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
    global active
    with lock:
        if not active:
            candidate = next((x for x in items if not x.done), None)
            if candidate:
                active = candidate.id
                events.append("acquired:" + active)
        return RedirectResponse("/task/" + active if active else "/", status_code=303)

def task_ui(t, error=""):
    warning = f'<div role="alert" class="error">{escape(error)}</div>' if error else ""
    return frame(f"""<h2 data-state="task-ready" data-task-id="{t.id}">Task {t.id}</h2>
<p><b>Query</b> <span data-field="query">{escape(t.query)}</span></p>
<p><b>Result</b> <span data-field="result">{escape(t.result)}</span></p>
<p><b>Page</b> <span data-field="page">{escape(t.page)}</span></p>
{warning}<form action="/submit/{t.id}" method="post">
<label>Needs Met <input name="needs" aria-label="Needs Met" type="range" min="1" max="5" value="{t.needs or 3}"></label>
<label>Page Quality <input name="quality" aria-label="Page Quality" type="range" min="1" max="5" value="{t.quality or 3}"></label>
<label>Evaluation comment <textarea name="comment" aria-label="Evaluation comment" required>{escape(t.comment)}</textarea></label>
<button>Submit Task</button></form>""")

@app.get("/task/{task_id}", response_class=HTMLResponse)
def task(task_id: str):
    with lock:
        t = next((x for x in items if x.id == task_id), None)
        if t is None or t.done or active != task_id:
            raise HTTPException(404, "Not active")
        return task_ui(t)

@app.post("/submit/{task_id}", response_class=HTMLResponse)
def submit(task_id: str, needs: int = Form(...), quality: int = Form(...), comment: str = Form("")):
    global active
    with lock:
        t = next((x for x in items if x.id == task_id), None)
        if not t or t.done or active != task_id:
            raise HTTPException(409, "Already submitted or not active")
        t.needs, t.quality, t.comment = needs, quality, comment
        if not 1 <= needs <= 5 or not 1 <= quality <= 5 or len(comment.strip()) < 25:
            events.append("invalid:" + task_id)
            return task_ui(t, "Ratings must be 1-5; comment must be at least 25 characters.")
        t.done = True
        active = None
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
    timer_running = action == "start"
    events.append("demo_timer:" + action)
    return {"simulated_project": "Glowstone-VIMA", "running": timer_running}

@app.get("/audit")
def audit():
    return {"events": events, "timer_running": timer_running, "remaining": sum(not x.done for x in items), "completed": [x.id for x in items if x.done]}

@app.post("/reset")
def reset():
    global active, timer_running
    active = None
    timer_running = False
    events.clear()
    for t in items:
        t.done = False
        t.needs = t.quality = None
        t.comment = ""
    return {"reset": True}
