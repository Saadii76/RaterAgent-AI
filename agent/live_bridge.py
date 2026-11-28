"""Local-only supervised bridge between signed-in Chrome and Python/Ollama.

No web credentials or Chrome cookies are accessed. Only a dedicated extension
holding a randomly generated private token can send a snapshot or request a draft.
The bridge never clicks Acquire, Submit, or Submit and Stop Rating.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from threading import RLock, Thread
from urllib.parse import urlparse, parse_qs
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel
import hmac
import json
import os
import re
import secrets

from agent.live_adapter import validate_review, allowed_url

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "private_guidelines"
TOKEN_FILE = PRIVATE / "live_bridge_token.txt"
STATE_FILE = PRIVATE / "live_bridge_state.json"
EXTENSION_CONFIG = ROOT / "extension" / "config.js"
LOCK = RLock()
app = FastAPI(title="RaterAgent AI — local supervised live bridge")
snapshots: dict[str,dict] = {}
drafts: dict[str,dict] = {}
events: list[dict] = []
jobs: dict[str,dict] = {}


def create_token():
    PRIVATE.mkdir(parents=True, exist_ok=True)
    if TOKEN_FILE.exists():
        token=TOKEN_FILE.read_text(encoding="ascii").strip()
        if len(token)<40:raise RuntimeError("Invalid local bridge token")
    else:
        token=secrets.token_urlsafe(48)
        TOKEN_FILE.write_text(token,encoding="ascii")
    EXTENSION_CONFIG.parent.mkdir(parents=True,exist_ok=True)
    EXTENSION_CONFIG.write_text("const RATERAGENT_LOCAL_TOKEN = "+json.dumps(token)+";\n",
                                encoding="utf-8")
    return token


def verify_token(token: str | None):
    expected=create_token()
    if not token or not hmac.compare_digest(expected,token):
        raise HTTPException(401,"Invalid local extension token")


def safe_task_id(url: str)->str:
    if not allowed_url(url):
        raise ValueError("Not an HTTPS RaterHub URL")
    uri=urlparse(url)
    if uri.path != "/evaluation/rater/task/show":
        raise ValueError("Not an acquired RaterHub task URL")
    ids=parse_qs(uri.query).get("taskIds",[])
    if len(ids)!=1 or not re.fullmatch(r"[0-9]{4,32}",ids[0]):
        raise ValueError("Missing or invalid acquired task id")
    return ids[0]


def now():
    return datetime.now(timezone.utc).isoformat()


def audit(kind, task_id=None, **data):
    with LOCK:
        events.append({"time":now(),"kind":kind,"task_id":task_id,**data})
        del events[:-80]


def validate_snapshot(data:dict)->tuple[str,list[str]]:
    if not isinstance(data,dict):raise ValueError("Snapshot must be object")
    tid=safe_task_id(str(data.get("url","")))
    if len(str(data.get("query","")).strip())<5:raise ValueError("Query not detected")
    cards=data.get("cards")
    if not isinstance(cards,list) or not 1<=len(cards)<=50:
        raise ValueError("Invalid number of result cards")
    blocks=[]
    for card in cards:
        if not isinstance(card,dict):raise ValueError("Malformed result card")
        block=str(card.get("id",""))
        if not re.fullmatch(r"[LR]([1-9]|[1-9][0-9])",block) or block in blocks:
            raise ValueError("Invalid/duplicate result id")
        if not isinstance(card.get("hrefs",[]),list):
            raise ValueError("Result links must be an array")
        blocks.append(block)
    return tid,blocks


def redact_snapshot(snap:dict)->dict:
    # Local model uses private evidence but the UI does not expose captured images.
    return {"url":snap["url"],"query":snap["query"],"blocks":[c["id"] for c in snap["cards"]],
            "card_count":len(snap["cards"]),"captured":snap.get("captured",now())}


def save_private_state():
    PRIVATE.mkdir(parents=True,exist_ok=True)
    STATE_FILE.write_text(json.dumps({"snapshots":snapshots,"drafts":drafts,"events":events[-80:]},
                                     ensure_ascii=False),encoding="utf-8")


def reset_memory():
    with LOCK:
        snapshots.clear();drafts.clear();events.clear();jobs.clear()


@app.get("/health")
def health():
    return {"ok":True,"mode":"supervised","automatic_submission":False}


@app.post("/api/live/snapshot")
async def receive_snapshot(request:Request,x_rateragent_token:str|None=Header(default=None)):
    verify_token(x_rateragent_token)
    data=await request.json()
    try:
        task_id,blocks=validate_snapshot(data)
    except ValueError as exc:
        raise HTTPException(422,str(exc))
    # Captures from non-matching pages are rejected even with a valid token.
    with LOCK:
        previous=snapshots.get(task_id)
        if previous and previous["url"]!=data["url"]:
            raise HTTPException(409,"Task URL unexpectedly changed")
        if not previous:
            data["captured"]=now()
            snapshots[task_id]=data
            audit("snapshot_received",task_id,blocks=blocks)
            save_private_state()
    return {"ok":True,"task_id":task_id,"state":"captured"}


@app.get("/api/live/task/{task_id}")
def task_state(task_id:str,x_rateragent_token:str|None=Header(default=None)):
    verify_token(x_rateragent_token)
    with LOCK:
        snap=snapshots.get(task_id)
        if not snap:raise HTTPException(404,"Unknown task")
        draft=drafts.get(task_id)
        return {"task":redact_snapshot(snap),
                "state":"draft_ready" if draft else jobs.get(task_id,{}).get("state","captured"),
                "job":jobs.get(task_id),
                "calibration_dirty":(PRIVATE/f"calibration_dirty_{task_id}.txt").exists(),
                "draft":draft if draft else None}


@app.get("/api/live/review/{task_id}")
def review_draft(task_id:str,x_rateragent_token:str|None=Header(default=None)):
    verify_token(x_rateragent_token)
    with LOCK:
        if task_id not in drafts:raise HTTPException(404,"No complete verified draft")
        return drafts[task_id]


def install_draft(task_id:str,ratings:dict,*,approved_by_operator:bool=False)->dict:
    with LOCK:
        snap=snapshots.get(task_id)
        if not snap:raise ValueError("No observed live task")
        validate_review(ratings,[c["id"] for c in snap["cards"]])
        # The draft is pending operator review even if generated automatically.
        data={"task_id":task_id,"task_url":snap["url"],"created":now(),
              "approval_required":True,"submitted":False,"ratings":ratings}
        drafts[task_id]=data
        audit("draft_prepared",task_id,count=len(ratings))
        save_private_state()
        return data


def draft_from_evidence(task_id:str,evidence:dict,evaluator=None)->dict:
    """Run the *Python* Ollama evaluator, never fabricated ratings, for each block."""
    from agent.evaluator import evaluate
    from agent.guidelines import load_guidelines
    evaluator=evaluator or evaluate
    with LOCK:
        snap=snapshots.get(task_id)
        if not snap:raise ValueError("No live task snapshot")
        if evidence.get("task_id")!=task_id:
            raise ValueError("Evidence belongs to another task")
        cards=snap["cards"]
        by_id={c.get("id"):c for c in evidence.get("results",[])}
        if set(by_id)!={c["id"] for c in cards}:
            raise ValueError("Missing or additional landing-page evidence")
    guidelines=load_guidelines(str(PRIVATE/"vima_reference.txt"))
    ratings={}
    for card in cards:
        eid=card["id"]
        item=by_id[eid]
        page=item.get("page","")
        result=item.get("result","")
        if not item.get("page_reviewed") or len(page.strip())<30 or len(result.strip())<20:
            raise ValueError(f"{eid}: landing-page/visible-result evidence insufficient")
        task={"query":snap["query"],"result":result,"page":page}
        needs,quality,comment=evaluator(task,guidelines,"", "qwen3.5:4b")
        if item.get("has_quality_control",True) is False:quality=None
        ratings[eid]={"needs":needs,"quality":quality,"comment":comment}
        audit("result_evaluated",task_id,block=eid)
    return install_draft(task_id,ratings)


@app.post("/api/live/import-evidence/{task_id}")
async def import_evidence(task_id:str,request:Request,
                          x_rateragent_token:str|None=Header(default=None)):
    verify_token(x_rateragent_token)
    body=await request.json()
    try:
        draft=draft_from_evidence(task_id,body)
    except (ValueError,FileNotFoundError,KeyError) as exc:
        raise HTTPException(422,str(exc))
    return {"ready":True,"task_id":draft["task_id"],"count":len(draft["ratings"])}


def evaluate_in_worker(task_id, *, resume=False):
    from agent.live_evidence import build_evidence, save_evidence
    try:
        path=PRIVATE/f"live_evidence_{task_id}.json"
        if resume:
            with LOCK:
                jobs[task_id]={"state":"evaluating_with_ollama","started":now(),"error":None}
            evidence=json.loads(path.read_text(encoding="utf-8"))
            with LOCK:
                blocks={c["id"] for c in snapshots[task_id]["cards"]}
            seen={c.get("id") for c in evidence.get("results",[])}
            if seen!=blocks or any(
                len(str(c.get("result","")).strip())<20 or
                len(str(c.get("page","")).strip())<30 or
                not c.get("page_reviewed",False)
                for c in evidence.get("results",[])):
                raise ValueError("Incomplete reviewed evidence; cannot resume")
        else:
            with LOCK:
                snap=snapshots[task_id]
                jobs[task_id]={"state":"reading_landing_pages","started":now(),"error":None}
            evidence=build_evidence(snap)
            save_evidence(evidence,path)
            if evidence["missing"]:
                with LOCK:
                    jobs[task_id]={"state":"needs_page_evidence",
                                   "error":"Some public result/landing pages could not be read",
                                   "missing":evidence["missing"]}
                    audit("evidence_incomplete",task_id,missing=list(evidence["missing"]))
                    save_private_state()
                return
            with LOCK:
                jobs[task_id]={"state":"evaluating_with_ollama","started":now(),"error":None}
        draft_from_evidence(task_id,evidence)
        with LOCK:
            jobs[task_id]={"state":"draft_ready","error":None}
    except Exception as exc:
        with LOCK:
            jobs[task_id]={"state":"error","error":str(exc)[:500]}
            audit("evaluation_failed",task_id,error=type(exc).__name__)
            save_private_state()


@app.post("/api/live/evaluate/{task_id}")
def trigger_evaluation(task_id:str,x_rateragent_token:str|None=Header(default=None)):
    verify_token(x_rateragent_token)
    with LOCK:
        if task_id not in snapshots:raise HTTPException(404,"No captured task")
        if task_id in drafts:return {"state":"draft_ready","task_id":task_id}
        state=jobs.get(task_id,{}).get("state")
        if state in ("reading_landing_pages","evaluating_with_ollama"):
            return {"state":state,"task_id":task_id}
        jobs[task_id]={"state":"queued","error":None}
    Thread(target=evaluate_in_worker,args=(task_id,),daemon=True).start()
    return {"state":"queued","task_id":task_id}


@app.post("/api/live/resume/{task_id}")
def resume_from_reviewed_evidence(task_id:str,x_rateragent_token:str|None=Header(default=None)):
    verify_token(x_rateragent_token)
    with LOCK:
        if task_id not in snapshots:raise HTTPException(404,"No captured task")
        if task_id in drafts:return {"state":"draft_ready","task_id":task_id}
        if jobs.get(task_id,{}).get("state") in ("reading_landing_pages","evaluating_with_ollama"):
            raise HTTPException(409,"Evaluation is already running")
        jobs[task_id]={"state":"queued","error":None}
    Thread(target=evaluate_in_worker,args=(task_id,),kwargs={"resume":True},daemon=True).start()
    return {"state":"queued","task_id":task_id}


@app.post("/api/live/fill-result/{task_id}")
async def fill_result(task_id:str,request:Request,
                      x_rateragent_token:str|None=Header(default=None)):
    verify_token(x_rateragent_token)
    body=await request.json()
    with LOCK:
        if task_id not in drafts:raise HTTPException(404,"Draft missing")
        if body.get("task_url")!=drafts[task_id]["task_url"]:
            raise HTTPException(409,"Task changed")
        audit("browser_fill_result",task_id,success=body.get("ok")==True,
              details=str(body.get("details",""))[:300])
    return {"acknowledged":True}


@app.get("/api/live/status")
def local_status(x_rateragent_token:str|None=Header(default=None)):
    verify_token(x_rateragent_token)
    with LOCK:
        return {"tasks":[{"id":id,**redact_snapshot(snap),
                          "draft_ready":id in drafts} for id,snap in snapshots.items()],
                "events":events[-30:],"automatic_submission":False}


if __name__=="__main__":
    import argparse
    import uvicorn
    parser=argparse.ArgumentParser()
    parser.add_argument("--init",action="store_true")
    args=parser.parse_args()
    create_token()
    if args.init:
        print("Created private extension config; token never printed.")
    else:
        uvicorn.run(app,host="127.0.0.1",port=8765,log_level="info")
