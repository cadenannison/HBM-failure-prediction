"""Exercise all three demo workflow paths without AWS calls or notifications."""

import io
import json
from collections import deque
from unittest.mock import Mock

import boto3
import pytest
from botocore.exceptions import ClientError, ReadTimeoutError

from app.app import _usage, app, replay_features
from app.demo_action_client import build_request
from conftest import ROOT, load


SCENARIOS = {"bank": "bank", "row": "row", "col": "column"}
THRESHOLDS = {"bank": 0.98, "row": 0.96, "col": 0.95}
ENDPOINTS = {"bank": "panic-bank-demo", "row": "panic-row", "col": "panic-col"}
SIGNED = {"authorizer": {"iam": {"userArn": "arn:aws:iam::701145280839:user/test"}}}


def schema(level):
    definition = json.loads((ROOT / f"infra/featurestore/panic-{level}-features.json").read_text())
    return [f["FeatureName"] for f in definition["FeatureDefinitions"] if f["FeatureType"] == "Fractional"]


def observation(level, hour=3):
    return {"scenario": SCENARIOS[level], "hour": hour, "entity_id": f"demo-{level}-run1-h{hour}",
            "server_id": "demo-server-47", "event_time": "2026-12-14T20:00:00Z"}


def payload(level):
    snapshot = observation(level)
    return build_request(snapshot["entity_id"], snapshot["server_id"], snapshot["event_time"],
                         replay_features(snapshot["scenario"], snapshot["hour"]), level=level)


@pytest.fixture
def action(monkeypatch):
    runtime, steps = Mock(), Mock()
    clients = {"sagemaker-runtime": runtime, "stepfunctions": steps}
    monkeypatch.setattr(boto3, "client", lambda service, **kwargs: clients[service])
    for key, value in {
        "ENDPOINT_NAME": ENDPOINTS["bank"], "BANK_THRESHOLD": str(THRESHOLDS["bank"]),
        "MODEL_VERSION": "1", "STATE_MACHINE_ARN": "existing-actions",
        "ADDITIONAL_MODELS": json.dumps({
            level: {"endpoint_name": ENDPOINTS[level], "threshold": THRESHOLDS[level],
                    "feature_names": schema(level)} for level in ("row", "col")
        }),
    }.items():
        monkeypatch.setenv(key, value)
    runtime.invoke_endpoint.side_effect = lambda **kwargs: {"Body": io.BytesIO(b"0.99")}
    steps.start_execution.side_effect = lambda **kwargs: {"executionArn": f"execution:{kwargs['name']}"}
    return load("lambdas/demo_action/app.py", "multilevel_action"), runtime, steps


def invoke(module, data):
    return module.handler({"requestContext": SIGNED, "body": json.dumps(data)}, None)


@pytest.mark.parametrize("level", ENDPOINTS)
def test_each_level_scores_matching_endpoint_and_starts_existing_workflow(action, level):
    module, runtime, steps = action
    data = payload(level)
    response = invoke(module, data)
    result = json.loads(response["body"])
    assert response["statusCode"] == 202
    assert (result["level"], result["threshold"], result["status"]) == (level, THRESHOLDS[level], "STARTED")
    runtime.invoke_endpoint.assert_called_once_with(
        EndpointName=ENDPOINTS[level], ContentType="text/csv",
        Body=",".join(str(data["features"][name]) for name in schema(level)).encode(),
    )
    request = steps.start_execution.call_args.kwargs
    assert request["stateMachineArn"] == "existing-actions" and request["name"].startswith(f"demo-{level}-")
    alert = json.loads(request["input"])
    assert alert == {"entity_id": data["entity_id"], "server_id": data["server_id"], "event_time": data["event_time"],
                     "level": level, "score": "0.99", "threshold": str(THRESHOLDS[level]), "model_version": "1"}
    assert result["execution_arn"] == f"execution:{request['name']}"


@pytest.mark.parametrize("level", ENDPOINTS)
def test_low_score_does_not_start_an_action(action, level):
    module, runtime, steps = action
    runtime.invoke_endpoint.side_effect = lambda **kwargs: {"Body": io.BytesIO(b"0.1")}
    result = invoke(module, payload(level))
    assert result["statusCode"] == 200
    assert json.loads(result["body"])["level"] == level and json.loads(result["body"])["alert"] is False
    steps.start_execution.assert_not_called()


