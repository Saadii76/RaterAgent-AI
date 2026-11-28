"""Operator console for the localhost synthetic evaluation lab.

Starts the isolated agent as a child process, not as a background ChatGPT job.
Explicit loopback-only control endpoints, safe stop request, and compact audit log.
"""
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
import os
import subprocess
import sys

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

router = APIRouter()
_root = Path(__file__).resolve().parents[1]
_lock = RLock()
_process = None
_stop = False
_history = deque(maxlen=400)
_last_exit_code = None
_last_reconciled_pid = None
_options = {}

def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def _local_only(request: Request):
    # Avoid an unauthenticated control surface on anything but loopback.
    host = request.client.host if request.client else ""
    if host in ("127.0.0.1", "::1", "testclient"):
        return
    # Docker bridge requests reach a localhost-published port via a private
    # interface. Enable explicitly only for local Docker deployments.
    if os.getenv("RATERAGENT_DOCKER_LOCAL") == "1":
        from ipaddress import ip_address
        try:
            if ip_address(host).is_private:
                return
        except ValueError:
            pass
    raise HTTPException(403, "Operator controls are loopback-only")

def _record(kind, details=None):
    from app.main import DB, lock
    item = {"when": _now(), "kind": kind, "details": str(details or "")[:500]}
    _history.append(item)
    with lock:
        DB.execute("INSERT INTO journal (timestamp, kind, details) VALUES (?,?,?)",
                   (item["when"], item["kind"], item["details"]))
        DB.commit()

class RunSettings(BaseModel):
    evaluator: str = "ollama"
    model: str = "qwen3.5:4b"
    monitoring: bool = True
    interval: int = Field(default=600, ge=10, le=86400)
    max_tasks: int = Field(default=0, ge=0, le=100000)
    headed: bool = False
    instructions: str = Field(default="", max_length=2000)
    guidelines_url: str = Field(default="", max_length=1500)

@router.get("/api/runner")
def runner_state(request: Request):
    _local_only(request)
    from app.main import DB, lock, active, timer_running, items
    global _last_reconciled_pid
    with _lock:
        process = _process
        running = process is not None and process.poll() is None
        if process is not None and not running and process.pid != _last_reconciled_pid:
            _last_reconciled_pid = process.pid
            from app import main as demo
            with lock:
                if demo.timer_running:
                    demo.timer_running = False
                    demo.events.append("demo_timer:stop_after_worker_exit")
            _record("worker_exit", f"pid={process.pid} exit_code={process.returncode}")
        with lock:
            journal = DB.execute("SELECT timestamp,kind,details FROM journal ORDER BY id DESC LIMIT 30").fetchall()
            return {
                "running": running, "pid": process.pid if running else None,
                "stop_requested": _stop, "exit_code": process.poll() if process else _last_exit_code,
                "options": _options.copy(),
                "active_task": active, "simulated_timer_running": timer_running,
                "remaining": sum(not t.done for t in items),
                "completed": sum(t.done for t in items),
                "events": [{"when": t, "kind": k, "details": d} for t, k, d in journal],
            }

