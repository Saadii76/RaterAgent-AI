"""Offline validation of RaterHub form mapping, without copying private tasks into tests."""
import pytest
from agent.raterhub_source import parse_exported_source

def sample_task(count=2):
    results=[]
    for side in ("left","right"):
        for i in range(count):
            results.append(f'''
              <div id="{side}.result.{i}" class="ewok-buds-card ewok-buds-result">
                <div id="ewok-buds-validation-slider-{side}-{i}-0">
                  <input name="{side}.result.{i}.stars" type="hidden">
                </div>
                <div id="ewok-buds-validation-slider-{side}-{i}-1">
                  <input name="{side}.result.{i}.pagequality" type="hidden">
                </div>
                <a class="ewok-buds-comment-link">Comment</a>
                <textarea name="{side}.result.{i}.comment" id="ewok-buds-comment-{side}-{i}"></textarea>
              </div>''')
    return ('<html><form id="ewok-task-form">'
            '<input name="taskIds" type="hidden" value="SYNTHETIC">'
            + "".join(results)
            + '<input type="checkbox" name="nomoredupes"></form></html>')

def test_real_dom_style_result_mapping():
    mapping=parse_exported_source(sample_task(count=5))
    assert len(mapping["fields"]) == 10
    assert list(mapping["fields"]) == [*(f"L{i}" for i in range(1,6)),
                                     *(f"R{i}" for i in range(1,6))]
    left=mapping["fields"]["L1"]
    assert left["needs"]["value"] == 'input[name="left.result.0.stars"]'
    assert left["quality"]["container"] == '#ewok-buds-validation-slider-left-0-1'
    assert left["comment"] == "#ewok-buds-comment-left-0"
    assert left["comment_open"] == '[id="left.result.0"] .ewok-buds-comment-link'
    assert mapping["no_more_dupes"] == 'input[name="nomoredupes"]'
    assert mapping["submit"] is None
    assert mapping["user_need_clarity"] is None
    assert mapping["intent_acknowledgement"] is None

def test_parsing_fails_when_result_field_is_missing():
    s=sample_task()
    s=s.replace('name="right.result.1.stars"', 'name="right.result.1.not-stars"')
    with pytest.raises(ValueError, match="missing Needs Met"):
        parse_exported_source(s)

def test_static_source_must_contain_no_more_dupes_confirmation():
    s=sample_task().replace('name="nomoredupes"', 'name="other"')
    with pytest.raises(ValueError, match="duplicate-confirmation"):
        parse_exported_source(s)

def test_no_result_mapping_and_oversized_source_rejected():
    with pytest.raises(ValueError, match="result-card count"):
        parse_exported_source("<html></html>")
    with pytest.raises(ValueError, match="unexpectedly large"):
        parse_exported_source("a"*12_000_001)
