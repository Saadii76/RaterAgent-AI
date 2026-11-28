# Benchmark observations

These are synthetic, hand-written evaluation tasks, not official ratings or a blinded expert benchmark. Do not interpret agreement as an estimate of accuracy on third-party platforms.

## Browser / workflow acceptance

- Initial 2-case fixture demo: both submissions confirmed.
- Expanded 20-case fixture demo: 20/20 successfully submitted from the operator dashboard, no remaining tasks, simulated timer Off.
- Deliberately stuck task acquisition: reconciled active claim and continued.
- Deliberately rejected first submission: repaired and confirmed.
- Empty queue monitoring followed by Stop: exited with code 0 and timer Off.
- SQLite state was verified across a server restart.
- Docker synthetic website/dashboard responded with HTTP 200.
- PDF loader parsed the bundled synthetic `example_guidelines.pdf`.

## Local AI sample

Model: `qwen3.5:4b` through Ollama, running locally on Windows with approximately 16 GB of RAM.

Five benchmark cases were evaluated autonomously:

| Measure | Exact matches | Fraction |
| --- | ---: | ---: |
| Needs Met | 4 / 5 | 80% |
| Page Quality | 2 / 5 | 40% |
| Both ratings simultaneously | 2 / 5 | 40% |

**Interpretation:** These initial results demonstrate the local model works end to end but do not establish reliable expert-equivalent ratings. The labels are provisional and sample size is small. Some other validation failures were observed during development and were addressed with bounded retries and grounded-evidence checks. A much larger independently labeled test set is needed for production quality claims.

## Distinguishing reliability from correctness

The deterministic `fixture` evaluator literally uses the benchmark reference labels, so 20/20 rating agreement in that mode is expected; it measures UI automation only. The `ollama` evaluator produces ratings from guidelines and evidence and may disagree. The agent does not silently replace AI ratings with the reference labels.

## Live usage boundaries

The release is intended for an **owned local synthetic environment**. Third-party production tasks and real time-tracking systems are not integrated. Operator authorization, source rights, privacy compliance, and additional quality evaluation would be required before attempting a live external adapter.
