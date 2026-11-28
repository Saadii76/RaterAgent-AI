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
