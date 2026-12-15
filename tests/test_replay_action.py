"""Exercise the local signed bank-action replay without AWS or email."""
import io
import json
from unittest.mock import Mock

import boto3
from botocore.credentials import Credentials

import pytest

from app.app import _failures, _usage, app
from app.demo_action_client import signed_decision, signed_demo_action
from conftest import load


def snapshot():
    return {"scenario": "bank", "hour": 3, "entity_id": "demo-bank-run1-h3",
            "server_id": "demo-server-47", "event_time": "2026-12-14T20:00:00Z"}


def test_local_action_uses_server_features_and_reports_started(monkeypatch):
    monkeypatch.setenv("PANIC_LOCAL_DEMO_ACTIONS", "1")
    monkeypatch.setenv("AWS_PROFILE", "panic")
    sent = []

    def send(payload):
        sent.append(payload)
        return 202, {"status": "STARTED", "alert": True, "score": 0.99,
                     "threshold": 0.98, "model_version": "1"}

    app.config["DEMO_ACTION_SEND"] = send
    try:
        client = app.test_client()
        response = client.post("/api/replay", json={"snapshots": [snapshot()]},
                               headers={"Origin": "http://localhost"})
        assert response.status_code == 200
        reading = response.get_json()["readings"][0]
        assert reading["action_status"] == "STARTED" and reading["model_version"] == 1
        assert "score" not in sent[0] and "failure" not in sent[0]
        assert sent[0]["features"]["ce_cell"] == 10
        client.post("/api/replay", json={"snapshots": [snapshot()]}, headers={"Origin": "http://localhost"})
        assert sent[0] == sent[1]  # Same observation yields the same workflow identity on retry.
    finally:
        app.config.pop("DEMO_ACTION_SEND", None)


def test_local_action_rejects_cross_origin_before_sending(monkeypatch):
    monkeypatch.setenv("PANIC_LOCAL_DEMO_ACTIONS", "1")
    monkeypatch.setenv("AWS_PROFILE", "panic")
    calls = []
    app.config["DEMO_ACTION_SEND"] = lambda payload: calls.append(payload)
    try:
        response = app.test_client().post("/api/replay", json={"snapshots": [snapshot()]},
                                          headers={"Origin": "https://untrusted.example"})
        assert response.status_code == 403 and not calls
    finally:
        app.config.pop("DEMO_ACTION_SEND", None)


def test_below_threshold_stays_a_score_without_starting_workflow(monkeypatch):
    monkeypatch.setenv("PANIC_LOCAL_DEMO_ACTIONS", "1")
    monkeypatch.setenv("AWS_PROFILE", "panic")
    app.config["DEMO_ACTION_SEND"] = lambda payload: (
        200, {"alert": False, "score": 0.2, "threshold": 0.98, "model_version": "1"})
    try:
        response = app.test_client().post("/api/replay", json={"snapshots": [snapshot()]},
                                          headers={"Origin": "http://localhost"})
        assert response.status_code == 200
        assert response.get_json()["readings"][0]["action_status"] == "BELOW_THRESHOLD"
    finally:
        app.config.pop("DEMO_ACTION_SEND", None)


def test_duplicate_does_not_claim_notification_delivered(monkeypatch):
    monkeypatch.setenv("PANIC_LOCAL_DEMO_ACTIONS", "1")
    monkeypatch.setenv("AWS_PROFILE", "panic")
    app.config["DEMO_ACTION_SEND"] = lambda payload: (409, {"error": "exists"})
    try:
        response = app.test_client().post("/api/replay", json={"snapshots": [snapshot()]},
                                          headers={"Origin": "http://localhost"})
        assert response.status_code == 409
        assert "Check live approvals" in response.get_json()["error"]
    finally:
        app.config.pop("DEMO_ACTION_SEND", None)


