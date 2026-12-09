"""Checks on the Terraform stack (infra/terraform) and the pause / rebuild wrappers (infra/teardown.ps1, rebuild.ps1).
CI also runs `terraform fmt -check` and `terraform validate`; these tests cover what those can't: that Terraform
adopts everything the hand-built runbooks created, that pausing loses nothing, and that data can't be destroyed."""
import json
import re

import pytest

from conftest import ROOT

INFRA = ROOT / "infra"
TF = INFRA / "terraform"
DEV = TF / "environments" / "dev"
TF_FILES = sorted(TF.rglob("*.tf"))
ALL_TF = "\n".join(p.read_text(encoding="utf-8") for p in TF_FILES)
IMPORTS = (DEV / "imports.tf").read_text(encoding="utf-8")
MAIN = (DEV / "main.tf").read_text(encoding="utf-8")
RUNBOOKS = "\n".join(p.read_text(encoding="utf-8") for p in sorted(INFRA.glob("[01]*.ps1")))
WRAPPERS = ["teardown.ps1", "rebuild.ps1", "terraform/tf.ps1", "terraform/environments/dev/import-api-ids.ps1"]
DESTRUCTIVE = ("terraform destroy", "state rm", "s3 rm", "s3 rb", "delete-", "-destroy", "Remove-Item -Recurse")


def module(name):
    return (TF / "modules" / name / "main.tf").read_text(encoding="utf-8")


def local_list(name):
    return re.findall(r'"([^"]+)"', re.search(rf"{name}\s*=\s*\[([^\]]*)\]", IMPORTS).group(1))


@pytest.mark.parametrize("name", WRAPPERS + ["terraform/environments/dev/terraform.tfvars"])
def test_windows_powershell_files_are_ascii(name):
    # Windows PowerShell 5.1 reads a file without a byte-order mark as ANSI; Set-Content -Encoding ascii rewrites tfvars
    (INFRA / name).read_bytes().decode("ascii")


@pytest.mark.parametrize("name", ["teardown.ps1", "rebuild.ps1"])
def test_pause_and_rebuild_only_flip_the_paused_switch_and_apply(name):
    text = (INFRA / name).read_text(encoding="utf-8")
    want = "true" if name == "teardown.ps1" else "false"
    assert f"'paused = {want}'" in text and "tf.ps1\") apply" in text
    assert not [cmd for cmd in DESTRUCTIVE if cmd in text]


def test_tfvars_has_the_switches_the_wrappers_edit():
    tfvars = (DEV / "terraform.tfvars").read_text(encoding="utf-8")
    assert len(re.findall(r"(?m)^paused\s*=\s*(true|false)\s*$", tfvars)) == 1
    for key in ("live_model_version", "shadow_model_version", "model_thresholds"):
        assert re.search(rf"(?m)^{key}\s*=", tfvars), key


def test_pausing_turns_off_everything_that_runs_or_pages():
    ml, wf, mon = module("ml"), module("workflows"), module("monitoring")
    assert len(re.findall(r"for_each\s*=\s*var\.paused", ml)) == 2  # live and shadow endpoints
    assert 'state               = var.paused ? "DISABLED" : "ENABLED"' in wf
    assert mon.count('var.paused ? "DISABLED" : "ENABLED"') == 1  # daily drift report
    assert "actions_enabled     = !var.paused" in mon


@pytest.mark.parametrize("address", [
    ("storage", "aws_s3_bucket"), ("storage", "aws_dynamodb_table"), ("data", "aws_sagemaker_feature_group"),
    ("ml", "aws_sagemaker_model_package_group"), ("monitoring", "aws_sns_topic")])
def test_stores_of_data_and_history_cannot_be_destroyed(address):
    name, rtype = address
    block = re.search(rf'resource "{rtype}" "[a-z_]+" \{{(.*?)\n\}}', module(name), re.S).group(1)
    assert "prevent_destroy = true" in block


