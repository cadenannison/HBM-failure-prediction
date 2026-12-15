"""Offline coverage for all three on-demand models and the app's real-score replay."""

import base64
import csv
import io
import json
from unittest.mock import Mock

import boto3
import pytest
from botocore.exceptions import ReadTimeoutError

from app.app import app, replay_features
from app.bank_scoring import InvalidPrediction, MODEL_FEATURES, score_model
from conftest import DATA, ROOT, load


THRESHOLDS = {"bank": 0.98, "row": 0.96, "col": 0.95}
ENDPOINTS = {"bank": "panic-bank-demo", "row": "panic-row", "col": "panic-col"}


def schema(level):
    definitions = json.loads((ROOT / f"infra/featurestore/panic-{level}-features.json").read_text())
    return [f["FeatureName"] for f in definitions["FeatureDefinitions"] if f["FeatureType"] == "Fractional"]


@pytest.fixture
def prediction(monkeypatch):
    for key, value in {
        "ENDPOINT_NAME": ENDPOINTS["bank"],
        "FEATURE_NAMES": json.dumps(schema("bank")),
        "MODEL_VERSION": "7",
        "THRESHOLD": str(THRESHOLDS["bank"]),
        "ADDITIONAL_MODELS": json.dumps({
            level: {"endpoint_name": ENDPOINTS[level], "feature_names": schema(level),
                    "threshold": THRESHOLDS[level]} for level in ("row", "col")
        }),
    }.items():
        monkeypatch.setenv(key, value)
    runtime = Mock()
    monkeypatch.setattr(boto3, "client", Mock(return_value=runtime))
    return load("lambdas/predict/app.py", "multilevel_predict").handler, runtime


