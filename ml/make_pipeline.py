"""Build the PANIC SageMaker Pipeline definition (no SageMaker SDK needed).

Clean drops hard-rule violations; Prep validates all four cleaned tables before any level can train. Then:
Train -> Evaluate -> Check (lift >= MinLift and recall >= MinRecall) -> Register (pending approval).
MinRecall is the recall floor the build plan names: a model that misses most failures never reaches the registry.
Every registered version carries its lineage in CustomerMetadataProperties: the git commit this definition was built
from, the training data URI and when the definition was built (the model artifact path adds the execution id).
Lift = average precision / failure rate on held-out failure episodes: how much better than chance the
model ranks real failures. Threshold-free, so it stays stable with few failure episodes.
Writes build/pipeline.json for:  aws sagemaker create-pipeline --pipeline-definition file://build/pipeline.json

    python ml/make_pipeline.py                 # all four levels train at once
    python ml/make_pipeline.py --one-at-a-time # trainings take turns (low quota)
    python ml/make_pipeline.py --terraform     # ml/pipeline.json, the copy Terraform deploys (keep it committed)

infra/terraform owns the deployed pipeline: aws_sagemaker_pipeline reads ml/pipeline.json and fills in the MLflow
App ARN, the git commit and its time (infra/terraform/tf.ps1 reads them from the checkout). A CI test fails if
ml/pipeline.json is out of date with this file.
"""
import argparse
import json
import os
import subprocess
from datetime import datetime, timezone

ACCOUNT = "701145280839"
REGION = "us-east-1"
BUCKET = f"panic-dev-data-{ACCOUNT}"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/panic-sagemaker-execution"
IMAGE = "683313688378.dkr.ecr.us-east-1.amazonaws.com/sagemaker-xgboost:1.7-1"
LEVELS = ["row", "col", "bank", "server"]
CODE = f"s3://{BUCKET}/artifacts/code"
TRAIN_DATA = f"s3://{BUCKET}/processed/calchas/"
# Terraform swaps these for the MLflow App ARN, the commit and its UTC time (infra/terraform, module ml).
# Left as is, MLflow tracking stays off (ml/tracking.py) and approve.py refuses the unknown lineage.
MLFLOW_PLACEHOLDER = "__MLFLOW_TRACKING_URI__"
COMMIT_PLACEHOLDER = "__GIT_COMMIT__"
BUILT_PLACEHOLDER = "__DEFINITION_BUILT_UTC__"
# The definition Terraform deploys: regenerate with `python ml/make_pipeline.py --terraform` after editing this file
TERRAFORM_OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pipeline.json")
TERRAFORM_PROCESSING_INSTANCE = "ml.t3.medium"  # burstable: in the default processing quota of a fresh account


