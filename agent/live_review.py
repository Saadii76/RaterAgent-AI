"""Private supervised review drafting from evidence supplied by a live-page inspector.

Input requires a per-result query, result description, and independently inspected
landing page text. No snapshots or private guidelines are committed to GitHub.
"""
from __future__ import annotations
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import argparse
import json

from agent.evaluator import evaluate
from agent.guidelines import load_guidelines
from agent.live_adapter import validate_review

ROOT = Path(__file__).resolve().parents[1]


def validate_evidence(payload: dict):
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object")
    results = payload.get("results")
    query = payload.get("query")
    if not isinstance(query, str) or len(query.strip()) < 3:
        raise ValueError("Query is required")
    if not isinstance(results, list) or not results or len(results) > 50:
        raise ValueError("Expected 1 to 50 results")
    ids = []
    for index, item in enumerate(results):
        if not isinstance(item, dict):
            raise ValueError(f"Result {index} must be an object")
        block = item.get("id", "")
        if not isinstance(block, str) or not block or block in ids:
            raise ValueError(f"Invalid or duplicate block ID: {block}")
        ids.append(block)
        for key in ("result", "page"):
            value = item.get(key)
            if not isinstance(value, str) or len(value.strip()) < 20:
                raise ValueError(f"{block}: actual {key} evidence is missing or too short")
        if not item.get("page_reviewed", False):
            raise ValueError(f"{block}: landing page not confirmed reviewed")
    return results


def draft(payload: dict, guidelines: str, model="qwen3.5:4b"):
    results = validate_evidence(payload)
    output = {}
    for item in results:
        task = {"query": payload["query"], "result": item["result"], "page": item["page"]}
        needs, quality, comment = evaluate(task, guidelines, payload.get("instructions", ""), model)
        # PQ absent on some task types; no PQ rating is inserted into those forms.
        if not item.get("has_quality_control", True):
            quality = None
        output[item["id"]] = {"needs": needs, "quality": quality, "comment": comment,
                              "requires_human_review": True, "page_reviewed": True}
        print(f"Drafted {item['id']}: NM={needs} PQ={quality}", flush=True)
    validate_review(output, [item["id"] for item in results])
    return {"created": datetime.now(timezone.utc).isoformat(), "source": "local Ollama review draft",
            "task_url": payload.get("task_url", ""), "query": payload["query"],
            "submission_approved": False, "ratings": output}


def render_review(data: dict):
    entries = []
    for key, row in data["ratings"].items():
        label = "Not applicable" if row["quality"] is None else str(row["quality"])
        entries.append(f"<section><h2>{escape(str(key))}</h2><p>Needs Met: <strong>{escape(str(row['needs']))}</strong></p>"
                       f"<p>Page Quality: <strong>{escape(label)}</strong></p><blockquote>{escape(row['comment'])}</blockquote>"
                       "<p class='warn'>Review required — not submitted</p></section>")
    return ("""<!DOCTYPE html><html><meta charset="utf-8"><title>RaterAgent — Live Review Draft</title>
<style>body{font:16px system-ui;max-width:900px;margin:40px auto;color:#17202b}
section{border:1px solid #bbb;border-radius:8px;padding:18px;margin:12px 0}
.warn{color:#a33;font-weight:bold}blockquote{border-left:3px solid #555;padding-left:12px}</style>
<h1>Private task-review draft</h1><p>Not submitted. Human verification required.</p>"""
            + f"<p>Query: {escape(data['query'])}</p>" + "\n".join(entries) + "</html>")


def main():
    parser=argparse.ArgumentParser(description="Local AI draft from manually inspected evidence; never submits")
    parser.add_argument("input",help="JSON with query and results[{id,result,page,page_reviewed}]")
    parser.add_argument("--guidelines", default="private_guidelines/vima_reference.txt")
    parser.add_argument("--model", default="qwen3.5:4b")
    opts=parser.parse_args()
    source=Path(opts.input)
    payload=json.loads(source.read_text(encoding="utf-8"))
    guide=load_guidelines(opts.guidelines)
    review=draft(payload,guide,opts.model)
    target=ROOT/"private_guidelines"/"live_review.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(review,indent=2,ensure_ascii=False),encoding="utf-8")
    html=target.with_suffix(".html")
    html.write_text(render_review(review),encoding="utf-8")
    print(f"PRIVATE DRAFT: {html} — not submitted")

if __name__=="__main__":
    main()
