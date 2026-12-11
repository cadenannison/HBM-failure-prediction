"""The training pipeline's promises: every level is gated, nothing is approved by a machine, approvals say why."""
import json
import re
import subprocess
import sys

import pytest

from conftest import ROOT


def definition(tmp_path, *args):
    out = tmp_path / "pipeline.json"
    subprocess.run([sys.executable, str(ROOT / "ml" / "make_pipeline.py"), "--out", str(out), *args],
                   check=True, capture_output=True)
    return json.loads(out.read_text())


def test_every_level_trains_evaluates_and_registers_only_through_the_gate(tmp_path):
    d = definition(tmp_path)
    params = {p["Name"]: p["DefaultValue"] for p in d["Parameters"]}
    assert params["MinLift"] >= 10 and params["MinRecall"] >= 0.30
    names = {s["Name"] for s in d["Steps"]}
    for level in ("Row", "Col", "Bank", "Server"):
        assert {f"Train{level}", f"Evaluate{level}", f"Check{level}"} <= names
        check = next(s for s in d["Steps"] if s["Name"] == f"Check{level}")
        conds = check["Arguments"]["Conditions"]
        gates = {c["LeftValue"]["Std:JsonGet"]["Path"]: c["RightValue"]["Get"] for c in conds}
        assert all(c["Type"] == "GreaterThanOrEqualTo" for c in conds)
        assert gates == {"lift": "Parameters.MinLift", "recall": "Parameters.MinRecall"}  # both must hold
        assert [s["Name"] for s in check["Arguments"]["IfSteps"]] == [f"Register{level}"]
        assert check["Arguments"]["ElseSteps"] == []
        assert f"Register{level}" not in names  # registering is reachable only through the gate


def test_the_pipeline_never_approves_a_model(tmp_path):
    for args in ((), ("--one-at-a-time",)):
        text = json.dumps(definition(tmp_path, *args))
        assert '"ModelApprovalStatus": "PendingManualApproval"' in text
        assert '"Approved"' not in text


def test_training_uses_spot_with_a_time_limit(tmp_path):
    for step in (s for s in definition(tmp_path)["Steps"] if s["Type"] == "Training"):
        args = step["Arguments"]
        assert args["EnableManagedSpotTraining"] is True
        stop = args["StoppingCondition"]
        assert stop["MaxRuntimeInSeconds"] <= stop["MaxWaitTimeInSeconds"] <= 3600


def test_every_manual_approval_in_the_runbooks_records_a_reason():
    for path in sorted((ROOT / "infra").glob("*.ps1")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "update-model-package" in line and "--model-approval-status Approved" in line:
                assert re.search(r'--approval-description "[^"]{20,}"', line), f"{path.name}: {line[:80]}"


def test_every_registered_version_records_its_lineage(tmp_path):
    d = definition(tmp_path, "--commit", "abc123")
    for level in ("Row", "Col", "Bank", "Server"):
        check = next(s for s in d["Steps"] if s["Name"] == f"Check{level}")
        meta = check["Arguments"]["IfSteps"][0]["Arguments"]["CustomerMetadataProperties"]
        assert meta["git_commit"] == "abc123"
        assert meta["training_data"].startswith("s3://") and meta["definition_built_utc"].endswith("Z")
        prep = next(s for s in d["Steps"] if s["Name"] == f"Prep{level}")
        uri = prep["Arguments"]["ProcessingInputs"][0]["S3Input"]["S3Uri"]
        # the recorded data is the data trained on: Prep reads it there and Train reads Prep's unchanged copy
        assert uri == f"{meta['training_data']}data_for_{level.lower()}-level_prediction.csv"
        assert all(isinstance(v, str) and len(v) <= 256 for v in meta.values())  # registry limits


@pytest.mark.parametrize("args,instance", [((), "ml.m5.large"), (("--one-at-a-time",), "ml.m5.large"),
                                           (("--processing-instance", "ml.t3.medium"), "ml.t3.medium")])
def test_every_level_is_checked_by_prep_before_train_reads_it(tmp_path, args, instance):
    steps = definition(tmp_path, *args)["Steps"]
    names = [s["Name"] for s in steps]
    by_name = {s["Name"]: s for s in steps}
    for level in ("Row", "Col", "Bank", "Server"):
        assert names.index(f"Prep{level}") < names.index(f"Train{level}")
        prep, evaluate = by_name[f"Prep{level}"]["Arguments"], by_name[f"Evaluate{level}"]["Arguments"]
        assert prep["AppSpecification"]["ImageUri"] == evaluate["AppSpecification"]["ImageUri"]
        assert prep["ProcessingResources"] == evaluate["ProcessingResources"]
        assert prep["ProcessingResources"]["ClusterConfig"]["InstanceType"] == instance
        outputs = {o["OutputName"] for o in prep["ProcessingOutputConfig"]["Outputs"]}
        assert outputs == {"train", "report"}
        channel = by_name[f"Train{level}"]["Arguments"]["InputDataConfig"][0]["DataSource"]["S3DataSource"]
        assert channel["S3Uri"] == {"Get": f"Steps.Prep{level}.ProcessingOutputConfig.Outputs['train'].S3Output.S3Uri"}
        register = by_name[f"Check{level}"]["Arguments"]["IfSteps"][0]["Arguments"]
        report = register["ModelMetrics"]["ModelDataQuality"]["Statistics"]["S3Uri"]["Std:Join"]["Values"]
        assert report == [{"Get": f"Steps.Prep{level}.ProcessingOutputConfig.Outputs['report'].S3Output.S3Uri"},
                          "prep.json"]