def test_remote_or_proxied_request_cannot_trigger_action(monkeypatch):
    monkeypatch.setenv("PANIC_LOCAL_DEMO_ACTIONS", "1")
    monkeypatch.setenv("AWS_PROFILE", "panic")
    calls = []
    app.config["DEMO_ACTION_SEND"] = lambda payload: calls.append(payload)
    app.config["BANK_PREDICTOR"] = lambda payload: {
        "level": "bank", "score": 0.5, "threshold": 0.9, "alert": False, "model_version": 1,
    }
    try:
        response = app.test_client().post("/api/replay", json={"snapshots": [snapshot()]},
                                          headers={"Origin": "http://localhost", "X-Forwarded-For": "203.0.113.1"})
        assert response.status_code == 200
        assert response.get_json()["readings"][0]["action_status"] == "SIMULATED"
        assert not calls
    finally:
        app.config.pop("DEMO_ACTION_SEND", None)
        app.config.pop("BANK_PREDICTOR", None)


def test_signed_action_sends_only_to_expected_route():
    class Session:
        def get_credentials(self):
            return Credentials("test", "secret")

    class HTTP:
        def send(self, request):
            self.request = request
            return type("Response", (), {"status_code": 200, "content": b'{"alert":false}'})()

    http = HTTP()
    status, _ = signed_demo_action({"entity_id": "demo-bank-1"},
                                   url="https://abc.execute-api.us-east-1.amazonaws.com", session=Session(), http=http)
    assert status == 200
    assert http.request.url.endswith("/demo/actions")
    assert http.request.headers["Authorization"].startswith("AWS4-HMAC-SHA256")


def test_replay_drives_real_action_and_approval_code_with_fake_aws(monkeypatch):
    monkeypatch.setenv("PANIC_LOCAL_DEMO_ACTIONS", "1")
    monkeypatch.setenv("AWS_PROFILE", "panic")
    for key, value in {"ENDPOINT_NAME": "panic-bank-demo", "STATE_MACHINE_ARN": "actions",
                       "MODEL_VERSION": "1", "BANK_THRESHOLD": "0.8", "TABLE": "audit",
                       "TOPIC_ARN": "arn:aws:sns:us-east-1:123456789012:panic-alerts"}.items():
        monkeypatch.setenv(key, value)
    runtime, steps, db, sns = Mock(), Mock(), Mock(), Mock()
    clients = {"sagemaker-runtime": runtime, "stepfunctions": steps, "dynamodb": db, "sns": sns}
    monkeypatch.setattr(boto3, "client", lambda service, **kwargs: clients[service])
    runtime.invoke_endpoint.return_value = {"Body": io.BytesIO(b"0.99")}
    action = load("lambdas/demo_action/app.py", "replay_action_lambda")
    approval = load("lambdas/request_approval/app.py", "replay_approval_lambda")

    def start(**kwargs):
        approval.handler({"token": "test-token", "alert": json.loads(kwargs["input"])}, None)
        return {"executionArn": "test-execution"}

    steps.start_execution.side_effect = start

    def send(payload):
        event = {"body": json.dumps(payload),
                 "requestContext": {"authorizer": {"iam": {"userArn": "arn:aws:iam::123456789012:user/joe"}}}}
        response = action.handler(event, None)
        return response["statusCode"], json.loads(response["body"])

    app.config["DEMO_ACTION_SEND"] = send
    try:
        response = app.test_client().post("/api/replay", json={"snapshots": [snapshot()]},
                                          headers={"Origin": "http://localhost"})
        assert response.status_code == 200
        assert response.get_json()["readings"][0]["action_status"] == "STARTED"
        assert db.put_item.call_args.kwargs["Item"]["status"]["S"] == "PENDING_APPROVAL"
        assert "demo-bank-run1-h3" in sns.publish.call_args.kwargs["Message"]
    finally:
        app.config.pop("DEMO_ACTION_SEND", None)


# ---- Hosted copy: one shared password in front, then real actions with the server's demo identity ----
HOST = "https://demo.example"
PASSWORD = "correct horse battery staple"
STARTED = (202, {"status": "STARTED", "alert": True, "score": 0.99, "threshold": 0.98, "model_version": "1"})


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("PANIC_HOSTED_DEMO_ACTIONS", "1")
    monkeypatch.setenv("PANIC_API_URL", "https://abc123.execute-api.us-east-1.amazonaws.com")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("PANIC_LOCAL_DEMO_ACTIONS", raising=False)
    _usage["calls"].clear(), _usage["starts"].clear(), _failures.clear()
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "203.0.113.5"  # a visitor on the open web, not loopback
    yield client
    for key in ("DEMO_ACTION_SEND", "DEMO_DECISION_SEND", "BANK_PREDICTOR"):
        app.config.pop(key, None)


