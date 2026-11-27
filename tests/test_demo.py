from fastapi.testclient import TestClient
from app.main import app, reset, audit

client = TestClient(app)

def test_queue_completion_and_timer():
    client.post('/reset')
    assert 'Acquire Task' in client.get('/').text
    for tid in ('DEMO-001', 'DEMO-002'):
        response = client.post('/acquire', follow_redirects=True)
        assert 'task-ready' in response.text
        client.post('/timer/start')
        response = client.post(f'/submit/{tid}', data={
            'needs':5, 'quality':4, 'comment':'Evidence from the visible query and landing page supports these ratings.'
        })
        assert 'Submission confirmed' in response.text
    client.post('/timer/stop')
    assert audit()['remaining'] == 0
    assert audit()['timer_running'] is False
    assert 'No tasks available' in client.get('/').text

def test_missing_comment_blocks_submission():
    client.post('/reset')
    client.post('/acquire')
    response = client.post('/submit/DEMO-001', data={'needs':3,'quality':3,'comment':'short'})
    assert 'role="alert"' in response.text
    assert audit()['remaining'] == 2

from agent.evaluator import validate
def test_evidence_validation_rejects_hallucination():
    task={'query':'eggs','result':'boiling eggs','page':'food safety detail'}
    result={'needs':5,'quality':4,'comment':'This explanation is grounded in actual displayed details.',
            'evidence':['invented content not shown anywhere'], 'guideline_refs':['Rule 1']}
    try:
        validate(result, task)
    except ValueError:
        pass
    else:
        raise AssertionError('Hallucinated evidence must be rejected')
