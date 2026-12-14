"""PANIC model gates: the checks a training run must pass before anything it registered can be promoted.

The class's Lab 4 pattern (tests/test_model.py in the NorthStar repo): CodeBuild runs these in the BUILD phase,
after the SageMaker pipeline has trained and registered, against what that run produced. A failure fails the
build, and buildspec.yml's post_build then rejects every version the run registered.

    python -m pytest tests/gates -v --eval-metrics-dir /tmp/gates      # after scripts/ci_collect.py

They are skipped from collection in the ordinary test run (tests/conftest.py): they judge a real run, so they only
run when they are handed one.

Two kinds of check, as in the class:
  - the promotion rules (lift, recall floor, precision floor, no regression against the approved champion,
    lineage). They are reliability/approve.py's check(), the same function the approver runs, so the gate and the
    approval cannot drift apart (the class learned that one the hard way with a second copy in the buildspec).
  - the model contract: the artifact loads, has the features its metadata lists, returns probabilities, and keeps
    the promise of the monotone constraints (more errors never lower the risk score).

Blocking for the levels PANIC serves (SERVED, the same list as `levels` in infra/terraform/environments/dev/main.tf).
The server model has never met the lift gate; its result is reported as a warning for a person to read, the way
the class's fairness check flags a disparity without blocking.
"""
import json
import os
import pathlib
import tarfile
import warnings

import numpy as np
import pandas as pd
import pytest

from conftest import DATA, load

SERVED = ("row", "col", "bank")
ADVISORY = ("server",)
approve = load("reliability/approve.py", "panic_approve_gate")
train = load("ml/train.py", "panic_train_gate")


def gates_dir():
    path = os.environ.get("EVAL_METRICS_DIR")
    assert path, "EVAL_METRICS_DIR is not set: run with --eval-metrics-dir (buildspec.yml does)"
    return pathlib.Path(path)


def record(level):
    path = gates_dir() / f"{level}.json"
    assert path.is_file(), f"{path} is missing: scripts/ci_collect.py did not write this level"
    return json.loads(path.read_text())


def model(level):
    """(booster, metadata) from the run's model.tar.gz: xgboost-model at the top, panic/metadata.json inside."""
    import xgboost as xgb
    path = gates_dir() / level / "model.tar.gz"
    assert path.is_file(), f"{path} is missing: the Train step produced no model for {level}"
    with tarfile.open(path) as tar:
        members = {os.path.normpath(m.name): m for m in tar.getmembers() if m.isfile()}
        assert "xgboost-model" in members, f"{path} has no xgboost-model at the top: {sorted(members)}"
        raw = tar.extractfile(members["xgboost-model"]).read()
        metadata = json.load(tar.extractfile(next(m for n, m in members.items() if n.endswith("metadata.json"))))
    booster = xgb.Booster()
    booster.load_model(bytearray(raw))
    return booster, metadata


def sample(level, metadata, n=2000):
    """Real rows from the level's Calchas table, in the order the model was trained on."""
    frame = pd.read_csv(DATA / "processed_data" / train.FILES[level])
    return frame[metadata["features"]].head(n).to_numpy(dtype=float)


def predict(booster, rows):
    import xgboost as xgb
    return booster.predict(xgb.DMatrix(rows))


# ---- Promotion rules (reliability/approve.py check) ----

@pytest.mark.parametrize("level", SERVED)
def test_the_run_registered_a_version(level):
    r = record(level)
    assert r["registered"], (f"{level}: nothing registered (train step {r['train_status']}); the pipeline's own "
                             "lift and recall check stopped it. Read its Evaluate step in SageMaker Studio.")


@pytest.mark.parametrize("level", SERVED)
def test_the_version_passes_the_promotion_rules(level):
    r = record(level)
    passed, lines = approve.check(r["challenger"], r["champion"])
    print(f"panic-{level} version {r['challenger']['version']}\n" + "\n".join(lines))
    for line in lines:
        if line.startswith(("WARN", "WARNING")):
            warnings.warn(f"{level}: {line}")
    assert passed, f"{level} failed the promotion rules:\n" + "\n".join(lines)


@pytest.mark.parametrize("level", ADVISORY)
def test_advisory_level_is_reported_without_blocking(level):
    r = record(level)
    if not r["registered"]:
        warnings.warn(f"{level}: not registered by this run (its lift is below the gate, as in every run so far)")
        return
    passed, lines = approve.check(r["challenger"], r["champion"])
    if not passed:
        warnings.warn(f"{level} version {r['challenger']['version']} would not pass approval:\n" + "\n".join(lines))


# ---- Model contract (the artifact itself) ----

@pytest.mark.parametrize("level", SERVED)
def test_model_loads_with_the_features_its_metadata_lists(level):
    booster, metadata = model(level)
    assert metadata["level"] == level and metadata["features"]
    assert booster.num_features() == len(metadata["features"])


@pytest.mark.parametrize("level", SERVED)
def test_predictions_are_probabilities(level):
    booster, metadata = model(level)
    p = predict(booster, sample(level, metadata))
    assert np.isfinite(p).all()
    assert ((p >= 0) & (p <= 1)).all()
    assert p.max() - p.min() > 0.01, "the model scores every component the same"


@pytest.mark.parametrize("level", SERVED)
def test_the_alert_threshold_is_a_probability(level):
    _, metadata = model(level)
    assert 0 < metadata["alert_threshold"] < 1


@pytest.mark.parametrize("level", SERVED)
def test_more_errors_never_lower_the_risk_score(level):
    booster, metadata = model(level)
    rows = sample(level, metadata, n=500)
    counts = [i for i, f in enumerate(metadata["features"]) if f.startswith(train.COUNT_PREFIXES)]
    assert counts, "no error-count features: the monotone promise has nothing to hold"
    worse = rows.copy()
    worse[:, counts] += 5
    before, after = predict(booster, rows), predict(booster, worse)
    assert (after >= before - 1e-6).all(), "adding errors lowered some scores: monotone constraints were lost"


@pytest.mark.parametrize("level", SERVED)
def test_scores_are_stable_across_calls(level):
    booster, metadata = model(level)
    rows = sample(level, metadata, n=200)
    assert np.array_equal(predict(booster, rows), predict(booster, rows.copy()))
