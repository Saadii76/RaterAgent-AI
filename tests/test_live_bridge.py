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

def test_operator_reviewed_draft_requires_exact_task_approval(isolated_bridge):
    client=TestClient(bridge.app)
    h={"X-Rateragent-Token":isolated_bridge}
    url="https://www.raterhub.com/evaluation/rater/task/show?taskIds=12345678"
    snap={"url":url,"query":"Does a red 6.7L badge mean a High Output engine?",
          "cards":[{"id":"L1","result_text":"Dealer explanation of engine badges",
                    "hrefs":[]}]}
    assert client.post("/api/live/snapshot",headers=h,json=snap).status_code==200
    review={"L1":{"needs":4.5,"quality":3.5,
                   "comment":"The dealer result identifies red badging as High Output and has medium-to-high page quality."}}
    body={"task_url":url,"approval":"wrong","ratings":review}
    assert client.post("/api/live/operator-reviewed-draft/12345678",headers=h,json=body).status_code==403
    assert client.get("/api/live/review/12345678",headers=h).status_code==404
    body["approval"]="REVIEW "+url
    response=client.post("/api/live/operator-reviewed-draft/12345678",headers=h,json=body)
    assert response.status_code==200
    assert response.json()["provenance"]=="human_supervised"
    assert response.json()["count"]==1
    assert client.get("/api/live/review/12345678",headers=h).json()["submitted"] is False

def test_bounded_clock_endpoint_and_autostart_are_task_specific(monkeypatch,isolated_bridge):
    from agent.timebudget import Budget
    client=TestClient(bridge.app)
    headers={"X-Rateragent-Token":isolated_bridge}
    sample={"url":"https://www.raterhub.com/evaluation/rater/task/show?taskIds=12345678",
            "query":"How do I register high school students?",
            "estimated_time":"12 - 15 minutes",
            "cards":[{"id":"L1","hrefs":[],"result_text":"Example school enrollment guide","image":None}]}
    launched=[]
    monkeypatch.setenv("RATERAGENT_LIVE_AUTOSTART","1")
    monkeypatch.setattr(bridge,"launch_evaluation",lambda task_id: launched.append(task_id))
    response=client.post("/api/live/snapshot",json=sample,headers=headers)
    assert response.status_code==200
    assert launched==["12345678"]
    assert bridge.budgets["12345678"].estimated_seconds==720
    invalid=client.post("/api/live/clock/12345678",headers=headers,
                        json={"task_url":"https://wrong.example","actual_expiration_countdown":"05:00"})
    assert invalid.status_code==409
    good=client.post("/api/live/clock/12345678",headers=headers,
                     json={"task_url":sample["url"],"actual_expiration_countdown":"05:00"})
    assert good.status_code==200
    assert good.json()["hard_expiration_observed"] is True
    assert good.json()["estimated_remaining_seconds"] <= 300


def test_exact_duplicate_drafts_reuse_an_approved_rating(monkeypatch,isolated_bridge):
    from agent import guidelines
    monkeypatch.setattr(guidelines,"load_guidelines",lambda _:"Rubric")
    url="https://www.raterhub.com/evaluation/rater/task/show?taskIds=12345679"
    cards=[
       {"id":"L1","hrefs":[{"href":"https://example.org/school?utm_source=a"}]},
       {"id":"R1","hrefs":[{"href":"https://www.example.org/school"}]},
    ]
    bridge.snapshots["12345679"]={"url":url,"query":"School re-enrollment information","cards":cards}
    bridge.budgets["12345679"]=bridge.Budget.start("12345679","12 minutes")
    evidence={"task_id":"12345679","results":[
        {"id":c["id"],"result":"Official school district enrollment guidelines and returning-student checklist.",
         "page":"An example official district page with the enrollment process, eligibility and dates for returning families.",
         "page_reviewed":True,"has_quality_control":True}
        for c in cards]}
    calls=[]
    def fake_model(task,rules,notes,model):
        calls.append(task)
        return 3.5,4.0,"The district enrollment page provides official procedural guidance for students."
    result=bridge.draft_from_evidence("12345679",evidence,evaluator=fake_model)
    assert len(calls)==1
    assert result["ratings"]["L1"]==result["ratings"]["R1"]
