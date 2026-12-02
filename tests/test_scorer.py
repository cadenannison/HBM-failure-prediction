"""The scoring Lambda (lambdas/score_hour): dedup of repeat alarms, and a shadow model that never acts."""
import csv
import io
import json

import boto3
import pytest

from conftest import load

BUCKET, TABLE = "panic-test", "panic-audit"
FEATURES = ["peak_power", "aver_power", "temp", "ce_row", "ce_col", "ce_cell", "uer_row", "uer_col", "uer_cell",
            "ueo_row", "ueo_col", "ueo_cell", "all_row", "all_col", "all_cell", "sid_0", "sid_1"]


class FakeEndpoint:
    """Scores every part by its ce_row count: parts named 'risky-*' get ce_row 9 and score 0.99."""
    def __init__(self, fail_shadow=False):
        self.calls, self.fail_shadow = [], fail_shadow

    def invoke_endpoint(self, EndpointName, ContentType, Body):
        self.calls.append(EndpointName)
        if EndpointName.endswith("-shadow") and self.fail_shadow:
            raise RuntimeError("shadow endpoint is down")
        values = ["0.99" if line.split(",")[3] == "9" else "0.01" for line in Body.split("\n")]
        return {"Body": io.BytesIO(",".join(values).encode())}


class FakeFeatureStore:
    def batch_get_record(self, Identifiers):
        return {"Records": []}  # forces the validated file, which is what this test controls


class FakeStepFunctions:
    def __init__(self):
        self.started = []

    def start_execution(self, stateMachineArn, name, input):
        self.started.append(json.loads(input))


@pytest.fixture
def scorer(aws, monkeypatch):
    monkeypatch.setenv("BUCKET", BUCKET)
    monkeypatch.setenv("TABLE", TABLE)
    monkeypatch.setenv("STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123456789012:stateMachine:panic-actions")
    boto3.client("s3").create_bucket(Bucket=BUCKET)
    boto3.client("dynamodb").create_table(
        TableName=TABLE, BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": "entity_id", "AttributeType": "S"},
                              {"AttributeName": "event_time", "AttributeType": "S"}],
        KeySchema=[{"AttributeName": "entity_id", "KeyType": "HASH"}, {"AttributeName": "event_time", "KeyType": "RANGE"}])

    def make(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        app = load("lambdas/score_hour/app.py", f"score_app_{len(env)}_{'_'.join(env)}")
        app.runtime, app.featurestore, app.stepfunctions = FakeEndpoint(env.get("FAIL_SHADOW") == "1"), FakeFeatureStore(), FakeStepFunctions()
        return app
    return make


def put_hour(hour, risky):
    s3 = boto3.client("s3")
    t = f"2026-12-02T{hour:02d}:00:00Z"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["entity_id", "event_time", "server_id", "datacenter"] + FEATURES, lineterminator="\n")
    w.writeheader()
    for name in [f"risky-{i}" for i in range(risky)] + [f"calm-{i}" for i in range(5)]:
        w.writerow({"entity_id": name, "event_time": t, "server_id": "s", "datacenter": "dc",
                    **{f: ("9" if f == "ce_row" and name.startswith("risky") else "1") for f in FEATURES}})
    part = f"level=bank/dt=2026-12-02/hour={hour:02d}/"
    s3.put_object(Bucket=BUCKET, Key=f"features/{part}validated.csv", Body=buf.getvalue().encode())
    s3.put_object(Bucket=BUCKET, Key=f"features/{part}_SUCCESS", Body=b"")


def test_a_risky_part_is_actioned_once_not_every_hour(scorer):
    app = scorer()
    put_hour(3, risky=2)
    put_hour(4, risky=2)  # the same two parts are still risky an hour later
    result = app.handler({}, None)
    assert result["alerts"] == 4 and len(app.stepfunctions.started) == 2 and result["actions_suppressed"] == 2


def test_recent_audit_entry_suppresses_a_new_action(scorer):
    app = scorer()
    boto3.client("dynamodb").put_item(TableName=TABLE, Item={"entity_id": {"S": "risky-0"},
                                                             "event_time": {"S": "2026-12-01T20:00:00Z"}})
    put_hour(3, risky=1)
    result = app.handler({}, None)
    assert result["actions_suppressed"] == 1 and app.stepfunctions.started == []


def test_shadow_model_scores_but_never_acts(scorer):
    app = scorer(SHADOW_VERSION="4", SHADOW_BANK_THRESHOLD="0.5")
    put_hour(3, risky=1)
    app.handler({}, None)
    assert "panic-bank-shadow" in app.runtime.calls
    assert len(app.stepfunctions.started) == 1  # only the live model's alert acts
    shadow = boto3.client("s3").get_object(Bucket=BUCKET, Key="shadow/scores/level=bank/dt=2026-12-02/hour=03/scores.csv")
    rows = list(csv.DictReader(io.StringIO(shadow["Body"].read().decode())))
    assert {r["model_version"] for r in rows} == {"4"} and sum(r["alert"] == "1" for r in rows) == 1


def test_a_broken_shadow_model_never_stops_live_scoring(scorer):
    app = scorer(SHADOW_VERSION="4", FAIL_SHADOW="1")
    put_hour(3, risky=1)
    result = app.handler({}, None)
    assert result["hours_scored"] == 1 and len(app.stepfunctions.started) == 1
