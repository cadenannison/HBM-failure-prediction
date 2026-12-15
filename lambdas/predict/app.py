"""Score one bank, row or column snapshot through its configured PANIC endpoint."""

import base64
import json
import logging
import math
import os

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


LOGGER = logging.getLogger(__name__)
ENDPOINT = os.environ["ENDPOINT_NAME"]
FEATURE_NAMES = tuple(json.loads(os.environ["FEATURE_NAMES"]))
MODEL_VERSION = int(os.environ["MODEL_VERSION"])
THRESHOLD = float(os.environ["THRESHOLD"])
MODELS = {
    "bank": {"endpoint_name": ENDPOINT, "feature_names": FEATURE_NAMES, "threshold": THRESHOLD},
    **json.loads(os.environ.get("ADDITIONAL_MODELS", "{}")),
}
RUNTIME = boto3.client(
    "sagemaker-runtime",
    config=Config(connect_timeout=3, read_timeout=22, retries={"total_max_attempts": 1}),
)


def response(status, body):
    return {"statusCode": status, "headers": {"content-type": "application/json"}, "body": json.dumps(body)}


def model_input(event):
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw, validate=True)
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("level") not in ("bank", "row", "col"):
        raise ValueError("level must be bank, row or col")
    level = payload["level"]
    if level not in MODELS:
        raise ValueError("Model level is not configured")
    model = MODELS[level]
    feature_names = model["feature_names"]

    features = payload.get("features")
    if not isinstance(features, dict) or features.keys() != set(feature_names):
        raise ValueError(f"features must contain exactly the {level} model's input fields")

    row = []
    for name in feature_names:
        value = features[name]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number")
        if name in {"peak_power", "aver_power", "temp"}:
            if not 0 <= value <= 20:
                raise ValueError(f"{name} must be between 0 and 20")
        elif value < 0 or value != int(value):
            raise ValueError(f"{name} must be a whole number >= 0")
        row.append(str(value))
    return level, model, ",".join(row).encode("ascii")


def handler(event, context):
    try:
        level, model, body = model_input(event)
    except json.JSONDecodeError:
        return response(400, {"error": "Request body must be JSON"})
    except (TypeError, UnicodeError, OverflowError):
        return response(400, {"error": "Invalid request body or feature value"})
    except ValueError as error:
        return response(400, {"error": str(error)})

    try:
        prediction = RUNTIME.invoke_endpoint(EndpointName=model["endpoint_name"], ContentType="text/csv", Body=body)
        stream = prediction["Body"]
        try:
            score = float(stream.read())
        finally:
            stream.close()
    except (BotoCoreError, ClientError) as error:
        LOGGER.warning("Prediction endpoint call failed: %s", type(error).__name__)
        return response(503, {"error": "Prediction endpoint unavailable"})
    except (KeyError, TypeError, ValueError):
        LOGGER.error("Prediction endpoint returned an invalid response")
        return response(502, {"error": "Invalid prediction response"})

    if not 0 <= score <= 1:
        LOGGER.error("Prediction endpoint returned a score outside [0, 1]")
        return response(502, {"error": "Invalid prediction response"})

    return response(200, {
        "level": level,
        "score": score,
        "threshold": model["threshold"],
        "alert": score >= model["threshold"],
        "model_version": MODEL_VERSION,
    })
