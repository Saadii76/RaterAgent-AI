"""Live bridge security, coverage, and end-to-end draft contract."""
from pathlib import Path
import json
import pytest
from fastapi.testclient import TestClient

from agent import live_bridge as bridge

@pytest.fixture
def isolated_bridge(monkeypatch,tmp_path):
    bridge.reset_memory()
    monkeypatch.setattr(bridge,"PRIVATE",tmp_path)
    monkeypatch.setattr(bridge,"TOKEN_FILE",tmp_path/"token.txt")
    monkeypatch.setattr(bridge,"STATE_FILE",tmp_path/"state.json")
    monkeypatch.setattr(bridge,"EXTENSION_CONFIG",tmp_path/"config.js")
    return bridge.create_token()

def test_snapshot_authentication_and_hostname_restriction(isolated_bridge,tmp_path):
    client=TestClient(bridge.app)
    sample={"url":"https://www.raterhub.com/evaluation/rater/task/show?taskIds=12345678",
            "query":"Do I need school registration with an existing schedule?",
            "cards":[{"id":"L1","result_text":"Sample public school policy",
                      "hrefs":[],"image":None}]}
    assert client.post("/api/live/snapshot",json=sample).status_code==401
    headers={"X-Rateragent-Token":isolated_bridge}
    assert client.post("/api/live/snapshot",headers=headers,json=sample).status_code==200
    assert client.get("/api/live/task/12345678",headers=headers).json()["state"]=="captured"
    assert client.get("/api/live/task/12345678",headers=headers).json()["calibration_dirty"] is False
    (tmp_path/"calibration_dirty_12345678.txt").write_text("Do not submit temporary calibration.")
    assert client.get("/api/live/task/12345678",headers=headers).json()["calibration_dirty"] is True
    evil=dict(sample,url="https://www.raterhub.com.attacker.test/evaluation/rater/task/show?taskIds=12345679")
    assert client.post("/api/live/snapshot",headers=headers,json=evil).status_code==422
    assert client.get("/api/live/review/12345678",headers=headers).status_code==404

def test_python_evaluator_creates_complete_unsubmitted_draft(monkeypatch,isolated_bridge):
    from agent import guidelines
    monkeypatch.setattr(guidelines,"load_guidelines",lambda _: "Test rubric")
    sample={"url":"https://www.raterhub.com/evaluation/rater/task/show?taskIds=12345678",
            "query":"Can a student re-enroll at the same school next year?",
            "cards":[{"id":"L1","result_text":"Official school district enrollment page",
                      "hrefs":[],"image":None},
                     {"id":"R1","result_text":"A parent discussion of re-enrollment",
                      "hrefs":[],"image":None}]}
    client=TestClient(bridge.app)
    headers={"X-Rateragent-Token":isolated_bridge}
    assert client.post("/api/live/snapshot",headers=headers,json=sample).status_code==200
    payload={"task_id":"12345678","results":[
      {"id":"L1","result":"Official school district policy explains the process.",
       "page":"Official school district enrollment requirements and procedures for continuing students.",
       "page_reviewed":True,"has_quality_control":True},
      {"id":"R1","result":"Parent discussion about registration and schedules.",
       "page":"Comments in a public community group discuss existing class schedules and enrollment checks.",
       "page_reviewed":True,"has_quality_control":True}]}
    evaluations=[]
    def evaluator(task,guidelines,notes,model):
        evaluations.append(task)
        return 3.5,4.0,"The visible discussion provides useful enrollment context and verified source detail."
    drafted=bridge.draft_from_evidence("12345678",payload,evaluator=evaluator)
    assert len(evaluations)==2
    assert drafted["submitted"] is False
    assert drafted["approval_required"] is True
    assert set(drafted["ratings"])=={"L1","R1"}
    assert client.get("/api/live/review/12345678",headers=headers).json()["ratings"]["L1"]["needs"]==3.5
    bad=dict(payload,task_id="wrong")
    with pytest.raises(ValueError):
        bridge.draft_from_evidence("12345678",bad,evaluator=evaluator)
