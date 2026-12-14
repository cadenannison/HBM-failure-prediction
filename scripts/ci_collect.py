"""Collect what one panic-training run produced, for CodeBuild's model gates (buildspec.yml, build phase).

The class's Lab 4 buildspec downloads the run's evaluation_metrics.json and model artifact, attaches lineage, and
then runs tests/test_model.py against them. PANIC trains four levels in one run, so this does the downloading for
each level and leaves the judging to tests/gates/test_model_gate.py:

    python scripts/ci_collect.py --execution-arn <arn> --out /tmp/gates --registered-out /tmp/registered.txt \
        --commit <sha> --build-id <CodeBuild build id>

For each level it writes
    <out>/<level>.json            the registered version and the current champion, read the way
                                  reliability/approve.py reads them (so the gate and the approval check agree)
    <out>/<level>/model.tar.gz    the trained model, for the artifact checks
and lists every package ARN this run registered in --registered-out, so post_build can reject them if a gate fails.
A level whose Register step did not run (the pipeline's own lift and recall check stopped it) is written with
"registered": false.

Lineage (the class's scripts/lab4-lineage.py): with --commit, each registered version also records ci_commit,
ci_build and pipeline_execution in its CustomerMetadataProperties, next to the git_commit and training_data the
pipeline definition already records. The existing properties are read and sent back with the new ones, so nothing
the pipeline wrote is lost.
"""
import argparse
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "reliability"))
import approve  # noqa: E402  (one implementation of the promotion rules: the gate calls approve.check)

LEVELS = ("row", "col", "bank", "server")


def steps_by_name(sagemaker, execution_arn):
    steps, token = {}, None
    while True:
        kw = {"PipelineExecutionArn": execution_arn}
        if token:
            kw["NextToken"] = token
        resp = sagemaker.list_pipeline_execution_steps(**kw)
        for s in resp["PipelineExecutionSteps"]:
            steps[s["StepName"]] = s
        token = resp.get("NextToken")
        if not token:
            return steps


def record_lineage(sagemaker, package_arn, commit, build_id, execution_arn):
    current = sagemaker.describe_model_package(ModelPackageName=package_arn).get("CustomerMetadataProperties", {})
    merged = {**current, "ci_commit": commit, "ci_build": build_id or "local", "pipeline_execution": execution_arn}
    sagemaker.update_model_package(ModelPackageArn=package_arn, CustomerMetadataProperties=merged)


def collect(sagemaker, s3, execution_arn, out, registered_out=None, commit=None, build_id=None):
    """Write each level's record and model. Returns {level: record}."""
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    steps = steps_by_name(sagemaker, execution_arn)
    registered, records = [], {}
    for level in LEVELS:
        name = level.capitalize()
        record = {"level": level, "registered": False, "train_status": steps.get(f"Train{name}", {}).get("StepStatus")}
        reg = steps.get(f"Register{name}", {})
        arn = reg.get("Metadata", {}).get("RegisterModel", {}).get("Arn")
        if reg.get("StepStatus") == "Succeeded" and arn:
            version = int(arn.rsplit("/", 1)[1])
            registered.append(arn)
            if commit:
                record_lineage(sagemaker, arn, commit, build_id, execution_arn)
            challenger = approve.read_version(sagemaker, s3, level, version)
            champ = approve.find_champion(sagemaker, level, version)
            record.update(registered=True, package_arn=arn, challenger=challenger,
                          champion=approve.read_version(sagemaker, s3, level, champ) if champ else None)
        train_step = steps.get(f"Train{name}", {})
        job_arn = train_step.get("Metadata", {}).get("TrainingJob", {}).get("Arn")
        if job_arn and train_step.get("StepStatus") == "Succeeded":
            job = sagemaker.describe_training_job(TrainingJobName=job_arn.rsplit("/", 1)[1])
            uri = job["ModelArtifacts"]["S3ModelArtifacts"]
            bucket, key = uri[len("s3://"):].split("/", 1)
            (out / level).mkdir(exist_ok=True)
            s3.download_file(bucket, key, str(out / level / "model.tar.gz"))
            record["model_artifact"] = uri
        (out / f"{level}.json").write_text(json.dumps(record, indent=2, default=str))
        records[level] = record
        print(f"{level}: " + (f"registered {record['package_arn']}" if record["registered"]
                              else f"not registered (train {record['train_status']})"))
    if registered_out:
        pathlib.Path(registered_out).write_text("\n".join(registered) + ("\n" if registered else ""))
    return records


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--execution-arn", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--registered-out", default=None)
    p.add_argument("--commit", default=None, help="source commit this build trained (CODEBUILD_RESOLVED_SOURCE_VERSION)")
    p.add_argument("--build-id", default=None, help="CodeBuild build id (CODEBUILD_BUILD_ID)")
    a = p.parse_args(argv)
    import boto3
    session = boto3.Session(region_name=os.environ.get("AWS_REGION", approve.REGION))
    collect(session.client("sagemaker"), session.client("s3"), a.execution_arn, a.out, a.registered_out,
            commit=a.commit, build_id=a.build_id)


if __name__ == "__main__":
    main()
