import base64
import io
import json
from unittest.mock import Mock

import boto3
import pytest
from botocore.exceptions import ReadTimeoutError

from conftest import DATA, ROOT, load


@pytest.fixture
def prediction(monkeypatch):
    definitions = json.loads((ROOT / "infra/featurestore/panic-bank-features.json").read_text())
    names = [f["FeatureName"] for f in definitions["FeatureDefinitions"] if f["FeatureType"] == "Fractional"]
    for key, value in {
        "ENDPOINT_NAME": "panic-bank-demo",
        "FEATURE_NAMES": json.dumps(names),
        "MODEL_VERSION": "4",
        "THRESHOLD": "0.98",
    }.items():
        monkeypatch.setenv(key, value)
    runtime = Mock()
    monkeypatch.setattr(boto3, "client", Mock(return_value=runtime))
    handler = load("lambdas/predict/app.py", "predict_api").handler
    return handler, runtime, {name: index for index, name in enumerate(names)}


def test_scores_csv_in_trained_feature_order(prediction):
    handler, runtime, features = prediction
    training_table = DATA / "processed_data/data_for_bank-level_prediction.csv"
    with training_table.open() as data:
        columns = data.readline().strip().split(",")[:-1]
    assert list(features) == [col.lower().replace(" ", "_") for col in columns]

    runtime.invoke_endpoint.return_value = {"Body": io.BytesIO(b"0.985\n")}
    payload = {"level": "bank", "features": dict(reversed(list(features.items())))}
    body = base64.b64encode(json.dumps(payload).encode()).decode()
    result = handler({"body": body, "isBase64Encoded": True}, None)

    assert result["statusCode"] == 200
    assert json.loads(result["body"]) == {
        "level": "bank", "score": 0.985, "threshold": 0.98, "alert": True, "model_version": 4,
    }
    runtime.invoke_endpoint.assert_called_once_with(
        EndpointName="panic-bank-demo", ContentType="text/csv", Body=b",".join(str(v).encode() for v in features.values()),
    )


@pytest.mark.parametrize("invalid", ["missing", "extra", "nonfinite", "boolean", "wrong_level"])
def test_rejects_bad_requests_before_inference(prediction, invalid):
    handler, runtime, features = prediction
    payload = {"level": "bank", "features": features}
    if invalid == "wrong_level":
        payload["level"] = "row"
    elif invalid == "missing":
        features.pop("temp")
    elif invalid == "extra":
        features["failed_next_hour"] = 1
    else:
        features["temp"] = float("nan") if invalid == "nonfinite" else True

    assert handler({"body": json.dumps(payload)}, None)["statusCode"] == 400
    runtime.invoke_endpoint.assert_not_called()


def test_timeouts_and_invalid_scores_are_distinct(prediction):
    handler, runtime, features = prediction
    event = {"body": json.dumps({"level": "bank", "features": features})}
    runtime.invoke_endpoint.return_value = {"Body": io.BytesIO(b"nan")}
    assert handler(event, None)["statusCode"] == 502

    runtime.invoke_endpoint.side_effect = ReadTimeoutError(endpoint_url="https://example.invalid")
    assert handler(event, None)["statusCode"] == 503
