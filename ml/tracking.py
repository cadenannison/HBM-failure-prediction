"""PANIC experiment tracking with MLflow (the Lab 3 setup: a SageMaker MLflow App).

Every training run (in the SageMaker pipeline or on a laptop) and every evaluation-study result can be logged to
MLflow, so all experiments sit side by side in one UI: parameters, metrics, the split, the XGBoost version.

Where runs go is set by MLFLOW_TRACKING_URI:
  - the MLflow App ARN (terraform output mlflow_app_arn): arn:aws:sagemaker:us-east-1:<account>:mlflow-app/app-...
    needs `pip install mlflow sagemaker-mlflow` (the second package signs requests with your AWS credentials)
  - a local database for offline work: sqlite:///build/mlflow.db   (then `mlflow ui --backend-store-uri ...`)
  - unset, or the pipeline's unfilled placeholder: nothing is logged.

Tracking never breaks training. If MLflow is missing or the App cannot be reached, a warning is printed and the
run carries on; the model, metadata.json and the registry gate do not depend on it. Inside a SageMaker training
job the client is installed on the fly (the XGBoost container does not ship it).

This is the free serverless MLflow App (CreateMlflowApp), not the $0.60/hour MLflow Tracking Server.
"""
import json
import os
import subprocess
import sys

DEFAULT_EXPERIMENT = "panic-training"
CLIENT_PACKAGES = ["sagemaker-mlflow"]  # pulls in mlflow-skinny, the logging client, at a version this Python supports


def tracking_uri(explicit=None):
    """The tracking URI to use, or None when tracking is off (unset, or the pipeline placeholder __...__)."""
    uri = (explicit or os.environ.get("MLFLOW_TRACKING_URI", "")).strip()
    if not uri or uri.startswith("__"):
        return None
    return uri


def job_name():
    """The SageMaker training job this process runs in, or '' on a laptop."""
    if os.environ.get("TRAINING_JOB_NAME"):
        return os.environ["TRAINING_JOB_NAME"]
    try:
        return json.loads(os.environ.get("SM_TRAINING_ENV", "{}")).get("job_name", "")
    except ValueError:
        return ""


def _load_mlflow(uri, install):
    """Import mlflow (installing the client inside SageMaker if allowed). Returns the module or None."""
    try:
        import mlflow
        if uri.startswith("arn:"):
            import sagemaker_mlflow  # noqa: F401  signs requests to the App
        return mlflow
    except ImportError:
        if not install:
            return None
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                        *CLIENT_PACKAGES], check=True, timeout=300)
        import mlflow
        return mlflow
    except Exception as e:  # no network, pip failure, timeout
        print(f"MLflow: client not available ({e}); run not tracked", flush=True)
        return None


def _numbers(prefix, metrics):
    return {f"{prefix}{k}": float(v) for k, v in metrics.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def training_params(metadata, cfg):
    """Everything about a training run that someone comparing runs needs to see, as MLflow params (strings)."""
    params = {k: v for k, v in cfg.items()}
    params.update({
        "level": metadata["level"], "recipe": metadata["recipe"], "precision_floor": metadata["precision_floor"],
        "margin": metadata["margin"], "threshold_rule": metadata["threshold_rule"], "split": metadata["split"],
        "xgboost_version": metadata["xgboost_version"], "features": len(metadata["features"]),
        "scale_pos_weight": round(metadata["params"].get("scale_pos_weight", 0.0), 3),
        "monotone_constraints": "error counts only raise risk" if "monotone_constraints" in metadata["params"] else "off",
    })
    return {k: str(v)[:500] for k, v in params.items()}


def training_metrics(metadata):
    m = metadata["metrics"]
    out = {"alert_threshold": float(metadata["alert_threshold"])}
    out.update(_numbers("test_", m["test"]))
    out.update(_numbers("cv_", m["cross_validated"]))
    return out


def log_training_run(metadata, cfg, seed, uri=None, experiment=None, install=None):
    """Log one ml/train.py run. Returns the MLflow run id, or None if nothing was logged."""
    uri = tracking_uri(uri)
    if uri is None:
        return None
    job = job_name()
    install = bool(job) if install is None else install
    mlflow = _load_mlflow(uri, install)
    if mlflow is None:
        print("MLflow: not installed (pip install mlflow sagemaker-mlflow); run not tracked", flush=True)
        return None
    try:
        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(experiment or os.environ.get("MLFLOW_EXPERIMENT_NAME", DEFAULT_EXPERIMENT))
        with mlflow.start_run(run_name=f"{metadata['level']}-{metadata['recipe']}-seed{seed}") as run:
            mlflow.set_tags({"project": "panic", "level": metadata["level"], "recipe": metadata["recipe"],
                             "source": "sagemaker-pipeline" if job else "local", "training_job": job or "local",
                             "meets_precision_floor": str(metadata["metrics"]["test"].get("meets_precision_floor"))})
            mlflow.log_params({**training_params(metadata, cfg), "seed": str(seed)})
            mlflow.log_metrics(training_metrics(metadata))
            mlflow.log_dict(metadata, "metadata.json")
            print(f"MLflow: logged run {run.info.run_id} to experiment "
                  f"{experiment or os.environ.get('MLFLOW_EXPERIMENT_NAME', DEFAULT_EXPERIMENT)}", flush=True)
            return run.info.run_id
    except Exception as e:  # the App is unreachable, permissions, network
        print(f"MLflow: logging failed ({type(e).__name__}: {e}); training result is unaffected", flush=True)
        return None


def log_study(report, uri=None, experiment="panic-evaluation-study", seeds=None):
    """Log the evaluation study: one run per level x model x split x test ratio. Returns the number of runs logged."""
    uri = tracking_uri(uri)
    if uri is None:
        return 0
    mlflow = _load_mlflow(uri, install=False)
    if mlflow is None:
        print("MLflow: not installed (pip install mlflow sagemaker-mlflow); study not tracked", flush=True)
        return 0
    logged = 0
    try:
        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(experiment)
        for level, block in report.items():
            for r in block["results"]:
                name = f"{level} | {r['model']} | {r['split']} | test {r['test_ratio']}"
                with mlflow.start_run(run_name=name):
                    mlflow.set_tags({"project": "panic", "level": level, "model": r["model"], "split": r["split"],
                                     "test_ratio": r["test_ratio"]})
                    mlflow.log_params({"level": level, "model": r["model"], "split": r["split"],
                                       "test_ratio": r["test_ratio"], "seeds": str(seeds),
                                       "leaked_test_failures": str(block["leaked_test_failures"][r["split"]])})
                    metrics = {k: float(r[k]) for k in ("f1", "precision", "recall", "f1_std", "healthy_per_failure")}
                    metrics["paper_f1"] = float(block["paper_f1"])
                    mlflow.log_metrics(metrics)
                logged += 1
        print(f"MLflow: logged {logged} study runs to experiment {experiment}", flush=True)
    except Exception as e:
        print(f"MLflow: study logging stopped after {logged} runs ({type(e).__name__}: {e})", flush=True)
    return logged