def sign_in(client, password=PASSWORD):
    return client.post("/login", data={"password": password}, base_url=HOST)


def replay(client, **kwargs):
    return client.post("/api/replay", json={"snapshots": [snapshot()]}, base_url=HOST,
                       headers={"Origin": HOST}, **kwargs)


def test_nothing_is_served_without_the_password(hosted):
    page = hosted.get("/", base_url=HOST)
    assert page.status_code == 302 and page.headers["Location"].endswith("/login")
    for path in ("/api/live", "/api/live/approvals", "/assets/fleet.js"):
        assert hosted.get(path, base_url=HOST).status_code in (302, 401)
    assert hosted.post("/api/replay", json={"snapshots": []}, base_url=HOST).status_code == 401
    assert hosted.post("/api/live/decision", json={}, base_url=HOST).status_code == 401


def test_wrong_password_is_refused_and_right_password_opens_the_page(hosted):
    assert sign_in(hosted, "guess").status_code == 401
    assert hosted.get("/", base_url=HOST).status_code == 302
    assert sign_in(hosted).status_code == 302
    assert hosted.get("/", base_url=HOST).status_code == 200
    cookie = hosted.get_cookie("panic_demo_auth", domain="demo.example")
    assert cookie.http_only and cookie.secure


def test_a_forged_or_expired_cookie_is_refused(hosted):
    hosted.set_cookie("panic_demo_auth", "9999999999.deadbeef", domain="demo.example")
    assert hosted.get("/", base_url=HOST).status_code == 302
    hosted.set_cookie("panic_demo_auth", "1.deadbeef", domain="demo.example")
    assert hosted.get("/", base_url=HOST).status_code == 302


def test_changing_the_password_signs_everyone_out(hosted, monkeypatch):
    sign_in(hosted)
    assert hosted.get("/", base_url=HOST).status_code == 200
    monkeypatch.setenv("DEMO_PASSWORD", "a new password")
    assert hosted.get("/", base_url=HOST).status_code == 302


def test_repeated_wrong_passwords_are_throttled(hosted):
    for _ in range(10):
        assert sign_in(hosted, "guess").status_code == 401
    assert sign_in(hosted, PASSWORD).status_code == 429  # even the right one, until the window passes


def test_a_copy_with_aws_settings_and_no_password_refuses_the_open_web(hosted, monkeypatch):
    monkeypatch.delenv("DEMO_PASSWORD")
    assert hosted.get("/", base_url=HOST).status_code == 503
    assert hosted.get("/api/live", base_url=HOST).status_code == 503
    loopback = app.test_client()  # the developer's own machine still works
    assert loopback.get("/").status_code == 200


def test_hosted_replay_starts_a_real_workflow_only_for_a_signed_in_visitor(hosted):
    sent = []
    app.config["DEMO_ACTION_SEND"] = lambda payload: sent.append(payload) or STARTED
    assert replay(hosted).status_code == 401 and not sent
    sign_in(hosted)
    response = replay(hosted)
    assert response.status_code == 200
    assert response.get_json()["readings"][0]["action_status"] == "STARTED"
    assert len(sent) == 1 and sent[0]["entity_id"].startswith("demo-bank-")


def test_hosted_actions_stay_off_without_the_opt_in_flag(hosted, monkeypatch):
    monkeypatch.delenv("PANIC_HOSTED_DEMO_ACTIONS")
    sign_in(hosted)
    calls = []
    app.config["DEMO_ACTION_SEND"] = lambda payload: calls.append(payload)
    app.config["BANK_PREDICTOR"] = lambda payload: {"level": "bank", "score": 0.5, "threshold": 0.9,
                                                    "alert": False, "model_version": 1}
    assert replay(hosted).get_json()["readings"][0]["action_status"] == "SIMULATED" and not calls


