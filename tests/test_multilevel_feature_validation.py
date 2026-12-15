"""Main's level routing retains training/hourly feature rules at every ingress."""

import io
import json
from unittest.mock import Mock

import boto3
import pytest

from conftest import ROOT, load

client = load("app/bank_scoring.py", "multilevel_validation_client")
prep = load("ml/prep.py", "multilevel_validation_prep")
THRESHOLDS = {"bank": 0.98, "row": 0.96, "col": 0.95}
ENDPOINTS = {"bank": "panic-bank-demo", "row": "panic-row", "col": "panic-col"}
SIGNED = {"authorizer": {"iam": {"userArn": "arn:aws:iam::701145280839:user/test"}}}


@pytest.fixture
def services(monkeypatch):
    runtime, steps = Mock(), Mock()
    clients = {"sagemaker-runtime": runtime, "stepfunctions": steps}
    monkeypatch.setattr(boto3, "client", lambda service, **kwargs: clients[service])
    for key, value in {
        "ENDPOINT_NAME": ENDPOINTS["bank"], "FEATURE_NAMES": json.dumps(client.BANK_FEATURES),
        "MODEL_VERSION": "7", "THRESHOLD": str(THRESHOLDS["bank"]),
        "BANK_THRESHOLD": str(THRESHOLDS["bank"]), "STATE_MACHINE_ARN": "existing-actions",
        "ADDITIONAL_MODELS": json.dumps({
            level: {"endpoint_name": ENDPOINTS[level], "feature_names": client.MODEL_FEATURES[level],
                    "threshold": THRESHOLDS[level]} for level in ("row", "col")
        }),
    }.items():
        monkeypatch.setenv(key, value)
    runtime.invoke_endpoint.side_effect = lambda **kwargs: {"Body": io.BytesIO(b"0.99")}
    steps.start_execution.return_value = {"executionArn": "execution:test"}
    return (load("lambdas/predict/app.py", "multilevel_validation_predict"),
            load("lambdas/demo_action/app.py", "multilevel_validation_action"), runtime, steps)


def observation(level, features):
    return {"entity_id": f"demo-{level}-validation", "server_id": "demo-server-validation",
            "event_time": "2026-12-15T12:00:00Z", "features": features}


@pytest.mark.parametrize("level", THRESHOLDS)
def test_schemas_keep_training_and_feature_store_order(level):
    columns = [name.lower().replace(" ", "_") for name in prep.COLUMNS[level][:-1]]
    definition = json.loads((ROOT / f"infra/featurestore/panic-{level}-features.json").read_text())
    schema = [field["FeatureName"] for field in definition["FeatureDefinitions"] if field["FeatureType"] == "Fractional"]
    assert list(client.MODEL_FEATURES[level]) == columns == schema


@pytest.mark.parametrize("level", THRESHOLDS)
@pytest.mark.parametrize("value", [0, 0.5, 20])
def test_valid_client_requests_route_to_each_endpoint_and_action(services, level, value):
    prediction, action, runtime, steps = services
    features = {name: index for index, name in enumerate(client.MODEL_FEATURES[level])}
    for name in ("peak_power", "aver_power", "temp"):
        features[name] = value
    # Deliberately reverse the incoming keys to verify the trained CSV order.
    features = dict(reversed(list(features.items())))

    def transport(payload):
        result = prediction.handler({"body": json.dumps(payload)}, None)
        assert result["statusCode"] == 200
        return json.loads(result["body"])

    result = client.score_model(level, features, transport)
    assert result == {"level": level, "score": 0.99, "threshold": THRESHOLDS[level],
                      "alert": True, "model_version": 7}
    runtime.invoke_endpoint.assert_called_once_with(
        EndpointName=ENDPOINTS[level], ContentType="text/csv",
        Body=",".join(str(features[name]) for name in client.MODEL_FEATURES[level]).encode(),
    )
    runtime.reset_mock()
    response = action.handler({"requestContext": SIGNED, "body": json.dumps(observation(level, features))}, None)
    assert response["statusCode"] == 202
    receipt = json.loads(response["body"])
    assert (receipt["level"], receipt["threshold"], receipt["status"]) == (level, THRESHOLDS[level], "STARTED")
    runtime.invoke_endpoint.assert_called_once_with(
        EndpointName=ENDPOINTS[level], ContentType="text/csv",
        Body=",".join(str(features[name]) for name in client.MODEL_FEATURES[level]).encode(),
    )
    started = steps.start_execution.call_args.kwargs
    assert started["stateMachineArn"] == "existing-actions"
    assert started["name"].startswith(f"demo-{level}-")
    assert json.loads(started["input"])["level"] == level


@pytest.mark.parametrize("level", THRESHOLDS)
@pytest.mark.parametrize("name,value", [
    ("temp", -0.1), ("temp", 20.01), ("peak_power", 21), ("aver_power", -1),
    ("ce_cell", -1), ("uer_row", 0.5), ("sid_0", -1), ("sid_1", 0.5),
    ("temp", float("nan")), ("temp", float("inf")), ("temp", True),
])
def test_invalid_values_are_rejected_before_transport_inference_or_actions(services, level, name, value):
    prediction, action, runtime, steps = services
    features = dict.fromkeys(client.MODEL_FEATURES[level], 1)
    features[name] = value
    transport = Mock()
    with pytest.raises(ValueError):
        client.score_model(level, features, transport)
    transport.assert_not_called()
    assert prediction.handler({"body": json.dumps({"level": level, "features": features})}, None)["statusCode"] == 400
    assert action.handler({"requestContext": SIGNED,
                           "body": json.dumps(observation(level, features))}, None)["statusCode"] == 400
    runtime.invoke_endpoint.assert_not_called()
    steps.start_execution.assert_not_called()
    values = [str(features[name]) for name in client.MODEL_FEATURES[level]] + ["1"]
    assert prep.row_error(values, level) is not None


@pytest.mark.parametrize("level", ["row", "col"])
@pytest.mark.parametrize("kind", ["numtype", "ce", "uer", "ueo", "all"])
@pytest.mark.parametrize("value", [-1, 0.5])
def test_new_level_specific_counts_follow_the_same_validation(services, level, kind, value):
    name = "numtype" if kind == "numtype" else f"{kind}_{level}_cell_number"
    test_invalid_values_are_rejected_before_transport_inference_or_actions(services, level, name, value)


def test_legacy_bank_helpers_keep_the_existing_request_and_response(services):
    features = dict.fromkeys(client.BANK_FEATURES, 1)
    expected = {"level": "bank", "score": 0.99, "threshold": 0.98, "alert": True, "model_version": 7}
    transport = Mock(return_value=expected)
    assert client.bank_payload(features) == {"level": "bank", "features": features}
    assert client.score_bank(features, transport) == expected
    transport.assert_called_once_with({"level": "bank", "features": features})
