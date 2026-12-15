"""Score a demo observation and start the existing level-specific action workflow.

POST /demo/actions requires an IAM-authenticated caller and demo-only identities.
The workflow records automatic row/column actions and waits for bank approval.
"""

import hashlib
import json
import logging
import math
import os
import re
from datetime import datetime

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


FEATURES = (
    "peak_power", "aver_power", "temp", "ce_row", "ce_col", "ce_cell",
    "uer_row", "uer_col", "uer_cell", "ueo_row", "ueo_col", "ueo_cell",
    "all_row", "all_col", "all_cell", "sid_0", "sid_1",
)
MODEL_FEATURES = {"bank": FEATURES}
for _level in ("row", "col"):
    MODEL_FEATURES[_level] = FEATURES + ("numtype",) + tuple(
        f"{kind}_{_level}_cell_number" for kind in ("ce", "uer", "ueo", "all")
    )
LOGGER = logging.getLogger()
LOGGER.setLevel(logging.INFO)
runtime = boto3.client("sagemaker-runtime", config=Config(connect_timeout=3, read_timeout=19, retries={"total_max_attempts": 1}))
stepfunctions = boto3.client("stepfunctions", config=Config(connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 1}))


def response(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def demo_level(entity_id):
    """Derive the model level only from a validated demo component identifier."""
    if isinstance(entity_id, str):
        match = re.fullmatch(r"demo-(bank|row|col)-[A-Za-z0-9_-]{1,128}", entity_id)
        if match:
            return match[1]
    raise ValueError("Invalid entity_id for a demo action.")


def validate(raw):
    if not isinstance(raw, dict) or set(raw) != {"entity_id", "server_id", "event_time", "features"}:
        raise ValueError("Expected demo component identity, server, observation time and features.")
    level = demo_level(raw["entity_id"])
    server = raw["server_id"]
    if not isinstance(server, str) or not re.fullmatch(r"demo-server-[A-Za-z0-9_-]{1,128}", server):
        raise ValueError("Invalid server_id for a demo action.")
    try:
        timestamp = datetime.strptime(raw["event_time"], "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError) as error:
        raise ValueError("event_time must be a UTC timestamp.") from error
    if timestamp.strftime("%Y-%m-%dT%H:%M:%SZ") != raw["event_time"]:
        raise ValueError("event_time must be a UTC timestamp.")
    features = raw["features"]
    if not isinstance(features, dict) or set(features) != set(MODEL_FEATURES[level]):
        raise ValueError(f"Expected exactly the {level} feature fields.")
    for name, value in features.items():
        try:
            valid = type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError("Feature values must be finite numbers.")
        if name in {"peak_power", "aver_power", "temp"}:
            if not 0 <= value <= 20:
                raise ValueError(f"{name} must be between 0 and 20")
        elif value < 0 or value != int(value):
            raise ValueError(f"{name} must be a whole number >= 0")
    return raw


def handler(event, context):
    caller = (event.get("requestContext", {}).get("authorizer", {}).get("iam", {}) or {}).get("userArn")
    if not isinstance(caller, str) or not caller:
        return response(403, {"error": "authenticated AWS caller required"})
    try:
        data = validate(json.loads(event.get("body") or ""))
    except (ValueError, TypeError):
        return response(400, {"error": "Invalid demo action request."})
    level = demo_level(data["entity_id"])
    try:
        if level == "bank":
            endpoint = os.environ["ENDPOINT_NAME"]
            threshold = float(os.environ["BANK_THRESHOLD"])
        else:
            model = json.loads(os.environ["ADDITIONAL_MODELS"])[level]
            endpoint = model["endpoint_name"]
            threshold = float(model["threshold"])
            if tuple(model["feature_names"]) != MODEL_FEATURES[level]:
                raise ValueError("invalid feature order")
        state_machine = os.environ["STATE_MACHINE_ARN"]
        version = os.environ["MODEL_VERSION"]
        if (not isinstance(endpoint, str) or not endpoint or not state_machine
                or not version.isdigit() or int(version) < 1 or not 0 < threshold < 1):
            raise ValueError("invalid action configuration")
    except (KeyError, TypeError, ValueError) as error:
        LOGGER.error("demo action not configured for level=%s: %r", level, error)
        return response(503, {"error": "Demo action is not configured."})
    try:
        body = ",".join(str(data["features"][name]) for name in MODEL_FEATURES[level]).encode("ascii")
        prediction = runtime.invoke_endpoint(EndpointName=endpoint, ContentType="text/csv", Body=body)
        stream = prediction["Body"]
        try:
            score = float(stream.read())
        finally:
            stream.close()
        if not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError("invalid model response")
    except (BotoCoreError, ClientError, KeyError, TypeError, ValueError) as error:
        # Logged so a cold endpoint, a timeout and an access-denied error can be told apart; the caller sees one message.
        LOGGER.error("prediction failed level=%s endpoint=%s: %r", level, endpoint, error)
        return response(503, {"error": "Prediction is unavailable."})
    if score < threshold:
        return response(200, {"level": level, "alert": False, "score": score,
                              "threshold": threshold, "model_version": version})
    key = f"{data['entity_id']}\0{data['event_time']}".encode("utf-8")
    name = f"demo-{level}-" + hashlib.sha256(key).hexdigest()[:48]
    payload = {"entity_id": data["entity_id"], "event_time": data["event_time"], "server_id": data["server_id"],
               "level": level, "score": str(score), "threshold": str(threshold), "model_version": version}
    try:
        result = stepfunctions.start_execution(stateMachineArn=state_machine, name=name,
                                               input=json.dumps(payload, sort_keys=True, separators=(",", ":")))
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "ExecutionAlreadyExists":
            return response(409, {"error": "An action for this demo observation already exists."})
        LOGGER.error("start_execution failed level=%s: %r", level, error)
        return response(503, {"error": "Demo action is unavailable."})
    except BotoCoreError as error:
        LOGGER.error("start_execution failed level=%s: %r", level, error)
        return response(503, {"error": "Demo action is unavailable."})
    return response(202, {"level": level, "alert": True, "score": score, "threshold": threshold, "model_version": version,
                          "execution_arn": result["executionArn"], "status": "STARTED"})
