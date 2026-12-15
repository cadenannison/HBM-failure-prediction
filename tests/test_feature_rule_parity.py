"""Training exclusions and each inference boundary agree on feature validity."""
import json
from datetime import datetime
from unittest.mock import Mock

import boto3
import pytest

from conftest import load

prep = load("ml/prep.py", "feature_parity_prep")
glue = load("glue/validate_and_ingest.py", "feature_parity_glue")
client = load("app/bank_scoring.py", "feature_parity_client")
NAMES = [name.lower().replace(" ", "_") for name in prep.COLUMNS["bank"][:-1]]


@pytest.fixture
def boundaries(monkeypatch):
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: Mock())
    for name, value in {"ENDPOINT_NAME": "test", "FEATURE_NAMES": json.dumps(NAMES),
                        "MODEL_VERSION": "1", "THRESHOLD": "0.98"}.items():
        monkeypatch.setenv(name, value)
    predict = load("lambdas/predict/app.py", "feature_parity_predict")
    action = load("lambdas/demo_action/app.py", "feature_parity_action")
    return predict, action


@pytest.mark.parametrize("name,value,accepted", [
    ("temp", 0, True), ("temp", 20, True), ("temp", 0.5, True),
    ("temp", 27.46472211, False), ("temp", -0.1, False),
    ("peak_power", 21, False), ("aver_power", 20, True),
    ("ce_cell", 0, True), ("ce_cell", 100, True), ("ce_cell", 1.0, True),
    ("ce_cell", -1, False), ("ce_cell", 0.5, False),
    ("sid_0", -1, False), ("sid_1", 0.1, False),
    ("uer_row", float("nan"), False), ("temp", float("inf"), False),
    ("ueo_col", float("-inf"), False), ("temp", True, False),
])
def test_cleaner_hourly_api_action_and_client_agree(boundaries, name, value, accepted):
    predict, action = boundaries
    features = dict.fromkeys(NAMES, 1)
    features[name] = value
    values = [str(features[key]) for key in NAMES] + ["1"]
    assert (prep.row_error(values, "bank") is None) == accepted
    row = {key: str(value) for key, value in features.items()}
    row.update(entity_id="bank-1", event_time="2026-12-01T05:00:00Z", server_id="server-1", datacenter="dc1")
    assert (glue.check_row(row, NAMES, datetime(2026, 12, 1, 5), set()) is None) == accepted
    payload = {"level": "bank", "features": features}
    demo = {"entity_id": "demo-bank-1", "server_id": "demo-server-1",
            "event_time": "2026-12-01T05:00:00Z", "features": features}
    for check in (lambda: predict.model_input({"body": json.dumps(payload)}),
                  lambda: action.validate(demo), lambda: client.bank_payload(features)):
        if accepted:
            check()
        else:
            with pytest.raises(ValueError):
                check()
    if not accepted:
        assert predict.handler({"body": json.dumps(payload)}, None)["statusCode"] == 400
        predict.RUNTIME.invoke_endpoint.assert_not_called()


@pytest.mark.parametrize("level", ["row", "col"])
@pytest.mark.parametrize("value,accepted", [(0, True), (3, True), (-1, False), (0.5, False)])
def test_level_specific_cell_counts_match_hourly_inference(level, value, accepted):
    columns = prep.COLUMNS[level]
    values = ["1"] * len(columns)
    name = f"CE_{level.title()}_cell_number"
    values[columns.index(name)] = str(value)
    assert (prep.row_error(values, level) is None) == accepted
    features = glue.expected_features(level)
    row = {column.lower().replace(" ", "_"): raw for column, raw in zip(columns[:-1], values[:-1])}
    row.update(entity_id="part-1", event_time="2026-12-01T05:00:00Z", server_id="server-1", datacenter="dc1")
    assert (glue.check_row(row, features, datetime(2026, 12, 1, 5), set()) is None) == accepted