@pytest.mark.parametrize("level", ENDPOINTS)
def test_action_input_routes_to_the_existing_correct_workflow_branch(action, level):
    module, _, steps = action
    assert invoke(module, payload(level))["statusCode"] == 202
    alert = json.loads(steps.start_execution.call_args.kwargs["input"])
    states = json.loads((ROOT / "statemachine/panic-actions.asl.json").read_text())["States"]
    choice = next(c for c in states["RouteByLevel"]["Choices"] if c["StringEquals"] == alert["level"])
    task = states[choice["Next"]]
    if level == "bank":
        assert choice["Next"] == "RequestApproval"
        assert task["Resource"] == "arn:aws:states:::lambda:invoke.waitForTaskToken"
    else:
        assert choice["Next"] == {"row": "RetireRow", "col": "OfflineColumnPages"}[level]
        assert task["Resource"] == "arn:aws:states:::dynamodb:putItem"
        assert task["Parameters"]["TableName"] == "panic-audit"
        item = task["Parameters"]["Item"]
        assert item["status"] == {"S": "AUTO_ACTIONED"}
        assert item["level"] == {"S.$": "$.level"} and item["entity_id"] == {"S.$": "$.entity_id"}


@pytest.mark.parametrize("level", ENDPOINTS)
@pytest.mark.parametrize("invalid", ["real_id", "wrong_schema", "nonfinite", "forged_score", "unsigned"])
def test_invalid_demo_observations_never_reach_aws(action, level, invalid):
    module, runtime, steps = action
    data = payload(level)
    if invalid == "real_id":
        data["entity_id"] = f"real-{level}-1"
    elif invalid == "wrong_schema":
        data["features"] = dict.fromkeys(schema("row" if level != "row" else "col"), 0)
    elif invalid == "nonfinite":
        data["features"]["temp"] = float("nan")
    elif invalid == "forged_score":
        data["score"] = 0.999
    event = {"requestContext": {} if invalid == "unsigned" else SIGNED, "body": json.dumps(data)}
    assert module.handler(event, None)["statusCode"] in (400, 403)
    runtime.invoke_endpoint.assert_not_called()
    steps.start_execution.assert_not_called()


@pytest.mark.parametrize("level", ("row", "col"))
def test_missing_level_configuration_fails_without_bank_fallback(action, monkeypatch, level):
    module, runtime, steps = action
    monkeypatch.delenv("ADDITIONAL_MODELS")
    assert invoke(module, payload(level))["statusCode"] == 503
    runtime.invoke_endpoint.assert_not_called()
    steps.start_execution.assert_not_called()


@pytest.mark.parametrize("level", ENDPOINTS)
def test_prediction_failure_never_starts_a_workflow(action, level):
    module, runtime, steps = action
    runtime.invoke_endpoint.side_effect = ReadTimeoutError(endpoint_url="https://example.invalid")
    assert invoke(module, payload(level))["statusCode"] == 503
    steps.start_execution.assert_not_called()


@pytest.mark.parametrize("level", ENDPOINTS)
def test_retry_uses_identical_execution_identity_and_reports_duplicates(action, level):
    module, _, steps = action
    assert invoke(module, payload(level))["statusCode"] == 202
    first = steps.start_execution.call_args.kwargs.copy()
    steps.start_execution.side_effect = ClientError({"Error": {"Code": "ExecutionAlreadyExists"}}, "StartExecution")
    assert invoke(module, payload(level))["statusCode"] == 409
    assert steps.start_execution.call_args.kwargs == first


@pytest.fixture
def client(monkeypatch):
    for key in ("DEMO_PASSWORD", "PANIC_HOSTED_DEMO_ACTIONS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PANIC_LOCAL_DEMO_ACTIONS", "1")
    monkeypatch.setenv("AWS_PROFILE", "test")
    monkeypatch.setitem(_usage, "calls", deque())
    monkeypatch.setitem(_usage, "starts", deque())
    return app.test_client()


def install_action_transport(monkeypatch, module):
    def send(data):
        result = invoke(module, data)
        return result["statusCode"], json.loads(result["body"])

    monkeypatch.setitem(app.config, "DEMO_ACTION_SEND", send)
    monkeypatch.setitem(app.config, "MODEL_PREDICTOR", lambda _: pytest.fail("action silently fell back to scoring"))