def test_terraform_adopts_every_role_the_runbooks_created():
    created = set(re.findall(r"create-role --role-name ([a-z-]+)", RUNBOOKS))
    created |= {r[0] for r in re.findall(r'@\("(panic-[a-z-]+)","([a-z-]+\.json)","([a-z-]+\.json)"\)', RUNBOOKS)}
    assert created == set(local_list("existing_roles"))
    managed = set(re.findall(r'"(panic-[a-z-]+)"\s*=\s*\{ trust', MAIN))
    assert created <= managed
    for trust, policy in re.findall(r'trust = "([^"]+)", policy = "([^"]+)"', MAIN):
        assert (INFRA / "iam" / trust).is_file() and (INFRA / "iam" / policy).is_file()


def test_terraform_adopts_every_lambda_and_alarm():
    created = set(re.findall(r"create-function --function-name ([a-z-]+)", RUNBOOKS))
    assert created == set(local_list("existing_lambdas"))
    assert created == set(re.findall(r'"(panic-[a-z-]+)"\s*=\s*\{ src', module("workflows")))
    alarms = {p.stem for p in (INFRA / "monitoring" / "alarms").glob("*.json")}
    assert alarms == set(local_list("existing_alarms"))


def test_terraform_keeps_the_hand_built_names():
    for name in ("panic-actions", "panic-hourly", "panic-training", "panic-validate-ingest", "panic-alerts",
                 "panic-audit", "panic-api", "o4ej27ytq7", "default/panic-hourly", "PANIC"):
        assert name in ALL_TF, name


def test_deployed_models_follow_the_registry_versions_in_tfvars():
    ml = module("ml")
    assert 'model_package_name = "${local.package_arn}/panic-${each.value.level}/${each.value.version}"' in ml
    assert '["${each.key}-v${var.live_model_version}"]' in ml and '["${each.key}-v${var.shadow_model_version}"]' in ml
    tfvars = (DEV / "terraform.tfvars").read_text(encoding="utf-8")
    live = re.search(r"(?m)^live_model_version\s*=\s*(\d+)", tfvars).group(1)
    assert f'"{live}" = {{ row' in tfvars, "every deployed version needs its alert thresholds"


def test_the_pipeline_tracks_to_the_mlflow_app_not_a_tracking_server():
    ml = module("ml")
    assert 'replace(file(var.pipeline_definition_file), "__MLFLOW_TRACKING_URI__", aws_sagemaker_mlflow_app.this.arn)' in ml
    assert "aws_sagemaker_mlflow_tracking_server" not in ALL_TF  # $0.60/hour, the one Lab 3 warns about
    pipeline = json.loads((ROOT / "ml" / "pipeline.json").read_text())
    assert "__MLFLOW_TRACKING_URI__" in json.dumps(pipeline)


def test_scorer_settings_match_what_the_lambda_reads():
    code = (ROOT / "lambdas" / "score_hour" / "app.py").read_text(encoding="utf-8")
    for key in re.findall(r"^\s+([A-Z_]+)\s+= ", module("workflows"), re.M):
        if key in ("BUCKET", "TABLE"):
            continue
        if re.fullmatch(r"SHADOW_[A-Z]+_THRESHOLD", key):
            key = 'f"SHADOW_{lv.upper()}_THRESHOLD"'
        assert key in code, f"{key} is set by Terraform but never read by the scorer"


def test_scheduler_may_start_the_drift_report_it_is_given():
    policy = json.loads((INFRA / "iam" / "scheduler-policy.json").read_text())
    allowed = {a for s in policy["Statement"] for a in ([s["Action"]] if isinstance(s["Action"], str) else s["Action"])}
    assert {"states:StartExecution", "sagemaker:CreateProcessingJob", "iam:PassRole"} <= allowed
    assert '"panic-evidently-<aws.scheduler.execution-id>"' in module("monitoring")


def test_github_deploy_role_only_trusts_main_of_this_repo():
    trust = json.loads((INFRA / "iam" / "github-deploy-trust.json").read_text())["Statement"][0]
    subs = trust["Condition"]["StringLike"]["token.actions.githubusercontent.com:sub"]
    assert subs and all(s.endswith(":ref:refs/heads/main") and "cadenannison/" in s.lower() for s in subs)
    assert trust["Condition"]["StringEquals"]["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com"
