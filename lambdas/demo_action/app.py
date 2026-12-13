"""Prepare a demo bank approval from a fresh server-side prediction.

This Lambda is not wired to an API or deployed. Demo identities are kept separate
from real fleet entities. A valid IAM-authenticated caller is required.
"""

import hashlib
import json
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
runtime = boto3.client("sagemaker-runtime", config=Config(connect_timeout=3, read_timeout=19, retries={"total_max_attempts": 1}))
stepfunctions = boto3.client("stepfunctions", config=Config(connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 1}))


def response(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def validate(raw):
    if not isinstance(raw, dict) or set(raw) != {"entity_id", "server_id", "event_time", "features"}:
        raise ValueError("Expected demo bank identity, server, observation time and features.")
    for field, prefix in (("entity_id", "demo-bank-"), ("server_id", "demo-server-")):
        value = raw[field]
        if not isinstance(value, str) or not re.fullmatch(re.escape(prefix) + r"[A-Za-z0-9_-]{1,128}", value):
            raise ValueError(f"Invalid {field} for a demo action.")
    try:
        timestamp = datetime.strptime(raw["event_time"], "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError) as error:
        raise ValueError("event_time must be a UTC timestamp.") from error
    if timestamp.strftime("%Y-%m-%dT%H:%M:%SZ") != raw["event_time"]:
        raise ValueError("event_time must be a UTC timestamp.")
    features = raw["features"]
    if not isinstance(features, dict) or set(features) != set(FEATURES):
        raise ValueError("Expected exactly the bank feature fields.")
    for value in features.values():
        try:
            valid = type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError("Bank feature values must be finite numbers.")
    return raw


def handler(event, context):
    caller = (event.get("requestContext", {}).get("authorizer", {}).get("iam", {}) or {}).get("userArn")
    if not isinstance(caller, str) or not caller:
        return response(403, {"error": "authenticated AWS caller required"})
    try:
        data = validate(json.loads(event.get("body") or ""))
    except (ValueError, TypeError):
        return response(400, {"error": "Invalid demo bank action request."})
    try:
        endpoint = os.environ["ENDPOINT_NAME"]
        state_machine = os.environ["STATE_MACHINE_ARN"]
        version = os.environ["MODEL_VERSION"]
        threshold = float(os.environ["BANK_THRESHOLD"])
        if not endpoint or not state_machine or not version.isdigit() or int(version) < 1 or not 0 < threshold < 1:
            raise ValueError("invalid action configuration")
    except (KeyError, ValueError):
        return response(503, {"error": "Demo action is not configured."})
    try:
        body = ",".join(str(data["features"][name]) for name in FEATURES).encode("ascii")
        prediction = runtime.invoke_endpoint(EndpointName=endpoint, ContentType="text/csv", Body=body)
        stream = prediction["Body"]
        try:
            score = float(stream.read())
        finally:
            stream.close()
        if not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError("invalid model response")
    except (BotoCoreError, ClientError, KeyError, TypeError, ValueError):
        return response(503, {"error": "Bank prediction is unavailable."})
    if score < threshold:
        return response(200, {"alert": False, "score": score, "threshold": threshold, "model_version": version})
    key = f"{data['entity_id']}\0{data['event_time']}".encode("utf-8")
    name = "demo-bank-" + hashlib.sha256(key).hexdigest()[:48]
    payload = {"entity_id": data["entity_id"], "event_time": data["event_time"], "server_id": data["server_id"],
               "level": "bank", "score": str(score), "threshold": str(threshold), "model_version": version}
    try:
        result = stepfunctions.start_execution(stateMachineArn=state_machine, name=name,
                                               input=json.dumps(payload, sort_keys=True, separators=(",", ":")))
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "ExecutionAlreadyExists":
            return response(409, {"error": "An action for this demo bank observation already exists."})
        return response(503, {"error": "Demo action is unavailable."})
    except BotoCoreError:
        return response(503, {"error": "Demo action is unavailable."})
    return response(202, {"alert": True, "score": score, "threshold": threshold, "model_version": version,
                          "execution_arn": result["executionArn"], "status": "STARTED"})
