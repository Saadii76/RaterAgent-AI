from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)

def test_stuck_acquisition_is_recoverable():
    client.post('/reset')
    client.post('/simulate/stuck-once')
    response = client.post('/acquire', follow_redirects=True)
    assert 'Loading task' in response.text
    assert 'Open active task' in client.get('/').text
    assert 'task-ready' in client.get('/task/DEMO-001').text

def test_submission_validation_retry():
    client.post('/reset')
    client.post('/acquire')
    client.post('/simulate/validation-once')
    payload={'needs':5,'quality':4,'comment':'This is a sufficiently detailed grounded explanation of the result.'}
    response = client.post('/submit/DEMO-001', data=payload)
    assert 'role="alert"' in response.text
    response = client.post('/submit/DEMO-001', data=payload)
    assert 'Submission confirmed' in response.text

def test_landing_page_is_accessible():
    response = client.get('/page/DEMO-001')
    assert response.status_code == 200
    assert 'food-safety' in response.text