def test_hosted_replay_rejects_another_site_and_a_missing_origin(hosted):
    sign_in(hosted)
    calls = []
    app.config["DEMO_ACTION_SEND"] = lambda payload: calls.append(payload)
    other = hosted.post("/api/replay", json={"snapshots": [snapshot()]}, base_url=HOST,
                        headers={"Origin": "https://evil.example"})
    none = hosted.post("/api/replay", json={"snapshots": [snapshot()]}, base_url=HOST)
    assert other.status_code == 403 and none.status_code == 403 and not calls


def test_hosted_starts_are_capped_per_hour(hosted, monkeypatch):
    monkeypatch.setenv("DEMO_MAX_STARTS_PER_HOUR", "2")
    sign_in(hosted)
    sent = []
    app.config["DEMO_ACTION_SEND"] = lambda payload: sent.append(payload) or STARTED
    assert [replay(hosted).status_code for _ in range(3)] == [200, 200, 429]
    assert len(sent) == 2  # the third request never reached AWS


def test_a_local_operator_is_not_held_to_the_hosted_cap(monkeypatch):
    monkeypatch.setenv("PANIC_LOCAL_DEMO_ACTIONS", "1")
    monkeypatch.setenv("AWS_PROFILE", "panic")
    monkeypatch.setenv("DEMO_MAX_STARTS_PER_HOUR", "0")
    sent = []
    app.config["DEMO_ACTION_SEND"] = lambda payload: sent.append(payload) or STARTED
    try:
        response = app.test_client().post("/api/replay", json={"snapshots": [snapshot()]},
                                          headers={"Origin": "http://localhost"})
        assert response.status_code == 200 and len(sent) == 1
    finally:
        app.config.pop("DEMO_ACTION_SEND", None)


def decision(**overrides):
    return {"entity_id": "demo-bank-run1-h3", "event_time": "2026-12-14T20:00:00Z", "decision": "approve", **overrides}


def decide(client, body):
    return client.post("/api/live/decision", json=body, base_url=HOST, headers={"Origin": HOST})


def test_a_signed_in_visitor_can_decide_a_demo_request(hosted):
    sign_in(hosted)
    sent = []
    app.config["DEMO_DECISION_SEND"] = lambda payload: sent.append(payload) or (200, {"decision": payload["decision"]})
    response = decide(hosted, decision())
    assert response.status_code == 200 and sent[0]["entity_id"] == "demo-bank-run1-h3"
    assert sent[0]["decision"] == "approve"


def test_real_fleet_requests_cannot_be_decided_from_the_web_page(hosted):
    sign_in(hosted)
    sent = []
    app.config["DEMO_DECISION_SEND"] = lambda payload: sent.append(payload) or (200, {})
    for entity in ("bank-0001", "demo-row-1", "demo-bank-", "demo-bank-x/../y", "DEMO-BANK-1"):
        assert decide(hosted, decision(entity_id=entity)).status_code == 403
    assert not sent


def test_decisions_need_a_known_choice_and_no_extra_fields(hosted):
    sign_in(hosted)
    sent = []
    app.config["DEMO_DECISION_SEND"] = lambda payload: sent.append(payload) or (200, {})
    assert decide(hosted, decision(decision="maybe")).status_code == 400
    assert decide(hosted, decision(approver="someone-else")).status_code == 400  # approver is never client supplied
    assert not sent


def test_decisions_are_off_without_real_actions_and_across_sites(hosted, monkeypatch):
    sign_in(hosted)
    sent = []
    app.config["DEMO_DECISION_SEND"] = lambda payload: sent.append(payload) or (200, {})
    other = hosted.post("/api/live/decision", json=decision(), base_url=HOST, headers={"Origin": "https://evil.example"})
    assert other.status_code == 403
    monkeypatch.delenv("PANIC_HOSTED_DEMO_ACTIONS")
    assert decide(hosted, decision()).status_code == 403
    assert not sent


