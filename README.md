# RaterAgent AI

**Local-first, no-paid-API autonomous browser evaluation agent** created as an AI engineering portfolio demonstration.

![Local task evaluation demo](docs/demo.png)

This repository contains a **synthetic task lab**, not a live RaterHub integration. The Glowstone-VIMA timer is simulated. Do not use the demo to claim real work hours or submit to third-party sites without authorization.

## Verified on Windows

- Python 3.10, Playwright Chromium, Ollama `qwen3.5:4b`
- Deterministic browser runner: **2/2 synthetic tasks submitted**
- Real local Ollama inference: **2/2 synthetic tasks submitted**
- Application validation and recovery tests: **6 passed**
- Demo timer: starts on acquired tasks and stops on an empty queue
- Simulated stuck-acquisition recovery, validation repair and SQLite persistence tested
- Container image built and local Docker endpoint returned HTTP 200
- GitHub Actions CI runs Python tests on every push

## Quick start (Windows)

Run `powershell -NoProfile -ExecutionPolicy Bypass -File .\start-demo.ps1` from this directory. Use `-Fixture` for deterministic sample ratings, `-Headed` for a visible isolated Chromium window, and `-Monitor` to check every 600 seconds while waiting for new local tasks.

## Installation

Install [Python](https://python.org), [Ollama](https://ollama.com), and optionally Docker Desktop. Ollama requires no paid API key. Download model once:

```powershell
ollama pull qwen3.5:4b
```

From the project folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```powershell
.\.venv\Scripts\Activate.ps1
python -m agent.runner --evaluator fixture
```

For **real local model ratings**:

```powershell
python -m agent.runner --evaluator ollama --model qwen3.5:4b
```

Add `--headed` to watch the agent operate in an isolated Chromium window. Use `--guidelines-url https://...` for another accessible text/HTML guideline, and `--instructions "..."` for additional preferences.

To re-populate demo tasks:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/reset -Method Post
```

To check availability every 10 minutes (while the process remains running):

```powershell
python -m agent.runner --evaluator ollama --monitor --interval 600
```

Open the demo at http://127.0.0.1:8000 and audit at http://127.0.0.1:8000/audit. Pass `--guidelines-url https://your-guidelines-url` to load an explicit text/HTML rubric (or use the bundled one).

## Docker (demo website)

```powershell
docker compose up --build
```

Run the Playwright agent and Ollama on the Windows host in separate terminals. Docker Desktop must be started first.

## Architecture

`app/main.py` exposes a local synthetic queue, rating sliders, validation, submission confirmation, and a simulated timer. `agent/runner.py` launches a fresh isolated Playwright Chromium context, safely reconciles task acquisition, sets controls, verifies submission confirmation, and continues until the queue is empty (or polls again if `--monitor` is set). `agent/evaluator.py` sends guideline text and task evidence to local Ollama and validates structured output.

The website and all browser interactions are restricted to the local demo. No login bypass, hidden AI use, private employer task access, or actual Workpuls integration is implemented.

## Current limitations

- Synthetic queue state and active claims are checkpointed in SQLite (`rateragent.sqlite3`) and recover after server restarts. Demo timer always defaults to off on restart.
- Two small synthetic tasks are provided, not a scored benchmark dataset.
- Guideline ingestion currently supports text/HTML from a supplied URL. The default demo uses its bundled rubric, and task source pages are opened in an isolated browser tab before evaluation. PDF and complex JS sites require future adapters.
- Browser recovery and simulated first-submit validation repair have been tested. Use `/simulate/stuck-once` or `/simulate/validation-once` (POST) after `/reset` to reproduce them.
- An Ollama 500 error and an ungrounded evidence answer were encountered during testing; the evaluator now retries transient transport errors and requests corrected model evidence within a bounded limit, without substituting guessed ratings.
- Model ratings are not automatically equivalent to human expert labels; verify evidence quality separately.

Run tests with `python -m pytest -q`.

## Portfolio focus

Shows automated browser navigation, local LLM inference, structured evaluation, evidence checks, UI state verification, safe retries, and simulated task lifecycle tracking without purchased tokens.
