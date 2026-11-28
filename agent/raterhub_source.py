"""Parse an operator-exported RaterHub HTML page into a private, auditable form map.

No HTTP requests, cookies, credentials, or automation bypass. The exported HTML
is stored locally and never committed. This parser does not click or submit tasks.
"""
from __future__ import annotations

import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re

CARD = re.compile(r"^(left|right)\.result\.(\d+)$")
NM_TICKS = ("N/A", "FailsM", "SM", "MM", "HM", "FullyM")
PQ_TICKS = ("N/A", "Lwst", "Low", "Med", "High", "Hghst")
MAX_SOURCE = 12_000_000


class MapParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards = {}
        self.fields = {}
        self.duplicates = False
        self.task_id = None
        self.user_need_clarity = False
        self.intent_acknowledgement = False

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag == "div" and CARD.match(attrs.get("id", "")):
            name = attrs["id"]
            if name in self.cards:
                raise ValueError(f"Duplicate result-card element: {name}")
            side, idx = CARD.fullmatch(name).groups()
            block = ("L" if side == "left" else "R") + str(int(idx)+1)
            self.cards[name] = {"block": block, "side": side, "index": int(idx)}
        if tag == "input":
            name = attrs.get("name", "")
            if name == "taskIds":
                self.task_id = attrs.get("value")
            if name == "nomoredupes" and attrs.get("type") == "checkbox":
                self.duplicates = True
            if name == "clear_need" and attrs.get("type") == "radio":
                self.user_need_clarity = True
            if name == "acknowledgement" and attrs.get("type") == "checkbox":
                self.intent_acknowledgement = True
            match = re.fullmatch(r"(left|right)\.result\.(\d+)\.(stars|pagequality)", name)
            if match:
                side, idx, kind = match.groups()
                if attrs.get("type") != "hidden":
                    raise ValueError(f"Unexpected slider input type: {name}")
                self.fields[(side, int(idx), kind)] = True
        if tag == "textarea":
            match = re.fullmatch(r"(left|right)\.result\.(\d+)\.comment", attrs.get("name", ""))
            if match:
                side, idx = match.groups()
                self.fields[(side, int(idx), "comment")] = attrs.get("id") or ""


def selector_for(card: dict, kind: str):
    side = card["side"]
    index = card["index"]
    if kind == "needs":
        return {
            "kind": "ewok_custom_slider",
            "container": f"#ewok-buds-validation-slider-{side}-{index}-0",
            "track": ".evl-slider2-slider",
            "thumb": ".evl-slider2-thumb",
            "value": f'input[name="{side}.result.{index}.stars"]',
            "ticks": list(NM_TICKS),
        }
    if kind == "quality":
        return {
            "kind": "ewok_custom_slider",
            "container": f"#ewok-buds-validation-slider-{side}-{index}-1",
            "track": ".evl-slider2-slider",
            "thumb": ".evl-slider2-thumb",
            "value": f'input[name="{side}.result.{index}.pagequality"]',
            "ticks": list(PQ_TICKS),
        }
    raise ValueError(kind)


def parse_exported_source(content: str) -> dict:
    if len(content) > MAX_SOURCE:
        raise ValueError("HTML export is unexpectedly large")
    parser = MapParser()
    parser.feed(content)
    if len(parser.cards) == 0 or len(parser.cards) > 50:
        raise ValueError(f"Unsupported result-card count: {len(parser.cards)}")
    ordered = sorted(parser.cards.values(), key=lambda c: (c["side"],c["index"]))
    mapping = {}
    for card in ordered:
        side, index = card["side"], card["index"]
        if (side,index,"stars") not in parser.fields or (side,index,"comment") not in parser.fields:
            raise ValueError(f"{card['block']}: missing Needs Met or comment field")
        comment_id = parser.fields[(side,index,"comment")]
        expected_comment_id = f"ewok-buds-comment-{side}-{index}"
        if comment_id != expected_comment_id:
            raise ValueError(f"{card['block']}: unexpected comment ID")
        quality = selector_for(card,"quality") if (side,index,"pagequality") in parser.fields else None
        mapping[card["block"]] = {
            "card": f'[id="{side}.result.{index}"]',
            "needs": selector_for(card,"needs"),
            "quality": quality,
            "comment": f"#{comment_id}",
            "comment_open": f'[id="{side}.result.{index}"] .ewok-buds-comment-link',
            "dupes_start": f'[id="{side}.result.{index}"] .ewok-buds-result-edit-dupes-link',
        }
    if not parser.duplicates:
        raise ValueError("No duplicate-confirmation checkbox found")
    return {
        "source_kind": "operator_exported_html",
        "task_id": parser.task_id,
        "task_type": "side_by_side",
        "fields": mapping,
        "no_more_dupes": 'input[name="nomoredupes"]',
        "user_need_clarity": 'input[name="clear_need"]' if parser.user_need_clarity else None,
        "intent_acknowledgement": 'input[name="acknowledgement"]' if parser.intent_acknowledgement else None,
        "submit": None,
        "submit_and_stop": None,
        "cancel": None,
        "warnings": [
            "Custom slider values must be set with actual user-interface interactions; never write hidden inputs.",
            "Submit controls are created by JavaScript; static HTML cannot validate their final selectors.",
            "The parser has NOT verified rendered visibility, required flags, or current values.",
            "Query-clarity and intent-acknowledgement controls may require separate operator ratings.",
            "This form mapping is not automatically accepted by the native-range slider filler.",
        ],
    }


def main():
    p=argparse.ArgumentParser(description="Map RaterHub source HTML from the signed-in Chrome Work tab")
    p.add_argument("source",help="Locally exported HTML source (not the login page)")
    p.add_argument("--output",help="Local private map JSON")
    args=p.parse_args()
    path=Path(args.source)
    data=parse_exported_source(path.read_text(encoding="utf-8"))
    if args.output:
        output=Path(args.output)
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(data,indent=2),encoding="utf-8")
        print("Private map:",output)
    print("Detected result cards:",",".join(data["fields"]))
    print("Custom slider controls:",sum(1 for x in data["fields"].values() for k in ("needs","quality") if x[k]))
    print("Duplicate checkbox:",data["no_more_dupes"])
    print("Unverified:",len(data["warnings"]),"items — not submission-ready")


if __name__=="__main__":
    main()