@pytest.fixture
def client(monkeypatch):
    for key in ("DEMO_PASSWORD", "PANIC_LOCAL_DEMO_ACTIONS", "PANIC_HOSTED_DEMO_ACTIONS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delitem(app.config, "BANK_PREDICTOR", raising=False)
    return app.test_client()


@pytest.mark.parametrize("level", ENDPOINTS)
def test_model_features_match_feature_store_and_training_order(level):
    with (DATA / f"processed_data/data_for_{level}-level_prediction.csv").open() as table:
        columns = next(csv.reader(table))[:-1]
    assert list(MODEL_FEATURES[level]) == schema(level) == [c.lower().replace(" ", "_") for c in columns]


@pytest.mark.parametrize("level", ENDPOINTS)
@pytest.mark.parametrize("above", [False, True])
def test_lambda_routes_each_level_in_training_order_with_its_threshold(prediction, level, above):
    handler, runtime = prediction
    features = {name: i for i, name in enumerate(schema(level))}
    score = THRESHOLDS[level] if above else THRESHOLDS[level] - 0.001
    runtime.invoke_endpoint.return_value = {"Body": io.BytesIO(str(score).encode())}
    payload = {"level": level, "features": dict(reversed(list(features.items())))}
    result = handler({"body": base64.b64encode(json.dumps(payload).encode()).decode(),
                      "isBase64Encoded": True}, None)
    assert result["statusCode"] == 200
    assert json.loads(result["body"]) == {
        "level": level, "score": score, "threshold": THRESHOLDS[level], "alert": above, "model_version": 7,
    }
    runtime.invoke_endpoint.assert_called_once_with(
        EndpointName=ENDPOINTS[level], ContentType="text/csv",
        Body=",".join(str(v) for v in features.values()).encode(),
    )


@pytest.mark.parametrize("level", ENDPOINTS)
@pytest.mark.parametrize("invalid", ["missing", "extra", "nonfinite", "boolean", "other_schema"])
def test_lambda_rejects_invalid_snapshots_without_inference(prediction, level, invalid):
    handler, runtime = prediction
    features = dict.fromkeys(schema(level), 1)
    if invalid == "missing":
        features.pop("temp")
    elif invalid == "extra":
        features["failed_next_hour"] = 1
    elif invalid == "other_schema":
        features = dict.fromkeys(schema("bank" if level != "bank" else "row"), 1)
    else:
        features["temp"] = float("nan") if invalid == "nonfinite" else True
    result = handler({"body": json.dumps({"level": level, "features": features})}, None)
    assert result["statusCode"] == 400
    runtime.invoke_endpoint.assert_not_called()


@pytest.mark.parametrize("level", ["column", "server", None, [], {}])
def test_lambda_rejects_unsupported_levels(prediction, level):
    handler, runtime = prediction
    assert handler({"body": json.dumps({"level": level, "features": {}})}, None)["statusCode"] == 400
    runtime.invoke_endpoint.assert_not_called()


@pytest.mark.parametrize("level", ENDPOINTS)
def test_lambda_endpoint_errors_and_invalid_scores_do_not_return_fake_predictions(prediction, level):
    handler, runtime = prediction
    event = {"body": json.dumps({"level": level, "features": dict.fromkeys(schema(level), 0)})}
    runtime.invoke_endpoint.return_value = {"Body": io.BytesIO(b"nan")}
    assert handler(event, None)["statusCode"] == 502
    runtime.invoke_endpoint.side_effect = ReadTimeoutError(endpoint_url="https://example.invalid")
    assert handler(event, None)["statusCode"] == 503


@pytest.mark.parametrize("scenario,level", [
    ("bank", "bank"), ("row", "row"), ("column", "col"), ("miss", "bank"), ("false-alarm", "col"),
])
def test_replay_calls_matching_lambda_model_and_preserves_simulated_outcomes(
        client, monkeypatch, prediction, scenario, level):
    handler, runtime = prediction
    sent = []

    def transport(payload):
        sent.append(payload)
        runtime.invoke_endpoint.return_value = {"Body": io.BytesIO(b"0.123")}
        response = handler({"body": json.dumps(payload)}, None)
        assert response["statusCode"] == 200
        return json.loads(response["body"])

    monkeypatch.setitem(app.config, "MODEL_PREDICTOR", transport)
    response = client.post("/api/replay", json={"snapshots": [{"scenario": scenario, "hour": 5}]})
    assert response.status_code == 200
    reading = response.get_json()["readings"][0]
    assert (reading["score"], reading["threshold"], reading["model_version"], reading["source"]) == (
        0.123, THRESHOLDS[level], 7, "aws")
    assert reading["level"] == ("column" if level == "col" else level)
    assert reading["finished"] is True and reading["failure"] == (scenario != "false-alarm")
    assert sent == [{"level": level, "features": replay_features(scenario, 5)}]
    assert set(sent[0]["features"]) == set(schema(level))
    assert set(sent[0]) == {"level", "features"}
    assert runtime.invoke_endpoint.call_args.kwargs["EndpointName"] == ENDPOINTS[level]


@pytest.mark.parametrize("scenario", ["bank", "row", "column", "miss", "false-alarm"])
def test_replay_stops_on_prediction_failure(client, monkeypatch, scenario):
    def unavailable(payload):
        raise ConnectionError("offline")

    monkeypatch.setitem(app.config, "MODEL_PREDICTOR", unavailable)
    response = client.post("/api/replay", json={"snapshots": [{"scenario": scenario, "hour": 0}]})
    assert response.status_code == 503 and "readings" not in response.get_json()


@pytest.mark.parametrize("level", ENDPOINTS)
@pytest.mark.parametrize("change", [{"level": "server"}, {"score": float("nan")}, {"threshold": -1},
                                   {"alert": False}, {"model_version": True}])
def test_app_rejects_invalid_or_mismatched_prediction(level, change):
    result = {"level": level, "score": 0.99, "threshold": 0.9, "alert": True, "model_version": 1}
    result.update(change)
    with pytest.raises(InvalidPrediction):
        score_model(level, dict.fromkeys(schema(level), 0), lambda _: result)


def test_row_and_column_still_only_score_in_bank_action_mode(client, monkeypatch):
    monkeypatch.setenv("PANIC_LOCAL_DEMO_ACTIONS", "1")
    monkeypatch.setenv("AWS_PROFILE", "test")
    monkeypatch.setitem(app.config, "DEMO_ACTION_SEND", lambda _: pytest.fail("row/col started a workflow"))
    monkeypatch.setitem(app.config, "MODEL_PREDICTOR", lambda payload: {
        "level": payload["level"], "score": 0.99, "threshold": 0.95, "alert": True, "model_version": 7,
    })
    response = client.post("/api/replay", json={"snapshots": [
        {"scenario": "row", "hour": 2}, {"scenario": "column", "hour": 2},
    ]})
    assert response.status_code == 200
    assert all(r["source"] == "aws" and "action_status" not in r for r in response.get_json()["readings"])


def test_all_replay_hours_have_exact_finite_schemas_and_consistent_counts():
    for scenario in ("bank", "row", "column", "miss", "false-alarm"):
        level = {"column": "col", "false-alarm": "col", "miss": "bank"}.get(scenario, scenario)
        for hour in range(6):
            features = replay_features(scenario, hour)
            assert set(features) == set(schema(level))
            assert features["all_cell"] == sum(features[f"{kind}_cell"] for kind in ("ce", "uer", "ueo"))
            if level != "bank":
                assert features[f"all_{level}_cell_number"] == sum(
                    features[f"{kind}_{level}_cell_number"] for kind in ("ce", "uer", "ueo"))


def test_deployment_configuration_and_policy_cover_all_three_models():
    statements = json.loads((ROOT / "infra/iam/lambda-predict-policy.json").read_text())["Statement"]
    endpoints = set()
    for statement in statements:
        if statement["Effect"] == "Allow" and "sagemaker:InvokeEndpoint" in statement["Action"]:
            resources = statement["Resource"]
            endpoints.update([resources] if isinstance(resources, str) else resources)
    assert endpoints == {f"arn:aws:sagemaker:us-east-1:701145280839:endpoint/{e}" for e in ENDPOINTS.values()}
    module = (ROOT / "infra/terraform/modules/predict/main.tf").read_text()
    main = (ROOT / "infra/terraform/environments/dev/main.tf").read_text()
    assert "ADDITIONAL_MODELS = jsonencode(local.additional_models)" in module
    assert 'infra/featurestore/panic-${level}-features.json' in module
    assert 'for level in ["row", "col"]' in main
    assert 'endpoint_name = "panic-${level}"' in main
    assert "var.model_thresholds[tostring(var.live_model_version)][level]" in main
