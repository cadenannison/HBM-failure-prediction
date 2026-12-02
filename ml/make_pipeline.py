"""Build the PANIC SageMaker Pipeline definition (no SageMaker SDK needed).

For each level: Train -> Evaluate -> Check (lift >= MinLift) -> Register (pending approval).
Lift = average precision / failure rate on held-out failure episodes: how much better than chance the
model ranks real failures. Threshold-free, so it stays stable with few failure episodes.
Writes build/pipeline.json for:  aws sagemaker create-pipeline --pipeline-definition file://build/pipeline.json

    python ml/make_pipeline.py                 # all four levels train at once
    python ml/make_pipeline.py --one-at-a-time # trainings take turns (low quota)
"""
import argparse
import json
import os

ACCOUNT = "278634873542"
REGION = "us-east-1"
BUCKET = f"panic-dev-data-{ACCOUNT}"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/panic-sagemaker-execution"
IMAGE = "683313688378.dkr.ecr.us-east-1.amazonaws.com/sagemaker-xgboost:1.7-1"
LEVELS = ["row", "col", "bank", "server"]
CODE = f"s3://{BUCKET}/artifacts/code"


def run_path(*parts):
    """s3://<bucket>/artifacts/pipeline/<execution id>/<parts...>"""
    return {"Std:Join": {"On": "/", "Values": [f"s3://{BUCKET}/artifacts/pipeline",
                                               {"Get": "Execution.PipelineExecutionId"}, *parts]}}


def steps_for(level, after, processing_instance):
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
                "S3DataType": "S3Prefix", "S3Uri": f"s3://{BUCKET}/processed/calchas/",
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
            "CustomerMetadataProperties": {"level": level, "project": "panic"},
        },
    }
    check = {
        "Name": f"Check{L}", "Type": "Condition",
        "Arguments": {
            "Conditions": [{"Type": "GreaterThanOrEqualTo",
                            "LeftValue": {"Std:JsonGet": {"PropertyFile": {"Get": f"Steps.Evaluate{L}.PropertyFiles.Evaluation{L}"},
                                                          "Path": "lift"}},
                            "RightValue": {"Get": "Parameters.MinLift"}}],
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
    a = p.parse_args()
    steps, after = [], None
    for level in LEVELS:
        steps += steps_for(level, after, a.processing_instance)
        if a.one_at_a_time:
            after = f"Train{level.capitalize()}"
    definition = {"Version": "2020-12-01", "Metadata": {},
                  "Parameters": [{"Name": "MinLift", "Type": "Float", "DefaultValue": 10.0}],
                  "Steps": steps}
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(definition, f, indent=2)
    print(f"Wrote {a.out}: {len(steps)} top-level steps, {len(LEVELS)} levels, "
          f"{'one at a time' if a.one_at_a_time else 'in parallel'}, evaluation on {a.processing_instance}")


if __name__ == "__main__":
    main()
