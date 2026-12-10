"""MLflow tracking (ml/tracking.py): logs the right things, and can never break training. MLflow itself is faked."""
import json
import subprocess
import sys
import types

import pytest

from conftest import ROOT, load

tracking = load("ml/tracking.py", "panic_tracking")
APP = "arn:aws:sagemaker:us-east-1:701145280839:mlflow-app/app-TEST"
METADATA = {
    "level": "row", "recipe": "v4", "features": ["a", "b", "c"], "alert_threshold": 0.96,
    "threshold_rule": "most failures caught with precision >= aim (cross-validated)", "precision_floor": 0.1,
    "margin": 2.0, "split": "episode-safe", "xgboost_version": "1.7.6",
    "params": {"scale_pos_weight": 320.5, "monotone_constraints": "(1,1,0)"},
    "metrics": {"test": {"precision": 0.26, "recall": 0.64, "lift": 176.6, "true_alerts": 18,
                         "meets_precision_floor": True},
                "cross_validated": {"precision": 0.21, "recall": 0.7}},
}
CFG = {"max_depth": 3, "eta": 0.05, "num_round": 300}


class FakeMlflow(types.ModuleType):
    """Records every call the way a test needs; optionally fails at one of them."""

    def __init__(self, fail_at=None):
        super().__init__("mlflow")
        self.calls, self.fail_at, self.runs = {}, fail_at, 0

    def _record(self, name, value):
        if name == self.fail_at:
            raise RuntimeError("App unreachable")
        self.calls.setdefault(name, []).append(value)

    def set_tracking_uri(self, uri): self._record("uri", uri)
    def set_experiment(self, name): self._record("experiment", name)
    def set_tags(self, tags): self._record("tags", tags)
    def log_params(self, params): self._record("params", params)
    def log_metrics(self, metrics): self._record("metrics", metrics)
    def log_dict(self, d, path): self._record("dict", path)

    def start_run(self, run_name=None):
        self._record("run_name", run_name)
        self.runs += 1
        run = types.SimpleNamespace(info=types.SimpleNamespace(run_id=f"run{self.runs}"))

        class Ctx:
            def __enter__(ctx): return run
            def __exit__(ctx, *exc): return False
        return Ctx()


@pytest.fixture
def fake(monkeypatch):
    for var in ("MLFLOW_TRACKING_URI", "MLFLOW_EXPERIMENT_NAME", "TRAINING_JOB_NAME", "SM_TRAINING_ENV"):
        monkeypatch.delenv(var, raising=False)
    mlflow = FakeMlflow()
    monkeypatch.setitem(sys.modules, "mlflow", mlflow)
    monkeypatch.setitem(sys.modules, "sagemaker_mlflow", types.ModuleType("sagemaker_mlflow"))
    return mlflow


@pytest.mark.parametrize("uri", ["", "   ", "__MLFLOW_TRACKING_URI__"])
def test_tracking_is_off_without_a_real_uri(fake, uri):
    assert tracking.tracking_uri(uri) is None
    assert tracking.log_training_run(METADATA, CFG, seed=0, uri=uri) is None
    assert fake.calls == {}


def test_a_training_run_logs_what_a_comparison_needs(fake):
    run_id = tracking.log_training_run(METADATA, CFG, seed=0, uri=APP)
    assert run_id == "run1"
    assert fake.calls["uri"] == [APP] and fake.calls["experiment"] == ["panic-training"]
    assert fake.calls["run_name"] == ["row-v4-seed0"]
    params, metrics, tags = fake.calls["params"][0], fake.calls["metrics"][0], fake.calls["tags"][0]
    for key in ("max_depth", "eta", "num_round", "level", "recipe", "precision_floor", "split", "xgboost_version",
                "seed", "monotone_constraints"):
        assert key in params, key
    assert all(isinstance(v, str) for v in params.values())
    assert metrics["test_lift"] == pytest.approx(176.6) and metrics["cv_precision"] == pytest.approx(0.21)
    assert metrics["alert_threshold"] == pytest.approx(0.96)
    assert "test_meets_precision_floor" not in metrics  # booleans are tags, not metrics
    assert tags["source"] == "local" and tags["meets_precision_floor"] == "True"
    assert fake.calls["dict"] == ["metadata.json"]


def test_inside_sagemaker_the_run_is_tagged_with_its_training_job(fake, monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", APP)
    monkeypatch.setenv("SM_TRAINING_ENV", json.dumps({"job_name": "pipelines-abc-TrainRow-xyz"}))
    monkeypatch.setenv("MLFLOW_EXPERIMENT_NAME", "panic-training")
    assert tracking.log_training_run(METADATA, CFG, seed=0) == "run1"
    tags = fake.calls["tags"][0]
    assert tags["source"] == "sagemaker-pipeline" and tags["training_job"] == "pipelines-abc-TrainRow-xyz"


@pytest.mark.parametrize("step", ["uri", "experiment", "params", "metrics", "dict"])
def test_a_tracking_failure_never_breaks_training(monkeypatch, fake, step):
    broken = FakeMlflow(fail_at=step)
    monkeypatch.setitem(sys.modules, "mlflow", broken)
    assert tracking.log_training_run(METADATA, CFG, seed=0, uri=APP) is None


def test_without_the_client_on_a_laptop_nothing_is_installed(monkeypatch, fake):
    monkeypatch.setitem(sys.modules, "mlflow", None)  # import mlflow -> ImportError
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: ran.append(a))
    assert tracking.log_training_run(METADATA, CFG, seed=0, uri=APP) is None
    assert ran == []


def test_the_study_logs_one_run_per_result(fake):
    report = {"row": {"paper_f1": 0.78, "leaked_test_failures": {"episode-safe": 0.0, "random": 0.84},
                      "results": [{"model": "v4 XGB", "split": "episode-safe", "test_ratio": "real", "f1": 0.29,
                                   "precision": 0.2, "recall": 0.59, "f1_std": 0.03, "healthy_per_failure": 244.0},
                                  {"model": "v3 XGB", "split": "random", "test_ratio": "1:20", "f1": 0.81,
                                   "precision": 0.88, "recall": 0.76, "f1_std": 0.02, "healthy_per_failure": 20.0}]}}
    assert tracking.log_study(report, APP, seeds=5) == 2
    assert fake.calls["experiment"] == ["panic-evaluation-study"]
    assert fake.calls["metrics"][1]["f1"] == pytest.approx(0.81)
    assert fake.calls["params"][1]["leaked_test_failures"] == "0.84"


def test_terraform_pipeline_definition_is_current_and_tracks_to_mlflow(tmp_path):
    out = tmp_path / "pipeline.json"
    make = load("ml/make_pipeline.py", "panic_make_pipeline")
    sys_argv = sys.argv
    try:
        sys.argv = ["make_pipeline.py", "--terraform"]
        make.TERRAFORM_OUT = str(out)
        make.main()
    finally:
        sys.argv = sys_argv
    committed = json.loads((ROOT / "ml" / "pipeline.json").read_text())
    assert json.loads(out.read_text()) == committed, "ml/pipeline.json is stale: run python ml/make_pipeline.py --terraform"
    trains = [s for s in committed["Steps"] if s["Type"] == "Training"]
    assert len(trains) == 4
    for step in trains:
        env = step["Arguments"]["Environment"]
        assert env["MLFLOW_TRACKING_URI"] == make.MLFLOW_PLACEHOLDER and env["MLFLOW_EXPERIMENT_NAME"]
