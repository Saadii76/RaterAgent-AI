# RaterAgent AI

A **free, local-first, autonomous browser evaluation laboratory** demonstrating task acquisition, guideline-grounded local AI, browser controls, verified submission, recovery, monitoring, and auditability.

![Synthetic evaluation UI](docs/demo.png)

![Operator dashboard](docs/dashboard_benchmark.png)

> **Scope:** This repository runs against a self-hosted, synthetic evaluation website. It does not connect to real RaterHub, Workpuls, or any employer's production service. The displayed Glowstone-VIMA timer is a simulation, not a record of paid work.

## Quick start on Windows

The application is installed and tested at `C:\Users\SAAD\Documents\RaterAgent-AI` on the original development laptop.

1. Run `open-dashboard.ps1` (or its desktop shortcut). This opens `http://127.0.0.1:8000/dashboard`.
2. Select **Local Ollama** and `qwen3.5:4b` (or choose the deterministic fixture for fast browser smoke tests).
3. Optionally enter an HTTP(S) guidelines link, a local text/PDF path, and additional instructions.
4. Choose the 600-second (10-minute) monitor interval and **Start agent**.
5. Observe the journal and task state. **Stop safely** asks the running agent to finish or abandon the current operation at a checkpoint.

**Nothing is submitted to any external website.** The agent only submits to the local demo.

For a fresh 20-case demonstration, click **Load 20 benchmark tasks** before Start. This is a hand-labeled synthetic test set, not a validated expert benchmark.

## Software (no API keys or paid tokens)

- Python 3.10+ and FastAPI
- Playwright with an isolated Chromium browser context
- Ollama with the locally installed `qwen3.5:4b` model
- SQLite for task checkpoints and durable execution history
- pypdf for text-based PDF guideline documents
- Docker / Compose for the demo web application
- pytest and GitHub Actions

Model inference can be slow on CPU hardware. The working laptop has about 16 GB RAM and integrated Intel graphics, and local model output sometimes fails validation or differs from reference labels. No paid API is required.

## Installation on another Windows PC

```powershell
git clone https://github.com/Saadii76/RaterAgent-AI.git
cd RaterAgent-AI
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
ollama pull qwen3.5:4b
powershell -NoProfile -ExecutionPolicy Bypass -File .\open-dashboard.ps1
```

To run from command line instead:

```powershell
# Start the web app separately
$env:RATERAGENT_ALLOW_RUNNER="1"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Second terminal: local AI and ten-minute queue monitoring
.\.venv\Scripts\python.exe -m agent.runner --evaluator ollama --monitor --interval 600
```

Add `--headed` to show Chromium. The browser is isolated from your personal browser cookies/tabs.

## Timed supervised rating — Phase 8

Run the **RaterAgent Live Bridge** desktop shortcut before you acquire a task in the existing Chrome Work profile. Task capture and grounded draft preparation start automatically; no Developer Tools, source-inspection tabs, localhost dashboards or floating page controls are required. The agent uses the lower bound of RaterHub's **estimated** time (for example 12 minutes out of 12–15), reserves the final **2½ minutes for review/submission**, and displays 5m/2m/1m warnings on the extension toolbar. A separate visible *actual expiration countdown* overrides the planning estimate when available. Evidence retrieval is parallel and duplicate results reuse work. The extension never automatically submits or acquires tasks. See [Phase 8 timed workflow](docs/LIVE_EXECUTION.md).

## Supervised Python-to-Chrome live form filling (Phase 7)

The Work Chrome **Live Bridge** extension connects the operator's already signed-in Chrome Work task to a loopback-only Python/Ollama agent. Python prepares ratings from independently inspected public landing-page evidence and image-backed result blocks. After an explicit in-browser review confirmation, the extension can fill custom Needs Met and Page Quality sliders and per-result comments, then independently verify their values. **It never acquires or submits live tasks.**

Start `start-live-bridge.ps1`, load the unpacked local `extension/` in Work Chrome, acquire a task yourself, and use `python -m agent.live_controller status` and `python -m agent.live_controller evaluate --task-id ID --wait`. Inaccessible pages must receive actual verified evidence before proceeding. Full setup and remaining limitations: [Phase 7 Live Execution](docs/LIVE_EXECUTION.md).

## Live RaterHub preflight (experimental, read-only)

