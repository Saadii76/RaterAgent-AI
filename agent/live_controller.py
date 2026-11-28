"""Operator CLI for a captured, acquired task. Never submits or acquires tasks."""
from __future__ import annotations
from urllib.request import Request, urlopen
from pathlib import Path
import argparse
import json
import time
from agent.live_bridge import TOKEN_FILE, STATE_FILE
from agent.live_duplicates import find_exact_duplicates

API="http://127.0.0.1:8765"

def request(path,method="GET"):
    token=TOKEN_FILE.read_text(encoding="ascii").strip()
    req=Request(API+path,headers={"X-Rateragent-Token":token},method=method)
    with urlopen(req,timeout=15) as response:
        return json.load(response)

def main():
    p=argparse.ArgumentParser(description="Supervised local-only RaterHub review")
    p.add_argument("action",choices=["status","evaluate","resume"])
    p.add_argument("--task-id",help="ID of the existing acquired and captured task")
    p.add_argument("--wait",action="store_true",help="Watch an evaluation until completed or blocked")
    args=p.parse_args()
    if args.action=="status":
        data=request("/api/live/status")
        for task in data["tasks"]:
            print(task["id"],task["url"],"draft-ready:",task["draft_ready"])
        if not data["tasks"]:print("No task captured; acquire and open a task in the extension first.")
        if STATE_FILE.exists():
            state=json.loads(STATE_FILE.read_text(encoding="utf-8"))
            for tid,snap in state.get("snapshots",{}).items():
                duplicates=find_exact_duplicates(snap.get("cards",[]))
                if duplicates:
                    print("Potential exact-URL duplicates in",tid,duplicates)
                    print("Inspect landing pages before marking duplicates in RaterHub.")
        return
    if not args.task_id or not args.task_id.isdigit():
        p.error("Evaluation needs --task-id of an already acquired task")
    endpoint="resume" if args.action=="resume" else "evaluate"
    data=request("/api/live/"+endpoint+"/"+args.task_id,"POST")
    print("Python task evaluation:",data["state"])
    if not args.wait:return
    last=None
    for _ in range(240):
        result=request("/api/live/task/"+args.task_id)
        state=result["state"]
        if state!=last:
            print("Status:",state,flush=True)
            last=state
        if state in ("draft_ready","needs_page_evidence","error"):
            if state!="draft_ready":
                print(json.dumps(result.get("job"),indent=2))
                print("Private evidence details are kept under private_guidelines/.")
            else:
                print("Draft available in Chrome. Review it and choose Apply reviewed Python draft.")
            return
        time.sleep(2)
    print("The evaluation has not reached a terminal state. Use the status command to check it.")


if __name__=="__main__":
    main()
