from fastapi.testclient import TestClient

import main


def test_api_rejects_request_without_api_key():
    response = TestClient(main.app).get("/api/documents")
    assert response.status_code == 401


def test_api_rejects_invalid_api_key():
    client = TestClient(main.app, headers={"X-API-Key": "incorrect-key"})
    response = client.get("/api/documents")
    assert response.status_code == 401


def test_api_accepts_valid_api_key():
    client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})
    response = client.get("/api/documents")
    assert response.status_code == 200


def test_api_fails_closed_when_server_key_is_missing(monkeypatch):
    monkeypatch.delenv("DOCUMENT_INTELLIGENCE_API_KEY", raising=False)
    client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})
    response = client.get("/api/documents")
    assert response.status_code == 503


def test_health_endpoint_remains_public():
    response = TestClient(main.app).get("/health")
    assert response.status_code == 200
