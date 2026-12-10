"""The operator API (lambdas/api) and the approval endpoint (lambdas/decide)."""
import json

import boto3
import pytest

from conftest import load

TABLE = "panic-audit"


@pytest.fixture
def table(aws, monkeypatch):
    monkeypatch.setenv("TABLE", TABLE)
    monkeypatch.setenv("BUCKET", "panic-test")
    boto3.client("s3").create_bucket(Bucket="panic-test")
    ddb = boto3.client("dynamodb")
    ddb.create_table(TableName=TABLE, BillingMode="PAY_PER_REQUEST",
                     AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("entity_id", "event_time", "status")],
                     KeySchema=[{"AttributeName": "entity_id", "KeyType": "HASH"}, {"AttributeName": "event_time", "KeyType": "RANGE"}],
                     GlobalSecondaryIndexes=[{"IndexName": "status-index", "Projection": {"ProjectionType": "ALL"},
                                              "KeySchema": [{"AttributeName": "status", "KeyType": "HASH"},
                                                            {"AttributeName": "event_time", "KeyType": "RANGE"}]}])
    ddb.put_item(TableName=TABLE, Item={"entity_id": {"S": "bank-1"}, "event_time": {"S": "2026-12-02T03:00:00Z"},
                                        "status": {"S": "PENDING_APPROVAL"}, "level": {"S": "bank"},
                                        "score": {"N": "0.99"}, "task_token": {"S": "SECRET-TOKEN"}})
    return ddb


def test_api_never_exposes_workflow_tokens(table):
    api = load("lambdas/api/app.py", "api_app")
    res = api.handler({"routeKey": "GET /alerts", "queryStringParameters": {"status": "ALL"}}, None)
    assert res["statusCode"] == 200 and json.loads(res["body"])["count"] == 1
    assert "SECRET-TOKEN" not in res["body"] and "task_token" not in res["body"]


def test_api_rejects_unknown_routes_and_levels(table):
    api = load("lambdas/api/app.py", "api_app_routes")
    assert api.handler({"routeKey": "DELETE /alerts"}, None)["statusCode"] == 404
    assert api.handler({"routeKey": "GET /scores", "queryStringParameters": {"level": "server"}}, None)["statusCode"] == 400


class FakeStepFunctions:
    def __init__(self):
        self.sent = []

    def send_task_success(self, taskToken, output):
        self.sent.append((taskToken, json.loads(output)))


def test_approver_is_the_signed_caller_not_what_the_request_claims(table):
    decide = load("lambdas/decide/app.py", "decide_app")
    decide.stepfunctions = FakeStepFunctions()
    event = {"requestContext": {"authorizer": {"iam": {"userArn": "arn:aws:iam::701145280839:user/panic-rj"}}},
             "body": json.dumps({"entity_id": "bank-1", "event_time": "2026-12-02T03:00:00Z",
                                 "decision": "approve", "approver": "someone-else"})}
    res = decide.handler(event, None)
    assert res["statusCode"] == 200
    token, output = decide.stepfunctions.sent[0]
    assert token == "SECRET-TOKEN" and output["approver"] == "panic-rj"


def test_decide_refuses_bad_or_stale_requests(table):
    decide = load("lambdas/decide/app.py", "decide_app_bad")
    decide.stepfunctions = FakeStepFunctions()
    assert decide.handler({"entity_id": "bank-1", "decision": "maybe"}, None)["statusCode"] == 400
    assert decide.handler({"entity_id": "bank-9", "event_time": "2026-12-02T03:00:00Z", "decision": "approve",
                           "approver": "RJ"}, None)["statusCode"] == 409
    assert decide.stepfunctions.sent == []
