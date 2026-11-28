# Operator acceptance checklist

All steps run on the local synthetic lab and do not access third-party work systems.

## Preconditions
- Local Python virtual environment and Playwright Chromium installed.
- Ollama installed with `qwen3.5:4b`, for local-AI mode.
- Dashboard opened at `http://127.0.0.1:8000/dashboard`.
- Browser worker start enabled only on the local host.

## Interactive checks
- [ ] Open the dashboard and confirm it reports the current task count and stopped state.
- [ ] Load 20 benchmark tasks and verify 20 remaining.
- [ ] Select deterministic fixture mode, uncheck monitoring, and press Start.
- [ ] Confirm 20 tasks submitted, 0 remaining, timer Off, and no JavaScript errors.
- [ ] Load benchmark again; select Ollama and start with monitoring disabled.
- [ ] Verify observed ratings/comments refer to the query and inspected landing page; record disagreements rather than assuming correctness.
- [ ] Enable monitoring with interval 600 seconds; confirm the timer is Off when the queue is empty.
- [ ] Press Stop safely and verify the worker exits.
- [ ] For fault testing, reset the demo and call `POST /simulate/stuck-once` or `POST /simulate/validation-once`, then verify recovery.
- [ ] Restart the web server after a completed task and confirm SQLite persisted its status.
- [ ] Check `runlogs/agent.log` and dashboard execution journal for errors.
- [ ] Run `python -m pytest -q` and `python docs/acceptance.py`.
- [ ] If using Docker, run `docker compose up --build` and confirm HTTP 200 from the local demo.

## Release criteria

The local synthetic lab is ready for user acceptance when unit tests, browser acceptance, and Docker read-only services pass. This is **not** a production readiness approval for arbitrary external websites, nor a claim of human-equivalent rating quality.

## Known limitations

- Synthetic hand-written reference labels are not independently expert-reviewed.
- Text-based PDF extraction works; scanned/image-only PDFs need OCR or vision ingestion.
- Large guideline retrieval may omit sections due local-model context limits.
- Model inference can be slow, or fail, on CPU-bound laptops.
- No real Workpuls integration or external rating-service adapter.
- Stopping while local inference is in progress waits for a safe checkpoint rather than killing it immediately.
