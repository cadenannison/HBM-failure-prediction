"""Score one bank feature snapshot through the PANIC demo endpoint."""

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
    if not isinstance(payload, dict) or payload.get("level") != "bank":
        raise ValueError("level must be bank")

    features = payload.get("features")
    if not isinstance(features, dict) or features.keys() != set(FEATURE_NAMES):
        raise ValueError("features must contain exactly the bank model's input fields")

    row = []
    for name in FEATURE_NAMES:
        value = features[name]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number")
        row.append(str(value))
    return ",".join(row).encode("ascii")


def handler(event, context):
    try:
        body = model_input(event)
    except json.JSONDecodeError:
        return response(400, {"error": "Request body must be JSON"})
    except (TypeError, UnicodeError, OverflowError):
        return response(400, {"error": "Invalid request body or feature value"})
    except ValueError as error:
        return response(400, {"error": str(error)})

    try:
        prediction = RUNTIME.invoke_endpoint(EndpointName=ENDPOINT, ContentType="text/csv", Body=body)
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
        "level": "bank",
        "score": score,
        "threshold": THRESHOLD,
        "alert": score >= THRESHOLD,
        "model_version": MODEL_VERSION,
    })
