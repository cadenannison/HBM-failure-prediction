"""Test the bank replay's prediction boundary without invoking AWS."""
from app.app import app


def test_bank_replay_uses_prediction_and_excludes_outcome_from_model():
    sent = []

    def predict(payload):
        sent.append(payload)
        return {"level": "bank", "score": 0.73, "threshold": 0.9, "alert": False, "model_version": 7}

    app.config["BANK_PREDICTOR"] = predict
    try:
        response = app.test_client().post("/api/replay", json={"snapshots": [{"scenario": "bank", "hour": 5}]})
        assert response.status_code == 200
        reading = response.get_json()["readings"][0]
        assert (reading["score"], reading["threshold"], reading["model_version"]) == (0.73, 0.9, 7)
        assert reading["source"] == "aws" and reading["failure"] is True
        assert sent[0]["level"] == "bank"
        assert "failure" not in sent[0] and "failure" not in sent[0]["features"]
    finally:
        app.config.pop("BANK_PREDICTOR", None)


def test_bank_replay_failure_never_falls_back_to_fake_score():
    def unavailable(payload):
        raise ConnectionError("offline")

    app.config["BANK_PREDICTOR"] = unavailable
    try:
        response = app.test_client().post("/api/replay", json={"snapshots": [{"scenario": "bank", "hour": 0}]})
        assert response.status_code == 503
        assert "readings" not in response.get_json()
    finally:
        app.config.pop("BANK_PREDICTOR", None)


def test_invalid_batch_does_not_call_prediction():
    calls = []
    app.config["BANK_PREDICTOR"] = lambda payload: calls.append(payload)
    try:
        response = app.test_client().post("/api/replay", json={"snapshots": [
            {"scenario": "bank", "hour": 0}, {"scenario": "bank", "hour": 6},
        ]})
        assert response.status_code == 400
        assert not calls
    finally:
        app.config.pop("BANK_PREDICTOR", None)


def test_replay_climbs_through_uncorrectable_errors_not_only_correctable_ones():
    from app.app import bank_replay_features
    uncorrectable = ("uer_row", "uer_col", "uer_cell")
    by_hour = [bank_replay_features(h) for h in range(6)]
    totals = [sum(f[k] for k in uncorrectable) for f in by_hour]
    assert totals[0] == totals[1] == 0 and totals == sorted(totals) and totals[5] > totals[4] > 0
    assert all(f["all_cell"] == f["ce_cell"] + f["uer_cell"] for f in by_hour)
    assert all(not {"label", "failure", "outcome"} & set(f) for f in by_hour)