def git_commit():
    """The commit this definition is built from; 'unknown' outside a git checkout. A dirty tree is marked."""
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, check=True).stdout
        return sha + ("-dirty" if dirty.strip() else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run_path(*parts):
    """s3://<bucket>/artifacts/pipeline/<execution id>/<parts...>"""
    return {"Std:Join": {"On": "/", "Values": [f"s3://{BUCKET}/artifacts/pipeline",
                                               {"Get": "Execution.PipelineExecutionId"}, *parts]}}


def prep_step(processing_instance, cleaning=False):
    """Reuse the existing code bundle/upload grant; validate all inputs in one Processing job."""
    # Extract only the named script, never arbitrary archive paths. Train receives
    # this same prep.py in its source bundle; no new S3 code key or IAM grant.
    entrypoint = (
        "import pathlib, runpy, tarfile, tempfile; "
        "folder = tempfile.TemporaryDirectory(); "
        "script = pathlib.Path(folder.name) / 'prep.py'; "
        "bundle = tarfile.open('/opt/ml/processing/input/code/sourcedir.tar.gz'); "
        "script.write_bytes(bundle.extractfile('prep.py').read()); "
        "bundle.close(); "
        "runpy.run_path(str(script), run_name='__main__')"
    )
    data_uri = TRAIN_DATA if cleaning else {
        "Std:Join": {"On": "/", "Values": [
            {"Get": "Steps.Clean.ProcessingOutputConfig.Outputs['cleaned'].S3Output.S3Uri"}, "data"]}}
    arguments = (["--input-dir", "/opt/ml/processing/input/data", "--clean-output", "/opt/ml/processing/output"]
                 if cleaning else ["--input-dir", "/opt/ml/processing/input/data",
                                   "--report", "/opt/ml/processing/output/validation.json"])
    step = {
        "Name": "Clean" if cleaning else "Prep", "Type": "Processing",
        "Arguments": {
            "RoleArn": ROLE,
            "ProcessingResources": {"ClusterConfig": {"InstanceType": processing_instance,
                                                      "InstanceCount": 1, "VolumeSizeInGB": 5}},
            "AppSpecification": {"ImageUri": IMAGE,
                                 "ContainerEntrypoint": ["python3", "-c", entrypoint],
                                 "ContainerArguments": arguments},
            "ProcessingInputs": [
                {"InputName": "data", "AppManaged": False, "S3Input": {
                    "S3Uri": data_uri, "LocalPath": "/opt/ml/processing/input/data",
                    "S3DataType": "S3Prefix", "S3InputMode": "File", "S3DataDistributionType": "FullyReplicated"}},
                {"InputName": "code", "AppManaged": False, "S3Input": {
                    "S3Uri": f"{CODE}/sourcedir.tar.gz", "LocalPath": "/opt/ml/processing/input/code",
                    "S3DataType": "S3Prefix", "S3InputMode": "File", "S3DataDistributionType": "FullyReplicated"}},
            ],
            "ProcessingOutputConfig": {"Outputs": [{"OutputName": "cleaned" if cleaning else "validation", "AppManaged": False,
                "S3Output": {"S3Uri": run_path("clean" if cleaning else "prep"), "LocalPath": "/opt/ml/processing/output",
                             "S3UploadMode": "EndOfJob"}}]},
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
        },
    }
    if not cleaning:
        step["DependsOn"] = ["Clean"]
    return step


def steps_for(level, after, processing_instance, lineage, mlflow_uri=MLFLOW_PLACEHOLDER):
    L = level.capitalize()
    model_uri = {"Get": f"Steps.Train{L}.ModelArtifacts.S3ModelArtifacts"}
    train = {
        "Name": f"Train{L}", "Type": "Training",
        "Arguments": {
            "AlgorithmSpecification": {"TrainingImage": IMAGE, "TrainingInputMode": "File"},
            "RoleArn": ROLE,
            "HyperParameters": {"sagemaker_program": "train.py",
                                "sagemaker_submit_directory": f"{CODE}/sourcedir.tar.gz",
                                "sagemaker_region": REGION, "level": level,
                                "cleaning-report": "/opt/ml/input/data/cleaning/cleaning.json",
                                "prep-report": "/opt/ml/input/data/prep/validation.json"},
            "InputDataConfig": [{"ChannelName": "train", "InputMode": "File", "DataSource": {"S3DataSource": {
                "S3DataType": "S3Prefix", "S3Uri": TRAIN_DATA,
                "S3DataDistributionType": "FullyReplicated"}}},
                {"ChannelName": "prep", "InputMode": "File", "DataSource": {"S3DataSource": {
                    "S3DataType": "S3Prefix", "S3Uri": {
                        "Get": "Steps.Prep.ProcessingOutputConfig.Outputs['validation'].S3Output.S3Uri"},
                    "S3DataDistributionType": "FullyReplicated"}}},
                {"ChannelName": "cleaning", "InputMode": "File", "DataSource": {"S3DataSource": {
                    "S3DataType": "S3Prefix", "S3Uri": {"Std:Join": {"On": "/", "Values": [
                        {"Get": "Steps.Clean.ProcessingOutputConfig.Outputs['cleaned'].S3Output.S3Uri"}, "cleaning.json"]}},
                    "S3DataDistributionType": "FullyReplicated"}}}],
            "OutputDataConfig": {"S3OutputPath": run_path("training", level)},
            "ResourceConfig": {"InstanceType": "ml.m5.large", "InstanceCount": 1, "VolumeSizeInGB": 5},
            "StoppingCondition": {"MaxRuntimeInSeconds": 1800, "MaxWaitTimeInSeconds": 3600},
            "EnableManagedSpotTraining": True,
            # ml/tracking.py logs the run to MLflow; Terraform fills in the MLflow App ARN (placeholder = off)
            "Environment": {"MLFLOW_TRACKING_URI": mlflow_uri, "MLFLOW_EXPERIMENT_NAME": "panic-training"},
        },
    }
    train["DependsOn"] = ["Prep"] + ([after] if after else [])
    evaluate = {
        "Name": f"Evaluate{L}", "Type": "Processing",
        "Arguments": {
            "ProcessingResources": {"ClusterConfig": {"InstanceType": processing_instance,
                                                      "InstanceCount": 1, "VolumeSizeInGB": 5}},
            "AppSpecification": {"ImageUri": IMAGE,
                                 "ContainerEntrypoint": ["python3", "/opt/ml/processing/input/code/evaluate.py"],
                                 "ContainerArguments": ["--level", level]},
            "RoleArn": ROLE,
            "ProcessingInputs": [
                {"InputName": "model", "AppManaged": False, "S3Input": {
                    "S3Uri": model_uri, "LocalPath": "/opt/ml/processing/input/model", "S3DataType": "S3Prefix",
                    "S3InputMode": "File", "S3DataDistributionType": "FullyReplicated"}},
                {"InputName": "code", "AppManaged": False, "S3Input": {
                    "S3Uri": f"{CODE}/evaluate.py", "LocalPath": "/opt/ml/processing/input/code", "S3DataType": "S3Prefix",
                    "S3InputMode": "File", "S3DataDistributionType": "FullyReplicated"}},
            ],
            "ProcessingOutputConfig": {"Outputs": [{"OutputName": "evaluation", "AppManaged": False, "S3Output": {
                "S3Uri": run_path("evaluation", level), "LocalPath": "/opt/ml/processing/evaluation",
                "S3UploadMode": "EndOfJob"}}]},
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
        },
        "PropertyFiles": [{"PropertyFileName": f"Evaluation{L}", "OutputName": "evaluation",
                           "FilePath": "evaluation.json"}],
    }
    register = {
        "Name": f"Register{L}", "Type": "RegisterModel",
        "Arguments": {
            "ModelPackageGroupName": f"panic-{level}",
            "ModelPackageDescription": f"PANIC {level}-level HBM failure predictor (XGBoost recipe v4: "
                                       "episode-safe split, monotone error counts, precision-floor threshold)",
            "ModelApprovalStatus": "PendingManualApproval",
            "InferenceSpecification": {
                "Containers": [{"Image": IMAGE, "ModelDataUrl": model_uri}],
                "SupportedContentTypes": ["text/csv"], "SupportedResponseMIMETypes": ["text/csv"],
            },
            "ModelMetrics": {"ModelQuality": {"Statistics": {"ContentType": "application/json", "S3Uri": {
                "Std:Join": {"On": "/", "Values": [
                    {"Get": f"Steps.Evaluate{L}.ProcessingOutputConfig.Outputs['evaluation'].S3Output.S3Uri"},
                    "evaluation.json"]}}}}},
            "CustomerMetadataProperties": {"level": level, "project": "panic", **lineage},
        },
    }
    check = {
        "Name": f"Check{L}", "Type": "Condition",
        "Arguments": {
            "Conditions": [{"Type": "GreaterThanOrEqualTo",
                            "LeftValue": {"Std:JsonGet": {"PropertyFile": {"Get": f"Steps.Evaluate{L}.PropertyFiles.Evaluation{L}"},
                                                          "Path": "lift"}},
                            "RightValue": {"Get": "Parameters.MinLift"}},
                           {"Type": "GreaterThanOrEqualTo",
                            "LeftValue": {"Std:JsonGet": {"PropertyFile": {"Get": f"Steps.Evaluate{L}.PropertyFiles.Evaluation{L}"},
                                                          "Path": "recall"}},
                            "RightValue": {"Get": "Parameters.MinRecall"}}],
            "IfSteps": [register],
            "ElseSteps": [],
        },
    }
    return [train, evaluate, check]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--one-at-a-time", action="store_true", help="trainings take turns instead of running together")
    p.add_argument("--processing-instance", default="ml.m5.large")
    p.add_argument("--out", default=os.path.join("build", "pipeline.json"))
    p.add_argument("--commit", default=None, help="git commit to record (default: this checkout's HEAD)")
    p.add_argument("--mlflow-uri", default=MLFLOW_PLACEHOLDER,
                   help="MLflow App ARN for training runs (default: a placeholder Terraform fills in)")
    p.add_argument("--terraform", action="store_true",
                   help=f"write the definition Terraform deploys: {TERRAFORM_OUT}, evaluation on "
                        f"{TERRAFORM_PROCESSING_INSTANCE}, placeholders for MLflow and lineage")
    a = p.parse_args()
    if a.terraform:
        # Placeholders keep the committed file identical on every machine; Terraform fills them at apply time
        a.out, a.processing_instance, a.mlflow_uri = TERRAFORM_OUT, TERRAFORM_PROCESSING_INSTANCE, MLFLOW_PLACEHOLDER
        lineage = {"git_commit": COMMIT_PLACEHOLDER, "training_data": TRAIN_DATA,
                   "definition_built_utc": BUILT_PLACEHOLDER}
    else:
        lineage = {"git_commit": a.commit or git_commit(), "training_data": TRAIN_DATA,
                   "definition_built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    steps, after = [prep_step(a.processing_instance, cleaning=True), prep_step(a.processing_instance)], None
    for level in LEVELS:
        steps += steps_for(level, after, a.processing_instance, lineage, a.mlflow_uri)
        if a.one_at_a_time:
            after = f"Train{level.capitalize()}"
    definition = {"Version": "2020-12-01", "Metadata": {},
                  "Parameters": [{"Name": "MinLift", "Type": "Float", "DefaultValue": 10.0},
                                 {"Name": "MinRecall", "Type": "Float", "DefaultValue": 0.30}],
                  "Steps": steps}
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(definition, f, indent=2)
    print(f"Wrote {a.out}: {len(steps)} top-level steps, {len(LEVELS)} levels, "
          f"{'one at a time' if a.one_at_a_time else 'in parallel'}, evaluation on {a.processing_instance}, "
          f"commit {lineage['git_commit']}")


if __name__ == "__main__":
    main()
