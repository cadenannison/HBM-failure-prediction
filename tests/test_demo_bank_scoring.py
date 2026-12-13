"""Offline checks for the app's bank prediction boundary."""

from pathlib import Path

import pytest
from botocore.credentials import Credentials

from conftest import load


bank = load("app/bank_scoring.py", "demo_bank_scoring")


def features():
    return {name: index for index, name in enumerate(bank.BANK_FEATURES)}


def test_sends_only_model_features_and_returns_prediction():
    sent = []
    response = {"level": "bank", "score": 0.8, "threshold": 0.7, "alert": True, "model_version": 1}

    def fake(payload):
        sent.append(payload)
        return response

    assert bank.score_bank(dict(reversed(list(features().items()))), fake) == response
    assert list(sent[0]["features"]) == list(bank.BANK_FEATURES)
    assert sent[0]["level"] == "bank"


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), "1", 10**400])
def test_rejects_invalid_features_before_calling_transport(value):
    snapshot = features()
    snapshot["temp"] = value
    with pytest.raises(ValueError):
        bank.score_bank(snapshot, lambda payload: pytest.fail("invalid input reached transport"))


@pytest.mark.parametrize("change", [
    {"score": float("nan")}, {"threshold": 1.1}, {"alert": False},
    {"model_version": True}, {"level": "row"},
])
def test_rejects_invalid_predictions(change):
    result = {"level": "bank", "score": 0.8, "threshold": 0.7, "alert": True, "model_version": 1}
    result.update(change)
    with pytest.raises(bank.InvalidPrediction):
        bank.score_bank(features(), lambda payload: result)


def test_rejects_extra_or_missing_features():
    snapshot = features()
    snapshot["label"] = 1
    with pytest.raises(ValueError):
        bank.bank_payload(snapshot)
    del snapshot["label"]
    del snapshot["temp"]
    with pytest.raises(ValueError):
        bank.bank_payload(snapshot)


class FakeSession:
    def get_credentials(self):
        return Credentials("test-key", "test-secret", "test-token")


class FakeHTTP:
    def __init__(self, status=200, content=b'{}'):
        self.status = status
        self.content = content
        self.requests = []

    def send(self, request):
        self.requests.append(request)
        return type("Response", (), {"status_code": self.status, "content": self.content})()


def test_signs_only_server_side_and_sends_bank_payload():
    http = FakeHTTP(content=b'{"level":"bank","score":0.8,"threshold":0.7,"alert":true,"model_version":1}')
    url = "https://abc123.execute-api.us-east-1.amazonaws.com/predict"
    result = bank.score_bank(features(), lambda payload: bank.api_transport(
        payload, url=url, session=FakeSession(), http=http))
    assert result["score"] == 0.8 and result["alert"] is True
    assert http.requests[0].headers["Authorization"].startswith("AWS4-HMAC-SHA256")
    assert b"test-secret" not in http.requests[0].body


@pytest.mark.parametrize("url", ["http://abc.execute-api.us-east-1.amazonaws.com/predict",
                               "https://example.com/predict",
                               "https://abc.execute-api.us-east-1.amazonaws.com/predict?token=x"])
def test_rejects_untrusted_prediction_urls_without_sending(url):
    http = FakeHTTP()
    with pytest.raises(ConnectionError):
        bank.api_transport(bank.bank_payload(features()), url=url, session=FakeSession(), http=http)
    assert not http.requests


def test_unavailable_or_malformed_endpoint_response():
    url = "https://abc.execute-api.us-east-1.amazonaws.com/predict"
    with pytest.raises(ConnectionError):
        bank.api_transport(bank.bank_payload(features()), url=url, session=FakeSession(), http=FakeHTTP(status=503))
    with pytest.raises(bank.InvalidPrediction):
        bank.api_transport(bank.bank_payload(features()), url=url, session=FakeSession(), http=FakeHTTP(content=b"oops"))


def test_bank_route_preserves_mock_replay_and_handles_prediction_failure(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(bank.__file__).parent))
    web = load("app/app.py", "demo_web_app")
    web.app.config["BANK_PREDICTOR"] = lambda payload: {
        "level": "bank", "score": 0.9, "threshold": 0.8, "alert": True, "model_version": 3,
    }
    client = web.app.test_client()
    assert client.post("/api/bank-score", json={"features": features()}).get_json()["alert"] is True
    response = client.post("/api/bank-score", json={"features": {"temp": True}})
    assert response.status_code == 400
    web.app.config["BANK_PREDICTOR"] = lambda payload: {"score": 0.9}
    assert client.post("/api/bank-score", json={"features": features()}).status_code == 502
    web.app.config["BANK_PREDICTOR"] = lambda payload: (_ for _ in ()).throw(ConnectionError())
    response = client.post("/api/bank-score", json={"features": features()})
    assert response.status_code == 503 and "retry" in response.get_json()["error"]
    response = client.post("/api/score", json={"snapshots": [{"scenario": "bank", "hour": 0}]})
    assert response.get_json()["source"] == "mock"
