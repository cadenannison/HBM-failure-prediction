"""The approval check: the promotion rules hold, a regression is called out, and the printed command carries evidence."""
import io
import json

from conftest import load

approve = load("reliability/approve.py", "approve")


def version(v, ap=0.30, lift=14.0, floor_met=1, recall=0.61, recipe="v4", commit="0123456789abcdef", status="PendingManualApproval",
            data="s3://panic-dev-data-701145280839/processed/calchas/"):
    lineage = {"git_commit": commit} if commit else {}
    if data:
        lineage["training_data"] = data
    return {"version": v, "status": status, "lineage": lineage,
            "report": {"lift": lift, "meets_precision_floor": floor_met, "precision": 0.22, "precision_floor": 0.10,
                       "recall": recall, "average_precision": ap, "recipe": recipe}}


def test_a_better_version_passes_and_the_command_carries_the_evidence():
    passed, lines = approve.check(version(5, ap=0.31), version(4, ap=0.30, status="Approved"))
    assert passed and not any(line.startswith("WARNING") for line in lines)
    cmd = approve.approve_command("row", version(5, ap=0.31), version(4, ap=0.30))
    assert cmd.startswith("aws sagemaker update-model-package --model-package-arn arn:aws:sagemaker:us-east-1:")
    assert "model-package/panic-row/5 " in cmd and "--model-approval-status Approved" in cmd
    desc = cmd.split('--approval-description "', 1)[1].rstrip('"')
    assert "lift 14.0" in desc and "champion v4" in desc and "commit 0123456789ab" in desc


def test_small_drop_within_tolerance_passes_but_a_regression_fails_with_a_warning_line():
    assert approve.check(version(5, ap=0.285), version(4, ap=0.30))[0]
    passed, lines = approve.check(version(5, ap=0.27), version(4, ap=0.30))
    assert not passed
    assert any(line.startswith("WARNING: regression vs champion v4") for line in lines)


def test_champion_from_another_recipe_is_advisory_only():
    passed, lines = approve.check(version(5, ap=0.20), version(3, ap=0.45, recipe="v3"))
    assert passed
    assert any("do not compare" in line for line in lines)


def test_lift_recall_floor_precision_floor_and_lineage_each_block():
    assert not approve.check(version(5, lift=9.9), None)[0]
    assert not approve.check(version(5, floor_met=0), None)[0]
    assert not approve.check(version(5, recall=0.29), None)[0]
    assert not approve.check(version(5, commit=None), None)[0]
    assert not approve.check(version(5, commit="abc-dirty"), None)[0]
    assert not approve.check(version(5, data=None), None)[0]
    passed, lines = approve.check(version(1), None)
    assert passed and any("first model" in line for line in lines)


class FakeSageMaker:
    def __init__(self, packages):
        self.packages = packages  # {version: (status, metadata)}

    def describe_model_package(self, ModelPackageName):
        v = int(ModelPackageName.rsplit("/", 1)[1])
        status, meta = self.packages[v]
        return {"ModelApprovalStatus": status, "CustomerMetadataProperties": meta, "ModelMetrics": {"ModelQuality": {
            "Statistics": {"S3Uri": f"s3://bucket/artifacts/pipeline/run{v}/evaluation/row/evaluation.json"}}}}

    def list_model_packages(self, ModelPackageGroupName, ModelApprovalStatus, MaxResults, NextToken=None):
        assert ModelPackageGroupName == "panic-row"
        items = [{"ModelPackageVersion": v} for v, (s, _) in sorted(self.packages.items()) if s == ModelApprovalStatus]
        if NextToken is None:
            return {"ModelPackageSummaryList": items[:1], "NextToken": "page2"}
        return {"ModelPackageSummaryList": items[1:]}


class FakeS3:
    def get_object(self, Bucket, Key):
        v = int(Key.split("/run", 1)[1].split("/", 1)[0])
        return {"Body": io.BytesIO(json.dumps(version(v, ap=0.2 + v / 100)["report"]).encode())}


def test_registry_reads_find_the_newest_approved_champion_below_the_challenger():
    sm = FakeSageMaker({2: ("Approved", {}), 4: ("Approved", {}), 5: ("PendingManualApproval", {"git_commit": "x"}),
                        6: ("Approved", {})})
    assert approve.find_champion(sm, "row", 5) == 4
    assert approve.find_champion(sm, "row", 2) is None
    v = approve.read_version(sm, FakeS3(), "row", 5)
    assert v["status"] == "PendingManualApproval" and v["report"]["average_precision"] == 0.25
    assert v["lineage"] == {"git_commit": "x"}
