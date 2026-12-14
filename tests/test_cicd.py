"""The Lab 4 CI/CD stack: pipeline.yaml (CloudFormation), buildspec.yml (CodeBuild) and the Terraform that deploys it.

Text checks, like tests/test_host_account.py: no AWS, no terraform binary. They hold the pieces to each other so a
rename in one does not silently break another (the class's buildspec failed for months on such a mismatch).
"""
import re

import yaml

from conftest import ROOT, load

make_pipeline = load("ml/make_pipeline.py", "panic_make_pipeline_cicd")
gate = (ROOT / "tests" / "gates" / "test_model_gate.py").read_text(encoding="utf-8")


class CfnLoader(yaml.SafeLoader):
    """Reads CloudFormation's short tags (!Sub, !Ref, !GetAtt) as plain values."""


CfnLoader.add_multi_constructor("!", lambda loader, suffix, node: (
    loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else loader.construct_sequence(node)))

TEMPLATE = yaml.load((ROOT / "pipeline.yaml").read_text(encoding="utf-8"), Loader=CfnLoader)
RESOURCES = TEMPLATE["Resources"]
BUILDSPEC = yaml.safe_load((ROOT / "buildspec.yml").read_text(encoding="utf-8"))
CICD_TF = (ROOT / "infra" / "terraform" / "modules" / "cicd" / "main.tf").read_text(encoding="utf-8")
DEV_TF = (ROOT / "infra" / "terraform" / "environments" / "dev" / "main.tf").read_text(encoding="utf-8")


def commands(phase):
    return "\n".join(BUILDSPEC["phases"][phase]["commands"])


def codebuild_actions():
    statements = RESOURCES["CodeBuildRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    actions = []
    for s in statements:
        actions += s["Action"] if isinstance(s["Action"], list) else [s["Action"]]
    return set(actions)


def test_pipeline_is_source_build_then_a_person_approves():
    stages = RESOURCES["Pipeline"]["Properties"]["Stages"]
    assert [s["Name"] for s in stages] == ["Source", "Build", "ManualApproval"]
    approval = stages[2]["Actions"][0]
    assert approval["ActionTypeId"]["Provider"] == "Manual"
    assert approval["Configuration"]["NotificationArn"] == "ModelApprovalTopic"


def test_a_failed_build_alarms_on_codebuilds_own_metric_and_the_alarm_can_publish():
    alarm = RESOURCES["BuildFailureAlarm"]["Properties"]
    assert (alarm["Namespace"], alarm["MetricName"]) == ("AWS/CodeBuild", "FailedBuilds")
    assert alarm["AlarmActions"] == ["ModelApprovalTopic"]
    publishers = {s["Principal"]["Service"] for s in
                  RESOURCES["ModelApprovalTopicPolicy"]["Properties"]["PolicyDocument"]["Statement"]}
    assert publishers == {"codepipeline.amazonaws.com", "cloudwatch.amazonaws.com"}


def test_the_model_gates_run_in_build_against_this_runs_outputs():
    assert "tests/gates" not in commands("pre_build")
    build = commands("build")
    assert "pytest tests/gates" in build and "--eval-metrics-dir" in build
    assert build.index("ci_collect.py") < build.index("pytest tests/gates")
    assert "--eval-metrics-dir" in (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")


def test_a_failed_build_rejects_what_it_registered_and_ci_never_approves():
    post = commands("post_build")
    assert "CODEBUILD_BUILD_SUCCEEDING" in post and "--model-approval-status Rejected" in post
    assert "/tmp/registered_packages.txt" in post and "--registered-out /tmp/registered_packages.txt" in commands("build")
    for phase in BUILDSPEC["phases"]:
        assert "Approved" not in commands(phase), "approval is a person's decision"


def test_terraform_owns_the_training_pipeline_definition():
    actions = codebuild_actions()
    assert not {"sagemaker:CreatePipeline", "sagemaker:UpdatePipeline", "iam:PassRole"} & actions
    assert "sagemaker:StartPipelineExecution" in actions
    assert "--upsert" not in commands("build")


def test_the_build_uploads_the_code_the_pipeline_definition_reads():
    build = commands("build")
    code = make_pipeline.CODE.replace(make_pipeline.BUCKET, "${DATA_BUCKET}")
    assert f'"{code}/sourcedir.tar.gz"' in build and f'"{code}/evaluate.py"' in build
    assert "tar -czf sourcedir.tar.gz -C ml train.py tracking.py" in build


def test_every_file_that_changes_a_model_or_its_gate_triggers_a_run():
    paths = RESOURCES["Pipeline"]["Properties"]["Triggers"][0]["GitConfiguration"]["Push"][0]["FilePaths"]["Includes"]
    for needed in ("ml/train.py", "ml/tracking.py", "ml/evaluate.py", "reliability/approve.py", "buildspec.yml",
                   "scripts/ci_collect.py", "tests/gates/**"):
        assert needed in paths


def test_the_gate_blocks_on_exactly_the_levels_that_are_served():
    served = re.findall(r'"(\w+)"', re.search(r"levels\s*=\s*\[([^\]]*)\]", DEV_TF).group(1))
    blocking = re.findall(r'"(\w+)"', re.search(r"SERVED = \(([^)]*)\)", gate).group(1))
    assert blocking == served == ["row", "col", "bank"]


def test_terraform_deploys_the_stack_with_every_required_parameter():
    assert 'template_file     = "${local.repo_root}/pipeline.yaml"' in DEV_TF
    required = [name for name, p in TEMPLATE["Parameters"].items() if "Default" not in p]
    for name in required:
        assert re.search(rf"^\s*{name}\s*=", CICD_TF, re.M), f"modules/cicd does not pass {name}"
    assert 'capabilities  = ["CAPABILITY_NAMED_IAM"]' in CICD_TF


def test_the_codebuild_role_only_reads_and_writes_what_the_build_needs():
    statements = RESOURCES["CodeBuildRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    for s in statements:
        actions = s["Action"] if isinstance(s["Action"], list) else [s["Action"]]
        assert not any(a.endswith(":*") or a == "*" for a in actions), s["Sid"]
        if s["Resource"] == "*":
            assert s["Sid"] == "BuildOutcomeMetric" and "Condition" in s   # PutMetricData has no resource ARN