**Preferred on Windows:** open your already signed-in Chrome **Work** profile, acquire a task yourself, and run `inspect-work-chrome.ps1` or the **RaterAgent Live Inspector** desktop shortcut. This reads the current task source into ignored `private_guidelines/` files and builds a private exact-selector map for left/right result cards, custom EWOK sliders, comments, and duplicate confirmation. It does **not** acquire, fill, or submit anything. Unlike a separate Playwright-controlled Chromium browser, it does not require another Google sign-in.

The older `inspect-live.ps1` is an optional isolated-browser prototype and may be blocked by Google's sign-in security. The operator may generate a **local Ollama review draft** from independently inspected per-result evidence via `python -m agent.live_review`. See [Live Integration](docs/LIVE_INTEGRATION.md).

Real site control mapping, evidence-rich evaluation benchmarks, external submission verification, and actual Workpuls integration remain **unverified and unavailable**. Do not misrepresent this prototype as a production live-bot.

## Private Google Docs guideline reference

On the development laptop, an operator-supplied Google Doc can be stored as an untracked local text snapshot in `private_guidelines/vima_reference.txt`. If the file exists, the dashboard automatically selects that local source. **The content is excluded from Git and must not be redistributed without permission.** It is a snapshot and does not automatically stay synchronized with edits to the original Google Doc.

The scoring engine supports the guide's Needs Met bands (FailsM, SM, MM, HM, FullyM) and Page Quality bands (Lowest, Low, Medium, High, Highest) as numeric 1–5, including half-step values. The synthetic demo always displays both sliders; real task layouts may omit PQ and require an adapter that respects the actual controls. The local engine reads relevant rubric passages rather than blindly assuming the source URL is publicly accessible.

The sample benchmark labels were written for a **different, simplified rubric** and must not be treated as an accuracy score for the private document. Use independent expert-reviewed cases before drawing quality conclusions.

## Supported guideline sources

The guideline loader accepts explicit text/HTML URLs and readable PDF URLs, as well as existing local text/PDF documents. Long guides are split and retrieved using simple keyword matching; not all sections fit in a small model context. Scanned image-only PDFs, protected websites, and rich browser-dependent documentation need additional adapters. The model is given user preferences in addition to guidelines, with instruction to prioritize the guidelines.

Example test PDF: [Synthetic guidelines](docs/example_guidelines.pdf). The repository includes no proprietary or employer instruction documents.

## Demonstrated behaviors

- Acquire a task and verify navigation to its ready screen.
- Recover a task claim after a simulated stuck acquisition.
- Open the landing page in a new isolated browser tab and inspect its text.
- Produce ratings with local Ollama and verify quoted source evidence.
- Set range sliders and enter evidence-based comments.
- Repair a known validation error without blindly double-submitting.
- Confirm submission against the task identifier.
- Store active claims, completed tasks and journal records in SQLite.
- Continue to the next task; stop the simulated timer when the queue is empty.
- Optionally check the empty queue every 10 minutes and resume when tasks appear.
- Accept a graceful Stop command from the dashboard.
- Keep track of child process state and reconcile the simulated timer after exit.

## Verification and reproducibility

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe docs\acceptance.py
```

The browser acceptance exercise automatically tests two sample tasks and twenty additional deterministic synthetic cases. It also saves dashboard screenshots. GitHub Actions runs unit tests and a separate headless browser acceptance job.

The **20/20 fixture rating agreement** only proves that predetermined reference labels were entered consistently. It is **not** an AI accuracy score. AI-only benchmark runs are reported separately and may have much lower agreement; expert review of the task, rubric, and comments is needed before using decisions in consequential settings.

## Docker

```powershell
docker compose up --build
```

The Compose service binds port 8000 to **127.0.0.1** and stores SQLite state in `./data`. Docker serves the synthetic website and read-only/operator dashboard, but deliberately does **not** enable dashboard-spawned browser workers. For full end-to-end dashboard control, use the local Windows launcher above. For a browser worker against Docker, run the Python agent and Ollama on the Windows host.

## Architecture

See [Architecture](docs/ARCHITECTURE.md) and [Acceptance checklist](docs/ACCEPTANCE.md).

## Limitations and safe extension points

This is an operational **local evaluation lab**, not a universal agent capable of working on arbitrary websites. Actual third-party integration would require a site-specific adapter, authentication, authorization, testing against real UI elements, accurate policy handling, and thorough quality benchmarks. Real Workpuls synchronization and production rating submissions have **not** been implemented. The local demo does not bypass logins, hide AI use, or claim human work.

No project operator can guarantee arbitrary guideline compliance or perfect decisions. The agent fails closed on malformed output and ambiguous submissions.

## License

MIT. The public benchmark tasks and guidelines are synthetic.
