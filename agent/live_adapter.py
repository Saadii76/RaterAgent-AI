"""Conservative RaterHub live-page inspection primitives.

No account passwords are stored. A separate dedicated browser profile is used.
No automatic acquisition or submission is performed by this adapter.
The snapshot is intentionally bounded and cannot execute instructions found on the page.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from urllib.parse import urlparse
import asyncio
import json
import re
from weakref import WeakKeyDictionary

HOSTS = frozenset(("raterhub.com", "www.raterhub.com"))
SUBMIT = "Submit"
SUBMIT_STOP = "Submit and Stop Rating"
CANCEL = "Cancel"
ACQUIRE = "Acquire if available"
BLOCKED_ACTIONS = {SUBMIT_STOP, CANCEL}
MAX_TEXT = 12000
MAX_BLOCKS = 50
# Remember attempts in this inspector process; no blind retry on ambiguous response.
_submission_attempts = WeakKeyDictionary()


def allowed_url(url: str) -> bool:
    try:
        u = urlparse(url)
        return u.scheme == "https" and (u.hostname or "").lower() in HOSTS
    except ValueError:
        return False


def normalize(value: str) -> str:
    return " ".join((value or "").split())


def action_from_label(label: str) -> str | None:
    normalized = normalize(label).casefold()
    if normalized == "submit":
        return SUBMIT
    if normalized == "submit and stop rating":
        return SUBMIT_STOP
    if normalized == "cancel":
        return CANCEL
    if normalized == "acquire if available":
        return ACQUIRE
    return None


def exact_action(buttons: list[dict], action: str) -> dict:
    """Fail closed: require exactly one visible, enabled exact-text button."""
    found = [b for b in buttons if action_from_label(b.get("text", "")) == action
             and b.get("visible", False) and b.get("enabled", False)]
    if len(found) != 1:
        raise ValueError(f"Expected exactly one enabled {action!r} control, found {len(found)}")
    return found[0]


def page_state(buttons: list[dict], body_text: str) -> str:
    """Read-only state classification. Never infer availability from a stale label."""
    visible = [action_from_label(b.get("text", "")) for b in buttons
               if b.get("visible", False) and b.get("enabled", False)]
    if SUBMIT in visible or SUBMIT_STOP in visible:
        return "task"
    text = normalize(body_text).casefold()
    unavailable = (
        "no tasks available", "no task available",
        "no tasks are currently available",
        "there are no tasks available",
    )
    if any(phrase in text for phrase in unavailable):
        return "empty"
    if ACQUIRE in visible:
        return "available"
    return "unknown"


async def observe_acquisition_transition(page, original_url: str,
                                         *, timeout_seconds: int = 12) -> str:
    """Observe, but never click Acquire again on a stalled page."""
    for _ in range(max(1, timeout_seconds * 2)):
        if not allowed_url(page.url):
            raise RuntimeError("Unexpected navigation outside RaterHub")
        snapshot = await inspect_page(page)
        state = page_state(snapshot.buttons, snapshot.task_text)
        if state in ("task", "empty"):
            return state
        await asyncio.sleep(0.5)
    raise TimeoutError(f"Acquisition did not reach a verified state from {original_url!r}")


def result_ids(text: str) -> list[str]:
    # For screenshots/HTML export, avoid assuming that all task types are SxS.
    matches = re.findall(r"(?<![A-Za-z0-9])([LR])\s*([1-9][0-9]?)(?![A-Za-z0-9])", text or "")
    ids = [f"{side}{number}" for side, number in matches]
    return sorted(set(ids), key=lambda x:(x[0],int(x[1:])))


def validate_review(review: dict, known_blocks: list[str]) -> None:
    if not known_blocks:
        raise ValueError("No result blocks recognized. Review manually.")
    expected = set(known_blocks)
    submitted = set(review)
    if expected != submitted:
        raise ValueError(f"Rating coverage mismatch; missing={sorted(expected-submitted)}, unexpected={sorted(submitted-expected)}")
    for block, rating in review.items():
        if not isinstance(rating, dict):
            raise ValueError(f"{block}: rating must be an object")
        nm = rating.get("needs")
        if type(nm) not in (int, float) or not 1 <= nm <= 5 or (nm*2) % 1:
            raise ValueError(f"{block}: invalid Needs Met")
        pq = rating.get("quality")
        if pq is not None and (type(pq) not in (int, float) or not 1 <= pq <= 5 or (pq*2) % 1):
            raise ValueError(f"{block}: invalid Page Quality")
        comment = rating.get("comment", "")
        if not isinstance(comment, str) or len(comment.strip()) < 25:
            raise ValueError(f"{block}: detailed comment required")


@dataclass(frozen=True)
class Snapshot:
    url: str
    title: str
    task_text: str
    buttons: list[dict]
    block_ids: list[str]
    inputs: list[dict]
    links: list[dict]
    warnings: list[str]

    def as_dict(self) -> dict:
        return asdict(self)


async def inspect_page(page) -> Snapshot:
    if not allowed_url(page.url):
        raise ValueError("Only a signed-in, explicitly selected HTTPS RaterHub tab may be inspected")
    data = await page.evaluate("""() => {
      const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
      const buttonEls = [...document.querySelectorAll('button,input[type="submit"],input[type="button"]')];
      const buttons = buttonEls.map((el,i) => ({
        index:i, text:(el.innerText || el.value || el.getAttribute('aria-label') || '').trim(),
        visible:visible(el), enabled:!el.disabled
      }));
      const inputs=[...document.querySelectorAll('input,textarea,select')].slice(0,250)
        .map((el,i)=>({
          index:i, tag:el.tagName.toLowerCase(), type:el.type || '',
          label:el.getAttribute('aria-label') || el.labels?.[0]?.innerText?.trim() || '',
          required:!!el.required, visible:visible(el)
        }));
      const links=[...document.querySelectorAll('a[href]')].filter(visible).slice(0,200)
        .map((a,i)=>({index:i,title:(a.innerText || a.getAttribute('aria-label') || '').trim().slice(0,180),
                      href:a.href.slice(0,1200)}));
      const body=(document.body?.innerText || '').slice(0, 60000);
      return {title:document.title, buttons, inputs, links, body};
    }""")
    visible_text = data.get("body", "")[:MAX_TEXT]
    blocks = result_ids(data.get("body", ""))[:MAX_BLOCKS]
    warnings = []
    if not blocks:
        warnings.append("No reliably detected result IDs; task type may not be side-by-side")
    if len(data.get("body", "")) > MAX_TEXT:
        warnings.append("Page text truncated; long-page extraction requires per-block inspection")
    if not any(action_from_label(b["text"]) == SUBMIT for b in data.get("buttons", [])):
        warnings.append("Exact Submit button not currently visible")
    return Snapshot(
        url=page.url,
        title=normalize(data.get("title", "")),
        task_text=visible_text,
        buttons=data.get("buttons", []),
        block_ids=blocks,
        inputs=data.get("inputs", []),
        links=data.get("links", []),
        warnings=warnings,
    )


async def fill_review_fields(page, snapshot: Snapshot, review: dict, field_map: dict,
                             *, approval: str) -> None:
    """Opt-in form fill after confirming the live task and every field selector.

    This never presses a submission button. Each selector must match exactly
    one visible, enabled input; if mapping is uncertain, do not continue.
    """
    if approval != f"APPROVE FILL {snapshot.url}":
        raise PermissionError("Fresh task-specific FILL approval required")
    if not allowed_url(page.url) or page.url != snapshot.url:
        raise RuntimeError("Task navigation changed before filling")
    validate_review(review, snapshot.block_ids)
    if set(field_map) != set(snapshot.block_ids):
        raise ValueError("Missing or unexpected field map entries")
    # Preflight all selectors before touching any field; avoid partial edits.
    edits = []
    for block, rating in review.items():
        mapped = field_map[block]
        if not isinstance(mapped, dict):
            raise ValueError(f"{block}: mapping must be an object")
        for field in ("needs", "quality", "comment"):
            expected = rating.get(field)
            selector = mapped.get(field)
            if field == "quality" and expected is None:
                if selector:
                    raise ValueError(f"{block}: Page Quality is not applicable")
                continue
            if not isinstance(selector, str) or not selector.strip():
                raise ValueError(f"{block}: missing {field} selector")
            locator = page.locator(selector)
            if await locator.count() != 1 or not await locator.is_visible() or not await locator.is_enabled():
                raise RuntimeError(f"{block}: ambiguous or unavailable {field} control")
            tag = await locator.evaluate("(el) => el.tagName.toLowerCase()")
            if field == "comment" and tag not in ("textarea","input"):
                raise RuntimeError(f"{block}: not a writable comment control")
            if field != "comment":
                input_type = await locator.get_attribute("type")
                if input_type != "range":
                    raise RuntimeError(f"{block}: rating selector does not target a slider")
            edits.append((locator, field, expected))
    for locator, field, expected in edits:
        await locator.fill(str(expected) if field == "comment" else f"{float(expected):g}")
    await verify_review_fields(page, review, field_map)


async def verify_review_fields(page, review: dict, field_map: dict) -> None:
    """Verify actual on-page values using audited per-result field selectors.

    In particular, default slider positions are NOT treated as deliberate ratings.
    An incomplete/unknown mapping must fail before any live submission.
    """
    if set(review) != set(field_map):
        raise ValueError("All blocks require an explicit field mapping")
    for block, rating in review.items():
        mapped = field_map[block]
        if not isinstance(mapped, dict):
            raise ValueError(f"{block}: invalid field mapping")
        for name in ("needs", "quality", "comment"):
            expected = rating.get(name)
            if expected is None and name == "quality":
                if mapped.get(name):
                    raise ValueError(f"{block}: PQ absent but selector supplied")
                continue
            selector = mapped.get(name)
            if not isinstance(selector, str) or not selector.strip():
                raise ValueError(f"{block}: missing {name} selector")
            locator = page.locator(selector)
            if await locator.count() != 1:
                raise RuntimeError(f"{block}: {name} selector is not unique")
            if not await locator.is_visible() or not await locator.is_enabled():
                raise RuntimeError(f"{block}: {name} control is unavailable")
            value = await locator.input_value()
            if name == "comment":
                if normalize(value) != normalize(expected):
                    raise RuntimeError(f"{block}: comment differs from the approved draft")
            elif abs(float(value) - float(expected)) > 0.00001:
                raise RuntimeError(f"{block}: {name} rating does not match the approved draft")


async def click_approved_submit(page, snapshot: Snapshot, review: dict,
                                *, approval: str, field_map: dict | None = None,
                                mode: str = SUBMIT) -> None:
    """Submit ONLY after an independently verified field map and fresh approval.

    This cannot be used on a live task until its control mapping has been audited.
    There is no automatic acquisition or next-task loop in the live adapter.
    """
    if mode not in (SUBMIT, SUBMIT_STOP):
        raise ValueError("Unsupported submission mode")
    if approval != f"APPROVE {mode} {snapshot.url}":
        raise PermissionError("Explicit task-specific confirmation required")
    if not allowed_url(page.url) or page.url != snapshot.url:
        raise RuntimeError("Current page no longer matches approved task")
    validate_review(review, snapshot.block_ids)
    if field_map is None:
        raise RuntimeError("No audited form field mapping: live submission disabled")
    await verify_review_fields(page, review, field_map)
    exact_action(snapshot.buttons, mode)
    matches = page.get_by_role("button", name=mode, exact=True)
    if await matches.count() != 1 or not await matches.first.is_enabled():
        raise RuntimeError("Submission control changed after approval")
    if page in _submission_attempts:
        raise RuntimeError("Submission already attempted in this task tab; do not retry blindly")
    # Record the attempt before clicking because timeout does not prove failure.
    _submission_attempts[page] = (snapshot.url, mode)
    await matches.first.click()


async def launch_inspector(*, start_url="https://www.raterhub.com/", output=None,
                           review_file=None, field_map_file=None):
    """Launch a separate browser, let the operator log in, then inspect only."""
    if not allowed_url(start_url):
        raise ValueError("start_url must be an HTTPS RaterHub page")
    if bool(review_file) != bool(field_map_file):
        raise ValueError("Review file and audited field-map file must be supplied together")
    from playwright.async_api import async_playwright
    root = Path(__file__).resolve().parents[1]
    profile = root / "private_browser_profile"
    output = Path(output) if output else root / "private_guidelines" / "live_snapshot.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile), headless=False, viewport={"width": 1380, "height": 920})
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(start_url, wait_until="domcontentloaded")
        print("Sign in in this isolated browser if necessary, then navigate to an acquired task.")
        await asyncio.to_thread(input, "Once the acquired RaterHub task is visible, press Enter to INSPECT (never submit): ")
        tabs = [tab for tab in context.pages if allowed_url(tab.url)]
        if not tabs:
            raise RuntimeError("No signed-in RaterHub tab found; no inspection performed")
        page = tabs[-1]
        snap = await inspect_page(page)
        output.write_text(json.dumps(snap.as_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        try:
            capture = output.with_suffix(".png")
            await page.screenshot(path=str(capture), full_page=True, timeout=15000)
            print("Saved private screenshot:", capture)
        except Exception as exc:
            print("Screenshot unavailable:", type(exc).__name__)
        print("Saved private live snapshot:", output)
        print("Detected blocks:", snap.block_ids)
        print("Warnings:", snap.warnings)
        print("Exact actions:", [b["text"] for b in snap.buttons if action_from_label(b["text"])])
        if review_file and field_map_file:
            review_data = json.loads(Path(review_file).read_text(encoding="utf-8"))
            review = review_data.get("ratings", review_data)
            mapping = json.loads(Path(field_map_file).read_text(encoding="utf-8"))
            print("The next operation fills mapped fields but DOES NOT submit.")
            approval = await asyncio.to_thread(input, "Type APPROVE FILL followed by the exact task URL to continue: ")
            await fill_review_fields(page, snap, review, mapping, approval=approval.strip())
            print("All mapped sliders/comments have been verified in the page.")
            print("Review the form visually before approving a submission.")
            proposed = await asyncio.to_thread(input,
                "Type APPROVE Submit <exact task URL> or APPROVE Submit and Stop Rating <exact task URL>, otherwise press Enter to skip: ")
            proposed = proposed.strip()
            if proposed == f"APPROVE {SUBMIT} {snap.url}":
                await click_approved_submit(page, snap, review, approval=proposed, field_map=mapping, mode=SUBMIT)
                print("Submit clicked ONCE. Inspect the resulting page for confirmation.")
            elif proposed == f"APPROVE {SUBMIT_STOP} {snap.url}":
                await click_approved_submit(page, snap, review, approval=proposed, field_map=mapping, mode=SUBMIT_STOP)
                print("Submit and Stop Rating clicked ONCE. Inspect the resulting page for confirmation.")
            elif proposed:
                print("Invalid approval; no submission performed.")
        await asyncio.to_thread(input, "Press Enter to close the isolated inspection browser: ")
        await context.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Read-only live RaterHub preflight in isolated Chromium")
    parser.add_argument("--url", default="https://www.raterhub.com/")
    parser.add_argument("--review-file", default=None, help="Approved private JSON review")
    parser.add_argument("--field-map-file", default=None, help="Audited JSON mapping of real task controls")
    args = parser.parse_args()
    asyncio.run(launch_inspector(start_url=args.url, review_file=args.review_file,
                                 field_map_file=args.field_map_file))
