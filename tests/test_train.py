"""Model quality gate: retraining with the committed code must clear the registry gate and keep its promises."""
import json
import subprocess
import sys

import pytest

from conftest import DATA, ROOT

BASELINE = json.loads((ROOT / "ml" / "baseline_metrics.json").read_text())
# The registered models are trained on Linux (SageMaker). XGBoost's Windows build gives slightly different trees
# (the data split is identical), so the exact comparison runs on Linux: GitHub Actions and SageMaker.
EXACT = sys.platform.startswith("linux")


@pytest.mark.parametrize("level", ["row", "col", "bank"])
def test_retrained_model_clears_the_gate_and_keeps_its_promise(level, tmp_path):
    subprocess.run([sys.executable, str(ROOT / "ml" / "train.py"), "--level", level,
                    "--train-dir", str(DATA / "processed_data"), "--model-dir", str(tmp_path / "model"),
                    "--output-dir", str(tmp_path / "out")], check=True, capture_output=True)
    meta = json.loads((tmp_path / "out" / "metadata.json").read_text())
    test = meta["metrics"]["test"]
    assert meta["recipe"] == BASELINE["recipe"]
    assert test["lift"] >= BASELINE["registry_gate_lift"], f"{level} lift {test['lift']:.1f} would be blocked"
    if EXACT:
        assert test["average_precision"] >= BASELINE[level]["average_precision"] - BASELINE["tolerance"]
        assert test["meets_precision_floor"], f"{level} alerts were only {test['precision']:.0%} real"
    # the serving container loads every top-level file as a model, so only xgboost-model may sit there
    assert sorted(p.name for p in (tmp_path / "model").iterdir() if p.is_file()) == ["xgboost-model"]


def test_threshold_rule_prefers_the_most_failures_caught_within_the_promise():
    import numpy as np
    sys.path.insert(0, str(ROOT / "ml"))
    from train import pick_threshold
    y = np.array([1, 1, 0, 1, 0, 0, 0, 0, 0, 0])
    p = np.array([0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05])
    threshold, rule = pick_threshold(y, p, 0.5)
    alerts = p >= threshold
    assert rule.startswith("most failures") and alerts[y == 1].all()  # every failure caught...
    assert y[alerts].mean() >= 0.5                                      # ...with at least half the alerts real
    assert y[p >= threshold - 0.01].mean() < 0.5                         # one step lower would break the promise
