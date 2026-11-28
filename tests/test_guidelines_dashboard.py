"""Unit tests for local document loading, guideline retrieval, and operator controls."""
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agent.guidelines import extract_document, guideline_context, load_guidelines
from app.main import app
from app.console import RunSettings

client = TestClient(app)

def test_html_guidelines_extraction():
    source=b"<html><body><h1>Search quality rules</h1><p>Evaluate the actual landing page.</p><script>ignore secrets</script><p>Never invent evidence.</p></body></html>"
    text=extract_document(source,"text/html")
    assert "Search quality rules" in text
    assert "actual landing page" in text
    assert "Never invent evidence" in text
    assert "ignore secrets" not in text

def test_local_guidelines_file(tmp_path):
    path=tmp_path/"instructions.txt"
    path.write_text("Document requirements are explicit. Explain each rating with visible evidence.",encoding="utf-8")
    assert "Document requirements" in load_guidelines(str(path))

def test_retrieval_preserves_top_and_relevant_middle():
    corpus="Always use evidence and cite the rules.\n\n"+("Unrelated operational details and examples.\n\n"*100)+"Needs Met: evaluate the query and landing page for relevance, completeness, and credibility."
    selected=guideline_context(corpus,{"query":"evaluate relevance completeness landing page","result":"query terms"},max_chars=900)
    assert "Always use evidence" in selected
    assert "Needs Met" in selected
    assert len(selected)<=1200

def test_unsupported_source_rejected():
    with pytest.raises(ValueError):
        load_guidelines("ftp://example.com/rules.txt")

def test_runner_disabled_by_default(monkeypatch):
    monkeypatch.delenv("RATERAGENT_ALLOW_RUNNER",raising=False)
    response=client.post("/api/runner/start",json={"evaluator":"fixture","monitoring":False})
    assert response.status_code==403

def test_dashboard_loads_and_benchmark_report():
    page=client.get("/dashboard")
    assert page.status_code==200
    assert "Operator Dashboard" in page.text
    assert "Load 20 benchmark tasks" in page.text
    assert "inspect-work-chrome.ps1" in page.text
    report=client.get("/api/benchmark/report")
    assert report.status_code==200
    assert report.json()["total"]==20

def test_operator_settings_validate_interval():
    with pytest.raises(Exception):
        RunSettings(interval=1)

def test_pdf_guidelines_fixture():
    path=Path(__file__).resolve().parents[1] / "docs" / "example_guidelines.pdf"
    text=load_guidelines(str(path))
    assert "Rule 3" in text
    assert "landing page" in text

def test_rating_scale_supports_half_points():
    from agent.evaluator import validate
    task = {"query":"Find a recipe", "result":"Recipe listing", "page":"A clear cooking guide with ingredients and timings"}
    response = {"needs":3.5, "quality":4.5,
        "comment":"The recipe listing is relevant and the page supplies a clear cooking guide.",
        "evidence":["A clear cooking guide"],"guideline_refs":["Needs Met","Page Quality"]}
    assert validate(response,task)[:2] == (3.5,4.5)

def test_rating_scale_rejects_quarter_points():
    from agent.evaluator import validate
    task = {"query":"Cooking tips", "result":"Recipe listing", "page":"A clear cooking guide with ingredients and timings"}
    response = {"needs":3.25,"quality":4.0,
        "comment":"The recipe listing is relevant and provides evidence in the actual page.",
        "evidence":["A clear cooking guide"], "guideline_refs":["Needs Met"]}
    with pytest.raises(ValueError):
        validate(response,task)

def test_core_scoring_rules_are_kept_in_long_guides():
    content = ("Preface and purpose.\\n\\n" + "irrelevant details\\n\\n"*100 +
        "Page Quality Scale\\nLowest score 1. High score 4.\\n\\n" +
        "Needs Met: FailsM\\nFailsM score 1; HM score 4.\\n\\n" +
        "How Needs Met and Page Quality Relate\\nPQ ignores query relevance.\\n\\n" +
        "Extra material repeated.\\n\\n"*100)
    selected = guideline_context(content, {"query":"boiling an egg","page":"timing chart"}, max_chars=5000)
    assert "Page Quality Scale" in selected
    assert "Needs Met: FailsM" in selected

def test_half_point_sliders_and_submission():
    client.post("/reset")
    response = client.post("/acquire", follow_redirects=True)
    assert 'step="0.5"' in response.text
    response = client.post("/submit/DEMO-001", data={
        "needs":"3.5", "quality":"4.5",
        "comment":"The visible page provides a relevant source and clear supporting information."
    })
    assert "Submission confirmed" in response.text
    client.post("/reset")

def test_operator_stop_immediately_turns_off_simulated_timer():
    from app.main import timer, audit
    timer("start")
    response = client.post("/api/runner/stop")
    assert response.status_code == 200
    assert response.json()["stop_requested"] is True
    assert audit()["timer_running"] is False
