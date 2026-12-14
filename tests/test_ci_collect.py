"""scripts/ci_collect.py: what CodeBuild hands the model gates after a panic-training run (stub AWS clients)."""
import io
import json

from conftest import load

collect = load("scripts/ci_collect.py", "panic_ci_collect")
ARN = "arn:aws:sagemaker:us-east-1:701145280839:pipeline/panic-training/execution/abc123"


class StubSageMaker:
    def __init__(self, steps, approved=()):
        self.steps, self.approved, self.updates = steps, approved, {}

    def list_pipeline_execution_steps(self, PipelineExecutionArn, NextToken=None):
        assert PipelineExecutionArn == ARN
        half = len(self.steps) // 2
        if NextToken is None:
            return {"PipelineExecutionSteps": self.steps[:half], "NextToken": "page2"}
        return {"PipelineExecutionSteps": self.steps[half:]}

    def describe_training_job(self, TrainingJobName):
        return {"ModelArtifacts": {"S3ModelArtifacts": f"s3://panic-dev-data-701145280839/models/{TrainingJobName}/output/model.tar.gz"}}

    def describe_model_package(self, ModelPackageName):
        level, version = ModelPackageName.rsplit("/", 2)[1:]
        return {"ModelApprovalStatus": "Approved" if int(version) in self.approved else "PendingManualApproval",
                "ModelMetrics": {"ModelQuality": {"Statistics": {
                    "S3Uri": f"s3://panic-dev-data-701145280839/artifacts/evaluations/{level}/{version}.json"}}},
                "CustomerMetadataProperties": {"git_commit": "ff9cf9b", "training_data": "s3://x/processed/calchas/"}}

    def update_model_package(self, ModelPackageArn, CustomerMetadataProperties):
        self.updates[ModelPackageArn] = CustomerMetadataProperties

    def list_model_packages(self, ModelPackageGroupName, ModelApprovalStatus, MaxResults, NextToken=None):
        return {"ModelPackageSummaryList": [{"ModelPackageVersion": v} for v in self.approved]}


class StubS3:
    def __init__(self):
        self.downloads = []

    def get_object(self, Bucket, Key):
        version = int(Key.rsplit("/", 1)[1].split(".")[0])
        return {"Body": io.BytesIO(json.dumps({"lift": 50.0 + version, "average_precision": 0.25}).encode())}

    def download_file(self, bucket, key, target):
        self.downloads.append(key)
        with open(target, "wb") as f:
            f.write(b"model")


def step(name, status, **metadata):
    return {"StepName": name, "StepStatus": status, "Metadata": metadata}


def run_steps():
    steps = []
    for level, version in (("Row", 7), ("Col", 4), ("Bank", 5)):
        steps.append(step(f"Train{level}", "Succeeded", TrainingJob={"Arn": f"arn:aws:sagemaker:us-east-1:1:training-job/job-{level.lower()}"}))
        steps.append(step(f"Register{level}", "Succeeded",
                          RegisterModel={"Arn": f"arn:aws:sagemaker:us-east-1:701145280839:model-package/panic-{level.lower()}/{version}"}))
    steps.append(step("TrainServer", "Succeeded", TrainingJob={"Arn": "arn:aws:sagemaker:us-east-1:1:training-job/job-server"}))
    steps.append(step("CheckServer", "Succeeded"))   # the pipeline's lift gate said no: no RegisterServer step
    return steps


def test_collect_writes_every_level_and_lists_what_was_registered(tmp_path):
    s3 = StubS3()
    records = collect.collect(StubSageMaker(run_steps(), approved=(3,)), s3, ARN, tmp_path / "gates",
                              tmp_path / "registered.txt")
    assert {lv for lv, r in records.items() if r["registered"]} == {"row", "col", "bank"}
    assert records["server"]["registered"] is False
    row = json.loads((tmp_path / "gates" / "row.json").read_text())
    assert row["challenger"]["version"] == 7 and row["challenger"]["report"]["lift"] == 57.0
    assert row["champion"]["version"] == 3        # newest Approved version below the challenger
    for level in ("row", "col", "bank", "server"):
        assert (tmp_path / "gates" / level / "model.tar.gz").is_file()
    registered = (tmp_path / "registered.txt").read_text().split()
    assert registered == [f"arn:aws:sagemaker:us-east-1:701145280839:model-package/panic-{lv}/{v}"
                          for lv, v in (("row", 7), ("col", 4), ("bank", 5))]


def test_first_model_for_a_level_has_no_champion(tmp_path):
    records = collect.collect(StubSageMaker(run_steps()), StubS3(), ARN, tmp_path)
    assert records["bank"]["champion"] is None


def test_a_failed_register_step_is_not_listed_for_rejection(tmp_path):
    steps = [s if s["StepName"] != "RegisterCol" else dict(s, StepStatus="Failed") for s in run_steps()]
    collect.collect(StubSageMaker(steps), StubS3(), ARN, tmp_path / "g", tmp_path / "r.txt")
    assert "panic-col" not in (tmp_path / "r.txt").read_text()


def test_ci_lineage_is_added_without_losing_the_pipelines_lineage(tmp_path):
    sm = StubSageMaker(run_steps())
    collect.collect(sm, StubS3(), ARN, tmp_path, commit="0123abc", build_id="panic-ci:42")
    props = sm.updates["arn:aws:sagemaker:us-east-1:701145280839:model-package/panic-row/7"]
    assert props == {"git_commit": "ff9cf9b", "training_data": "s3://x/processed/calchas/",
                     "ci_commit": "0123abc", "ci_build": "panic-ci:42", "pipeline_execution": ARN}
    assert len(sm.updates) == 3     # only what this run registered


def test_without_a_commit_nothing_in_the_registry_changes(tmp_path):
    sm = StubSageMaker(run_steps())
    collect.collect(sm, StubS3(), ARN, tmp_path)
    assert sm.updates == {}


def test_a_failed_training_job_has_no_model_to_download(tmp_path):
    steps = [s if s["StepName"] != "TrainServer" else dict(s, StepStatus="Failed") for s in run_steps()]
    s3 = StubS3()
    collect.collect(StubSageMaker(steps), s3, ARN, tmp_path)
    assert not (tmp_path / "server" / "model.tar.gz").exists() and len(s3.downloads) == 3
