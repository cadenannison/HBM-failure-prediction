"""Exercise the live dashboard boundary without contacting AWS."""
import json
from types import SimpleNamespace

import pytest
from botocore.credentials import Credentials

from app.app import app
from app.bank_scoring import live_api_get


class Session:
    def get_credentials(self):
        return Credentials("test", "secret")


class HTTP:
    def __init__(self, status=200, body=b'{"items": []}'):
        self.status, self.body, self.request = status, body, None

    def send(self, request):
        self.request = request
        return SimpleNamespace(status_code=self.status, content=self.body)


def test_live_api_signs_only_allowlisted_aws_reads():
    http = HTTP()
    result = live_api_get("/scores", {"level": "bank", "top": 15},
                          url="https://abc123.execute-api.us-east-1.amazonaws.com",
                          session=Session(), http=http)
    assert result == {"items": []}
    assert http.request.method == "GET"
    assert "AWS4-HMAC-SHA256" in http.request.headers["Authorization"]
    assert "level=bank" in http.request.url


@pytest.mark.parametrize("url,path", [
    ("https://example.com", "/scores"),
    ("https://abc.execute-api.us-east-1.amazonaws.com.evil.test", "/scores"),
    ("https://abc.execute-api.us-east-1.amazonaws.com", "/decisions"),
])
def test_live_api_rejects_untrusted_destinations(url, path):
    with pytest.raises(ConnectionError):
        live_api_get(path, {}, url=url, session=Session(), http=HTTP())


def test_live_api_unavailable_does_not_return_mock_data():
    with pytest.raises(ConnectionError):
        live_api_get("/summary", {}, url="https://abc.execute-api.us-east-1.amazonaws.com",
                     session=Session(), http=HTTP(503))


def test_live_route_aggregates_results_and_reports_failure():
    calls = []

    def get(path, params):
        calls.append((path, params))
        return {"items": [], "status_counts": {}}

    app.config["LIVE_API_GET"] = get
    try:
        client = app.test_client()
        response = client.get("/api/live")
        assert response.status_code == 200
        assert set(response.get_json()["levels"]) == {"row", "col", "bank"}
        assert len(calls) == 5
        assert calls[1] == ("/alerts", {"status": "PENDING_APPROVAL", "limit": 20})

        def fail(path, params):
            raise ConnectionError("unavailable")

        app.config["LIVE_API_GET"] = fail
        response = client.get("/api/live")
        assert response.status_code == 503
        assert "unavailable" in json.loads(response.data)["error"]
    finally:
        app.config.pop("LIVE_API_GET", None)