@pytest.mark.parametrize("level", ENDPOINTS)
def test_replay_submits_server_features_and_returns_execution_receipt(client, monkeypatch, action, level):
    module, _, steps = action
    install_action_transport(monkeypatch, module)
    response = client.post("/api/replay", json={"snapshots": [observation(level)]},
                           headers={"Origin": "http://localhost"})
    assert response.status_code == 200
    reading = response.get_json()["readings"][0]
    assert (reading["source"], reading["action_status"], reading["model_version"]) == ("aws", "STARTED", 1)
    assert reading["execution_arn"].startswith(f"execution:demo-{level}-")
    assert reading["threshold"] == THRESHOLDS[level]
    assert json.loads(steps.start_execution.call_args.kwargs["input"])["level"] == level


def test_mixed_replay_batch_starts_all_three_existing_branches(client, monkeypatch, action):
    module, _, steps = action
    install_action_transport(monkeypatch, module)
    response = client.post("/api/replay", json={"snapshots": [observation(level) for level in ENDPOINTS]},
                           headers={"Origin": "http://localhost"})
    assert response.status_code == 200
    assert [json.loads(call.kwargs["input"])["level"] for call in steps.start_execution.call_args_list] == list(ENDPOINTS)


def test_all_observation_ids_are_validated_before_first_action(client, monkeypatch, action):
    module, runtime, steps = action
    install_action_transport(monkeypatch, module)
    invalid = observation("col")
    del invalid["event_time"]
    response = client.post("/api/replay", json={"snapshots": [observation("row"), invalid]},
                           headers={"Origin": "http://localhost"})
    assert response.status_code == 400
    runtime.invoke_endpoint.assert_not_called()
    steps.start_execution.assert_not_called()


@pytest.mark.parametrize("level", ENDPOINTS)
def test_action_replay_requires_same_origin_for_every_level(client, monkeypatch, action, level):
    module, runtime, steps = action
    install_action_transport(monkeypatch, module)
    response = client.post("/api/replay", json={"snapshots": [observation(level)]},
                           headers={"Origin": "https://another.example"})
    assert response.status_code == 403
    runtime.invoke_endpoint.assert_not_called()
    steps.start_execution.assert_not_called()


@pytest.mark.parametrize("result", [None, {"level": "row", "score": 0.99, "threshold": 0.96,
                                         "model_version": "1", "alert": True, "status": "STARTED"}])
def test_invalid_action_response_does_not_claim_row_workflow_started(client, monkeypatch, result):
    monkeypatch.setitem(app.config, "DEMO_ACTION_SEND", lambda _: (202, result))
    response = client.post("/api/replay", json={"snapshots": [observation("row")]},
                           headers={"Origin": "http://localhost"})
    assert response.status_code == 502 and "readings" not in response.get_json()


def test_hosted_batch_respects_shared_start_budget_before_aws_calls(client, monkeypatch, action):
    module, runtime, steps = action
    install_action_transport(monkeypatch, module)
    monkeypatch.delenv("PANIC_LOCAL_DEMO_ACTIONS")
    monkeypatch.setenv("PANIC_HOSTED_DEMO_ACTIONS", "1")
    monkeypatch.setenv("PANIC_API_URL", "https://abc.execute-api.us-east-1.amazonaws.com")
    monkeypatch.setenv("DEMO_PASSWORD", "test-password")
    monkeypatch.setenv("DEMO_MAX_STARTS_PER_HOUR", "1")
    assert client.post("/login", data={"password": "test-password"}).status_code == 302
    response = client.post("/api/replay", json={"snapshots": [observation("row"), observation("col")]},
                           headers={"Origin": "http://localhost"})
    assert response.status_code == 429
    runtime.invoke_endpoint.assert_not_called()
    steps.start_execution.assert_not_called()


def test_demo_action_deployment_supplies_all_model_configurations():
    source = (ROOT / "infra/terraform/modules/predict/main.tf").read_text()
    action = source.split('resource "aws_lambda_function" "demo_action"', 1)[1]
    assert "ADDITIONAL_MODELS = jsonencode(local.additional_models)" in action
    policy = json.loads((ROOT / "infra/iam/lambda-demo-action-policy.json").read_text())
    endpoints = next(s["Resource"] for s in policy["Statement"] if s["Action"] == "sagemaker:InvokeEndpoint")
    assert set(endpoints) == {f"arn:aws:sagemaker:us-east-1:701145280839:endpoint/{name}" for name in ENDPOINTS.values()}
