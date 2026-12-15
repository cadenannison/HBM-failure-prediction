"""Prep is a prerequisite for every train; changed input cannot reach model fitting."""
import argparse
import csv
import io
import json

import pytest
import yaml

from conftest import ROOT, load

pipeline = load("ml/make_pipeline.py", "pipeline_with_prep")
prep = load("ml/prep.py", "pipeline_prep_validator")


@pytest.mark.parametrize("serial", [False, True])
def test_every_training_step_waits_for_global_prep_and_receives_its_report(tmp_path, monkeypatch, serial):
    output = tmp_path / "pipeline.json"
    args = ["make_pipeline", "--out", str(output)] + (["--one-at-a-time"] if serial else [])
    monkeypatch.setattr("sys.argv", args)
    pipeline.main()
    definition = json.loads(output.read_text())
    steps = {step["Name"]: step for step in definition["Steps"]}
    assert [s["Name"] for s in definition["Steps"][:2]] == ["Clean", "Prep"]
    assert steps["Prep"]["DependsOn"] == ["Clean"]
    assert steps["Prep"]["Type"] == "Processing"
    inputs = {item["InputName"]: item["S3Input"] for item in steps["Prep"]["Arguments"]["ProcessingInputs"]}
    assert inputs["data"]["S3Uri"] == {"Std:Join": {"On": "/", "Values": [
        {"Get": "Steps.Clean.ProcessingOutputConfig.Outputs['cleaned'].S3Output.S3Uri"}, "data"]}}
    clean_inputs = {item["InputName"]: item["S3Input"] for item in steps["Clean"]["Arguments"]["ProcessingInputs"]}
    assert clean_inputs["data"]["S3Uri"] == pipeline.TRAIN_DATA
    assert "--clean-output" in steps["Clean"]["Arguments"]["AppSpecification"]["ContainerArguments"]
    assert inputs["code"]["S3Uri"] == f"{pipeline.CODE}/sourcedir.tar.gz"
    assert steps["Prep"]["Arguments"]["ProcessingOutputConfig"]["Outputs"][0]["S3Output"]["S3UploadMode"] == "EndOfJob"
    previous = None
    for level in pipeline.LEVELS:
        step = steps[f"Train{level.capitalize()}"]
        expected = ["Prep"] + ([previous] if serial and previous else [])
        assert step["DependsOn"] == expected
        channels = {item["ChannelName"]: item for item in step["Arguments"]["InputDataConfig"]}
        assert channels["prep"]["DataSource"]["S3DataSource"]["S3Uri"] == {
            "Get": "Steps.Prep.ProcessingOutputConfig.Outputs['validation'].S3Output.S3Uri"}
        assert step["Arguments"]["HyperParameters"]["prep-report"] == "/opt/ml/input/data/prep/validation.json"
        assert step["Arguments"]["HyperParameters"]["cleaning-report"] == "/opt/ml/input/data/cleaning/cleaning.json"
        assert channels["cleaning"]["DataSource"]["S3DataSource"]["S3Uri"]["Std:Join"]["Values"][-1] == "cleaning.json"
        previous = step["Name"]


def test_all_upload_paths_bundle_the_same_validator_without_new_iam_grants():
    for path in ("infra/train.ps1", "buildspec.yml", "infra/ci/train.yml"):
        text = (ROOT / path).read_text()
        assert "train.py tracking.py prep.py" in text
    policy = json.loads((ROOT / "infra/iam/github-deploy-policy.json").read_text())
    upload = next(item for item in policy["Statement"] if item["Sid"] == "UploadTrainingCode")
    assert {arn.rsplit("/", 1)[-1] for arn in upload["Resource"]} == {"sourcedir.tar.gz", "evaluate.py"}
    assert "- ml/prep.py" in (ROOT / "pipeline.yaml").read_text()


def test_processing_entrypoint_extracts_only_the_named_script():
    app = pipeline.prep_step("ml.t3.medium")["Arguments"]["AppSpecification"]
    assert app["ContainerEntrypoint"][:2] == ["python3", "-c"]
    code = app["ContainerEntrypoint"][2]
    assert "extractfile('prep.py')" in code and "extractall" not in code
    compile(code, "prep-entrypoint", "exec")


def test_both_ci_definitions_include_prep_in_the_source_bundle():
    build = yaml.safe_load((ROOT / "buildspec.yml").read_text())
    assert "tar -czf sourcedir.tar.gz -C ml train.py tracking.py prep.py" in build["phases"]["build"]["commands"]
    assert "ml/prep.py" in (ROOT / "infra/ci/train.yml").read_text()


@pytest.mark.parametrize("change", ["bad_label", "changed_bytes"])
def test_invalid_or_changed_input_stops_before_fitting(tmp_path, monkeypatch, change):
    for level, filename in prep.FILES.items():
        stream = io.StringIO(newline="")
        csv.writer(stream).writerows([prep.COLUMNS[level], ["1"] * len(prep.COLUMNS[level])])
        (tmp_path / filename).write_text(stream.getvalue(), newline="")
    report_path = tmp_path / "report.json"
    prep.prepare(tmp_path, report_path)
    bank = tmp_path / prep.FILES["bank"]
    content = bank.read_bytes()
    bank.write_bytes(content.replace(b"\r\n", b"\n") if change == "changed_bytes" else content + content.splitlines()[1][:-1] + b"2\n")
    train = load("ml/train.py", f"train_reject_{change}")
    assert train.FILES == prep.FILES
    monkeypatch.setattr(train, "parse_args", lambda: argparse.Namespace(
        level="bank", precision_floor=None, train_dir=tmp_path, prep_report=report_path))
    monkeypatch.setattr(train, "fit_with_threshold", lambda *args: pytest.fail("invalid input reached fitting"))
    with pytest.raises(ValueError, match="(label must be 0 or 1|does not match)"):
        train.main()