def test_decision_conflict_and_failure_are_reported_not_hidden(hosted):
    sign_in(hosted)
    app.config["DEMO_DECISION_SEND"] = lambda payload: (409, {"error": "expired or already decided"})
    assert decide(hosted, decision()).status_code == 409

    def fail(payload):
        raise ConnectionError("boom")

    app.config["DEMO_DECISION_SEND"] = fail
    response = decide(hosted, decision())
    assert response.status_code == 503 and "unknown" in response.get_json()["error"]


def test_signed_decision_sends_only_to_the_decisions_route():
    class Session:
        def get_credentials(self):
            return Credentials("test", "secret")

    class HTTP:
        def send(self, request):
            self.request = request
            return type("Response", (), {"status_code": 200, "content": b'{"decision":"approve"}'})()

    http = HTTP()
    status, _ = signed_decision(decision(), url="https://abc.execute-api.us-east-1.amazonaws.com",
                                session=Session(), http=http)
    assert status == 200 and http.request.url.endswith("/decisions")
    assert http.request.headers["Authorization"].startswith("AWS4-HMAC-SHA256")
    with pytest.raises(ConnectionError):
        signed_decision(decision(), url="https://evil.example.com", session=Session(), http=http)


def test_odd_cookie_values_are_refused_not_crashes(hosted):
    for value in ("\u00b2.abc", "12.\u00e9\u00e9", ".", "-5.x", "1e9.x", "99999999999999999999.x", "abc"):
        hosted.set_cookie("panic_demo_auth", value, domain="demo.example")
        assert hosted.get("/", base_url=HOST).status_code == 302, value
        assert hosted.get("/api/live", base_url=HOST).status_code == 401, value


def test_a_cookie_with_a_far_future_expiry_is_refused_even_if_signed(hosted):
    import time
    from app.app import SESSION_SECONDS, _signature
    long_lived = int(time.time()) + 100 * 365 * 24 * 3600
    hosted.set_cookie("panic_demo_auth", f"{long_lived}.{_signature(long_lived)}", domain="demo.example")
    assert hosted.get("/", base_url=HOST).status_code == 302
    fresh = int(time.time()) + SESSION_SECONDS - 5
    hosted.set_cookie("panic_demo_auth", f"{fresh}.{_signature(fresh)}", domain="demo.example")
    assert hosted.get("/", base_url=HOST).status_code == 200


def test_rotating_the_forwarded_address_does_not_buy_more_guesses(hosted):
    codes = []
    for n in range(70):
        codes.append(hosted.post("/login", data={"password": "guess"}, base_url=HOST,
                                 headers={"X-Forwarded-For": f"198.51.100.{n}"}).status_code)
    assert codes[:60] == [401] * 60 and set(codes[60:]) == {429}
    assert sign_in(hosted).status_code == 429  # locked for everyone for the window, including the right password
    assert len(_failures) <= 60


def test_a_bad_cap_setting_falls_back_to_the_default_instead_of_failing(hosted, monkeypatch):
    monkeypatch.setenv("DEMO_MAX_STARTS_PER_HOUR", "not-a-number")
    monkeypatch.setenv("DEMO_MAX_CALLS_PER_HOUR", "")
    sign_in(hosted)
    app.config["DEMO_ACTION_SEND"] = lambda payload: STARTED
    assert replay(hosted).status_code == 200


def test_hosted_decisions_count_toward_the_hourly_cap(hosted, monkeypatch):
    monkeypatch.setenv("DEMO_MAX_CALLS_PER_HOUR", "2")
    sign_in(hosted)
    app.config["DEMO_DECISION_SEND"] = lambda payload: (200, {})
    assert [decide(hosted, decision()).status_code for _ in range(3)] == [200, 200, 429]


def test_assets_are_served_by_flask_behind_the_password_and_not_from_public(hosted):
    from conftest import ROOT
    assert not (ROOT / "app" / "public").exists()  # Vercel would serve public/ from its CDN with no password
    assert hosted.get("/assets/fleet.js", base_url=HOST).status_code == 302
    sign_in(hosted)
    script, style = hosted.get("/assets/fleet.js", base_url=HOST), hosted.get("/assets/fleet.css", base_url=HOST)
    assert script.status_code == 200 and b"decideLive" in script.data
    assert style.status_code == 200
