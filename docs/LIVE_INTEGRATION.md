# Phase 6 — supervised live integration (experimental)

**Status:** the public repository includes a conservative RaterHub inspector and offline local-AI review draft. The existing synthetic runner remains fully operational. The real-world browser adapter is **not** yet a fully integrated autonomous task agent.

## Preferred route — existing signed-in Chrome Work profile

**Google can block authentication in Playwright-controlled Chromium.** Do not disable Google account protections or transfer cookies.

For a task that you have already acquired in your regular Chrome Work profile, run `inspect-work-chrome.ps1` from the repository. This tool focuses the existing window titled **Rater Hub Task**, verifies the signed-in task URL, opens Chrome's read-only **View Source** tab, exports the page markup to `private_guidelines/raterhub_live_source.html`, then runs `agent.raterhub_source` to generate `private_guidelines/raterhub_field_map_private.json`. It returns to the task tab without filling ratings or submitting. This avoids a new sign-in.

**Verified on one real live task:** the mapping identifies 10 result blocks (L1–L5 and R1–R5), 20 custom EWOK sliders with hidden value inputs, all 10 comments and their show/hide links, the duplicates confirmation, and task-specific query classification controls.

**Limitations:** the markup is a static source export; live JavaScript-generated Submit/Submit and Stop Rating/Cancel controls cannot be validated from this source alone. The current live adapter supports native range inputs, but the **real EWOK slider is custom**. Do not run live form filling until custom-slider interaction and rendered selectors are validated. The separate-browser inspector below remains an optional mock/preflight route, not a workaround for blocked login.

## User test: inspect without modifying a task

1. Make sure the agent is not running in the synthetic dashboard.
2. On the Windows laptop, run `inspect-live.ps1` (or its dedicated shortcut).
3. In the newly opened isolated Chromium profile, sign in to RaterHub manually. Credentials and cookies are not transferred from Chrome.
4. Open a task yourself. In the PowerShell window press Enter to inspect.
5. The inspector saves a private `live_snapshot.json` and `live_snapshot.png` under `private_guidelines/`.
6. Check warnings and control metadata. The browser does **not** acquire, fill, or submit a task.

The inspector fails closed on non-HTTPS RaterHub URLs, unrecognized control labels, and missing or ambiguous result IDs. It does not bypass authentication or read the Chrome user's login. It cannot reliably assess image-based or JS-embedded result cards without a purpose-built adapter.

## Offline draft from inspected evidence

For accurate review, the operator or a future site-specific extractor must provide independently inspected landing-page evidence for every result block. Example **schema** (substitute your own text; not a real task):

```json
{
  "query": "how to clean wool trousers",
  "task_url": "https://www.raterhub.com/evaluation/rater/task/show",
  "results": [
    {
      "id": "L1",
      "result": "Search result text with the title and visible excerpt.",
      "page": "Actual inspected landing-page content with substantive details.",
      "page_reviewed": true,
      "has_quality_control": true
    }
  ]
}
```

Save it to a **private** JSON file under `private_guidelines/`. Use:

```powershell
.\.venv\Scripts\python.exe -m agent.live_review private_guidelines\evidence.json --guidelines private_guidelines\vima_reference.txt
```

The local Ollama model drafts Needs Met, Page Quality when applicable, and a comment for each result. The resulting `private_guidelines\live_review.html` and JSON are **not submitted** and are excluded from GitHub. Every proposed rating requires human review. The sample benchmarking labels from the synthetic rubric are not suitable for validating actual guideline quality.

## Submission control semantics

- **Submit**: finish the current task and continue rating when another task is available.
- **Submit and Stop Rating**: finish the current task and stop rating.
- **Cancel**: cancel the current task action.

The `agent.live_adapter` module deliberately distinguishes the button names using exact matching. It contains a gated single-task form-fill and submit helper requiring a fresh task-specific approval phrase and a verified, unique per-result mapping to actual on-page controls.

An **advanced opt-in invocation** is `python -m agent.live_adapter --review-file private_guidelines/live_review.json --field-map-file private_guidelines/field_map.json`. This is disabled unless both private files are provided. The operator must manually type a separate approval for filling and (optionally) submitting. **No audited mapping for the real RaterHub page has been created or verified**, so this functionality is only proven against simulated HTML, and the current site will fail closed until a valid mapping is prepared. The helper records the first submission attempt before clicking, refuses a second attempt in that task tab, and does not claim to verify the server-side post-submit outcome. **There is no production submission loop.**

## Remaining work requiring real, authorized live testing

- Identify and test resilient selectors for *every* task type, image block, rating slider, flag, comments, and duplicate-check control.
- Verify actual landing pages (including long-scroll pages), query intent, image prominence, and Page Quality independently.
- Create independently reviewed reference labels to quantify rating quality.
- Design safe acquisition reconciliation and a post-submit state machine that handles both continuation and no-availability states, with human approval.
- Integrate Workpuls only through approved, documented means; the current timer is **simulated**.
- Load test across real site version changes and authentication expiry without auto-submitting or creating time-tracking records.
- Confirm site authorization and the current AI use policy before enabling any external automated task execution.

## Privacy and security

Do not commit real task data, private guideline documents, cookies, login information, screenshot captures, or client records. They are excluded through `.gitignore`. The inspector never modifies the current Chrome tabs. The standalone live browser is independent from the local synthetic browser.

Use `python -m pytest -q` for unit tests and mocked browser-action tests. No automated tests touch an actual live RaterHub account.
