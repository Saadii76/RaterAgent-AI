"""Conservative evidence intake and blocked-page fallback tests."""
from agent.live_evidence import public_url, destination_of, build_evidence
import pytest


def test_non_public_landing_pages_are_blocked():
    for url in ("http://localhost/", "http://127.0.0.1:8000/secrets",
                "http://10.0.0.1/", "file:///etc/passwd",
                "https://raterhub.com.attacker.local/"):
        with pytest.raises(ValueError):
            public_url(url)


def test_fetched_landing_page_evidence_is_required():
    snapshot={
      "url":"https://www.raterhub.com/evaluation/rater/task/show?taskIds=12345",
      "query":"How do I register for high school?",
      "cards":[
        {"id":"L1","result_text":"Official high school enrollment instructions for parents.",
         "hrefs":[{"href":"https://www.example.org/enrollment","title":"Enrollment"}],"image":None},
        {"id":"R1","result_text":"High school discussion",
         "hrefs":[{"href":"https://www.example.org/private","title":"Private"}],
         "image":{"base64":"mock"}}]}
    called=[]
    def vision(image):
        called.append("vision")
        return "A screenshot asking whether registration is needed after receiving a school schedule."
    def fetch(url):
        if "private" in url:raise ValueError("Authentication required")
        return {"url":url,"page":"This government school district page explains how returning students verify their enrollment and schedules.",
                "page_reviewed":True}
    result=build_evidence(snapshot,vision=vision,fetch=fetch)
    assert len(result["results"])==1
    assert "R1" in result["missing"]
    assert called==[]  # Blocked landing pages are detected before expensive vision work.
    assert result["results"][0]["page_reviewed"] is True
    assert result["task_id"]=="12345"
