"""Model quality gate: retraining with the committed code must not fall below the registered models."""
import json
import subprocess
import sys

import pytest

from conftest import DATA, ROOT

BASELINE = json.loads((ROOT / "ml" / "baseline_metrics.json").read_text())
# The registered models were trained on Linux (SageMaker). XGBoost's Windows build gives slightly different trees
# (the data split is identical), so the exact comparison runs on Linux: GitHub Actions and SageMaker.
EXACT = sys.platform.startswith("linux")


@pytest.mark.parametrize("level", ["row", "col", "bank"])
def test_retrained_model_matches_the_registered_one(level, tmp_path):
    subprocess.run([sys.executable, str(ROOT / "ml" / "train.py"), "--level", level,
                    "--train-dir", str(DATA / "processed_data"), "--model-dir", str(tmp_path / "model"),
                    "--output-dir", str(tmp_path / "out")], check=True, capture_output=True)
    meta = json.loads((tmp_path / "out" / "metadata.json").read_text())
    f1 = meta["metrics"]["test"]["f1"]
    assert f1 >= BASELINE["registry_gate_f1"], f"{level} F1 {f1:.3f} would be blocked by the registry gate"
    if EXACT:
        assert f1 >= BASELINE[level]["test_f1"] - BASELINE["tolerance"], f"{level} F1 {f1:.3f} fell below the registered model"
    # the serving container loads every top-level file as a model, so only xgboost-model may sit there
    assert sorted(p.name for p in (tmp_path / "model").iterdir() if p.is_file()) == ["xgboost-model"]
