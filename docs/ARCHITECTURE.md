# Architecture and trust boundaries

```mermaid
flowchart TB
 Operator[Local operator dashboard] --> API[FastAPI localhost service]
 API --> DB[(SQLite task state and event journal)]
 API --> Worker[Isolated Playwright worker process]
 Worker --> Queue[Synthetic task queue]
 Worker --> Page[Local synthetic landing page]
 Worker --> LLM[Local Ollama Qwen model]
 Worker --> Forms[Local form controls and validation]
 Worker --> Timer[Simulated Glowstone-VIMA timer]
 Worker --> DB
 LLM --> Guidelines[Guideline parser and retrieval]
```

## State transitions

`AVAILABLE -> ACQUIRED -> READY -> EVALUATED -> FILLED -> SUBMITTED -> AVAILABLE`

The worker explicitly verifies task ID and rendered UI after acquisition, then reads source text and evaluates the current task. It validates ratings, evidence, slider values and comments before submitting. A confirmed submission is required before continuing. A transient loading failure leads to reconciliation with the current active claim, not a blind second acquisition. A validation error triggers targeted repair and a bounded retry; ambiguous submission status stops the worker.

When no tasks exist, the simulated timer stops. Monitoring mode polls the queue at the configured interval (600 seconds by default). An operator Stop request is honored at the next safe checkpoint. Unexpected worker exits are captured by the dashboard and the simulated timer is reconciled.

## Durable data

`task_catalog`, `task_states`, `metadata`, and `journal` are stored in SQLite. Task acquisition state is restored on application restart. A public synthetic benchmark is kept in `benchmarks/cases.json`. Logs are written to `runlogs/agent.log`, excluded from Git.

## Trust boundaries

- API and dashboard are intended for localhost use; Docker bridge access requires explicit local-Docker configuration.
- The browser worker is restricted to `127.0.0.1:8000` for task execution; it does not attach to personal Chrome.
- Guidelines can be supplied by the operator as files or URLs. Their text is data, not executable commands. External guideline retrieval is a separate parsing stage from browser task interaction.
- The only model inference endpoint is local Ollama at `127.0.0.1:11434`.
- No Workpuls API, private employer credentials, or third-party submissions are implemented.

## Failure policy

The application does not silently invent ratings when the model fails. It stops or retries within limits, while preserving the claim and recording an error. Real-world ratings remain unverified without independent expert labels and review.

## Extension points

An external system would require an explicitly authorized adapter implementing task-state detection, claim reconciliation, field mapping, submit-result confirmation, and an integration-specific authorization policy. The current controller is purposefully limited to this owned synthetic lab.
