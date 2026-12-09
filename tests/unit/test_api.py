from fastapi.testclient import TestClient

from services.api.main import app

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_investigation_endpoint():
    payload = {
        "headline": "Apple faces sanctions",
        "positions": [
            {"ticker": "AAPL", "quantity": 10, "unit_price": 200.0}
        ],
    }
    response = client.post("/investigations", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "expected_loss" in data
    assert "severity_source" in data
    assert data["affected_tickers"] == ["AAPL"]


def test_investigation_rejects_bad_data():
    response = client.post("/investigations", json={})
    assert response.status_code == 422