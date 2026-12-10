"""Build the PANIC SageMaker Pipeline definition (no SageMaker SDK needed).

For each level: Train -> Evaluate -> Check (lift >= MinLift and recall >= MinRecall) -> Register (pending approval).
MinRecall is the recall floor the build plan names: a model that misses most failures never reaches the registry.
Every registered version carries its lineage in CustomerMetadataProperties: the git commit this definition was built
from, the training data URI and when the definition was built (the model artifact path adds the execution id).
Lift = average precision / failure rate on held-out failure episodes: how much better than chance the
model ranks real failures. Threshold-free, so it stays stable with few failure episodes.
Writes build/pipeline.json for:  aws sagemaker create-pipeline --pipeline-definition file://build/pipeline.json

    python ml/make_pipeline.py                 # all four levels train at once
    python ml/make_pipeline.py --one-at-a-time # trainings take turns (low quota)
"""
import argparse
import json
import os
import subprocess
from datetime import datetime, timezone

ACCOUNT = "278634873542"
REGION = "us-east-1"
BUCKET = f"panic-dev-data-{ACCOUNT}"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/panic-sagemaker-execution"
IMAGE = "683313688378.dkr.ecr.us-east-1.amazonaws.com/sagemaker-xgboost:1.7-1"
LEVELS = ["row", "col", "bank", "server"]
CODE = f"s3://{BUCKET}/artifacts/code"
TRAIN_DATA = f"s3://{BUCKET}/processed/calchas/"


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


def steps_for(level, after, processing_instance, lineage):
    L = level.capitalize()
    model_uri = {"Get": f"Steps.Train{L}.ModelArtifacts.S3ModelArtifacts"}
    train = {
        "Name": f"Train{L}", "Type": "Training",
        "Arguments": {
            "AlgorithmSpecification": {"TrainingImage": IMAGE, "TrainingInputMode": "File"},
            "RoleArn": ROLE,
            "HyperParameters": {"sagemaker_program": "train.py",
                                "sagemaker_submit_directory": f"{CODE}/sourcedir.tar.gz",
                                "sagemaker_region": REGION, "level": level},
            "InputDataConfig": [{"ChannelName": "train", "InputMode": "File", "DataSource": {"S3DataSource": {
                "S3DataType": "S3Prefix", "S3Uri": TRAIN_DATA,
                "S3DataDistributionType": "FullyReplicated"}}}],
            "OutputDataConfig": {"S3OutputPath": run_path("training", level)},
            "ResourceConfig": {"InstanceType": "ml.m5.large", "InstanceCount": 1, "VolumeSizeInGB": 5},
            "StoppingCondition": {"MaxRuntimeInSeconds": 1800, "MaxWaitTimeInSeconds": 3600},
            "EnableManagedSpotTraining": True,
        },
    }
    if after:
        train["DependsOn"] = [after]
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
    a = p.parse_args()
    lineage = {"git_commit": a.commit or git_commit(), "training_data": TRAIN_DATA,
               "definition_built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    steps, after = [], None
    for level in LEVELS:
        steps += steps_for(level, after, a.processing_instance, lineage)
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