@router.post("/api/runner/start")
def start_runner(settings: RunSettings, request: Request):
    _local_only(request)
    if settings.evaluator not in ("ollama", "fixture"):
        raise HTTPException(422, "Unknown evaluator")
    if any(c in settings.model for c in "\r\n\x00"):
        raise HTTPException(422, "Invalid model")
    if os.getenv("RATERAGENT_ALLOW_RUNNER", "0") != "1":
        raise HTTPException(403, "Runner launch is disabled; enable it explicitly on localhost")
    global _process, _stop, _last_exit_code, _options
    with _lock:
        if _process is not None and _process.poll() is None:
            raise HTTPException(409, "An agent session is already running")
        if _process is not None:
            _last_exit_code = _process.poll()
        _stop = False
        args = [sys.executable, "-m", "agent.runner", "--evaluator", settings.evaluator,
                "--model", settings.model, "--interval", str(settings.interval),
                "--max-tasks", str(settings.max_tasks)]
        if settings.monitoring: args.append("--monitor")
        if settings.headed: args.append("--headed")
        if settings.instructions: args.extend(["--instructions", settings.instructions])
        if settings.guidelines_url: args.extend(["--guidelines-url", settings.guidelines_url])
        log_dir = _root / "runlogs"
        log_dir.mkdir(exist_ok=True)
        logfile = log_dir / "agent.log"
        with logfile.open("ab") as handle:
            _process = subprocess.Popen(args, cwd=str(_root), stdout=handle,
                                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _options = settings.model_dump()
        _record("session_started", f"pid={_process.pid} model={settings.model}")
        return {"started": True, "pid": _process.pid}

@router.post("/api/runner/stop")
def stop_runner(request: Request):
    _local_only(request)
    global _stop
    with _lock:
        _stop = True
        # Stop the simulated timer immediately when the operator requests Stop,
        # even if local inference needs time to reach its next safe checkpoint.
        from app import main as demo
        with demo.lock:
            if demo.timer_running:
                demo.timer_running = False
                demo.events.append("demo_timer:stop_by_operator")
        _record("stop_requested", "graceful stop after safe checkpoint; demo timer off")
        return {"stop_requested": True}

@router.get("/api/runner/stop-requested")
def stop_requested(request: Request):
    _local_only(request)
    return {"stop": _stop}

class JournalEvent(BaseModel):
    kind: str = Field(min_length=1, max_length=64)
    details: str = Field(default="", max_length=500)

@router.post("/api/runner/event")
def append_event(event: JournalEvent, request: Request):
    _local_only(request)
    allowed = {"task_acquired", "task_submitted", "task_error", "model_evaluated",
               "queue_empty", "monitoring", "timer_started", "timer_stopped", "session_done"}
    if event.kind not in allowed:
        raise HTTPException(422, "Invalid event kind")
    _record(event.kind, event.details)
    return {"logged": True}

@router.get("/api/guidelines/local")
def local_guidelines(request: Request):
    _local_only(request)
    candidate = _root / "private_guidelines" / "vima_reference.txt"
    return {"available": candidate.is_file(),
            "source": "Private local reference" if candidate.is_file() else "Bundled synthetic rubric",
            "path": "private_guidelines/vima_reference.txt" if candidate.is_file() else "",
            "document_publicly_committed": False}

@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    _local_only(request)
    return """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>RaterAgent AI | Operator Dashboard</title>
<style>
:root{font-family:system-ui,sans-serif;color-scheme:dark;background:#0e1524;color:#ecf1fc}
body{max-width:1080px;margin:30px auto;padding:0 22px}h1{margin-bottom:4px}
small,.muted{color:#aab8d2}.layout{display:grid;grid-template-columns:1fr 1fr;gap:16px}
article{background:#172238;border:1px solid #34435d;border-radius:12px;padding:20px;margin:14px 0}
label{display:block;margin:12px 0 6px}input,textarea,select{box-sizing:border-box;width:100%;background:#0d182a;color:white;border:1px solid #50617e;border-radius:7px;padding:10px}
input[type=checkbox]{width:auto}button{padding:11px 18px;margin:10px 9px 0 0;background:#b6e961;color:#0e1826;border:none;border-radius:7px;font-weight:700;cursor:pointer}
button.secondary{background:#e2a6a6}button:disabled{opacity:.35}
pre{white-space:pre-wrap;max-height:310px;overflow:auto;font-size:12px;background:#0d182a;padding:12px;border-radius:8px}
em{color:#b6e961;font-style:normal}.metric{font-weight:700;font-size:25px}
@media(max-width:740px){.layout{grid-template-columns:1fr}}
</style></head><body>
<h1>RaterAgent AI</h1><p class="muted">Local operator dashboard · synthetic tasks only · no real Workpuls integration</p>
<div class="layout"><article><h2>Session controls</h2>
<label>Evaluator</label><select id="evaluator"><option value="ollama">Local Ollama</option><option value="fixture">Deterministic fixture</option></select>
<label>Model</label><input id="model" value="qwen3.5:4b">
<label>Guidelines URL or private local file path</label><input id="guidelines_url" placeholder="http://127.0.0.1:8000/guidelines.txt"><small id="guideline_status">Checking local reference...</small>
<label>Additional instructions</label><textarea id="instructions" rows="3"></textarea>
<label>Monitor interval, seconds</label><input id="interval" type="number" min="10" max="86400" value="600">
<label><input id="monitoring" type="checkbox" checked> Poll again when queue is empty</label>
<label><input id="headed" type="checkbox"> Show isolated browser</label>
<button id="start" onclick="run()">Start agent</button><button class="secondary" onclick="stop()">Stop safely</button><button id="benchmark" onclick="loadBench()">Load 20 benchmark tasks</button>
<p id="notification" role="status"></p></article>
<article><h2>Live status</h2><p>Status: <em id="running">Checking...</em></p>
<p>Current task: <strong id="task">—</strong></p>
<div class="layout"><div><div class="metric" id="complete">—</div><small>Completed</small></div><div><div class="metric" id="remaining">—</div><small>Remaining</small></div></div>
<p>Simulated timer: <strong id="timer">—</strong></p>
<p>Stop requested: <strong id="stopflag">—</strong></p><p>Benchmark: <strong id="benchmark_score">Not run</strong></p>
<p><a style="color:#b6e961" href="/" target="_blank">Open synthetic rating website</a></p>
<h3>Execution journal</h3><pre id="journal">—</pre></article></div>
<p class="muted">No session starts automatically. Stop is graceful: the agent finishes or abandons the current operation at a safe checkpoint.</p>
<article><h2>Live-site inspector (experimental)</h2><p>The Start agent button above runs <strong>synthetic localhost tasks only</strong>.
For a read-only RaterHub inspection using your already signed-in Chrome Work window, run <code>inspect-work-chrome.ps1</code> (or the desktop Live Inspector shortcut). No new Google sign-in is required.
No external task acquisition, form filling, or real submission is enabled through this dashboard.</p></article>
<script>
function input(id){return document.getElementById(id)}
async function request(path,body){let response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});let data=await response.json();if(!response.ok)throw Error(data.detail||response.status);return data}
async function run(){try{let x=await request('/api/runner/start',{evaluator:input('evaluator').value,model:input('model').value,guidelines_url:input('guidelines_url').value,instructions:input('instructions').value,interval:Number(input('interval').value),monitoring:input('monitoring').checked,headed:input('headed').checked,max_tasks:0});input('notification').textContent='Agent started, PID '+x.pid;refresh()}catch(e){input('notification').textContent='Start failed: '+e.message}}
async function stop(){try{await request('/api/runner/stop');input('notification').textContent='Safe stop requested';refresh()}catch(e){input('notification').textContent=e.message}}
async function loadBench(){try{let x=await request('/api/benchmark/load');input('notification').textContent='Loaded '+x.loaded+' synthetic benchmark tasks';refresh()}catch(e){input('notification').textContent='Cannot load benchmark: '+e.message}}
async function refresh(){try{let s=await(await fetch('/api/runner')).json();input('running').textContent=s.running?'RUNNING':'STOPPED';input('task').textContent=s.active_task||'None';input('complete').textContent=s.completed;input('remaining').textContent=s.remaining;input('timer').textContent=s.simulated_timer_running?'On':'Off';input('stopflag').textContent=s.stop_requested?'Yes':'No';input('start').disabled=s.running;input('benchmark').disabled=s.running;let b=await(await fetch('/api/benchmark/report')).json();input('benchmark_score').textContent=b.evaluated+' / '+b.total+' evaluated; '+(b.both_accuracy===null?'n/a':Math.round(b.both_accuracy*100)+'%')+' both ratings match';input('journal').textContent=s.events.map(x=>x.when+' | '+x.kind+' | '+x.details).join('\\n')||'No events yet'}catch(e){input('running').textContent='Cannot connect'}}
async function detectGuidelines(){try{let r=await(await fetch("/api/guidelines/local")).json();if(r.available && !input("guidelines_url").value){input("guidelines_url").value=r.path;input("guideline_status").textContent="Private reference available on this computer; snapshot does not auto-sync."}else{input("guideline_status").textContent="Using bundled rubric unless a source is provided."}}catch(e){input("guideline_status").textContent="Guidelines lookup unavailable"}}
detectGuidelines();refresh();setInterval(refresh,3000)
</script></body></html>"""
