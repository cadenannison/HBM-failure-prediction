"""Offline checks for optional demo action permissions and pause behavior."""

import json
import re

from conftest import ROOT


TF = ROOT / "infra" / "terraform"
DEV = TF / "environments" / "dev"


def test_demo_action_policy_is_scoped_to_the_existing_demo_and_workflow():
    policy = json.loads((ROOT / "infra/iam/lambda-demo-action-policy.json").read_text())
    granted = {}
    for statement in policy["Statement"]:
        actions = statement["Action"] if isinstance(statement["Action"], list) else [statement["Action"]]
        for action in actions:
            granted[action] = statement["Resource"]
    assert granted == {
        "logs:CreateLogStream": "arn:aws:logs:us-east-1:701145280839:log-group:/aws/lambda/panic-demo-action:*",
        "logs:PutLogEvents": "arn:aws:logs:us-east-1:701145280839:log-group:/aws/lambda/panic-demo-action:*",
        "sagemaker:InvokeEndpoint": [
            "arn:aws:sagemaker:us-east-1:701145280839:endpoint/panic-bank-demo",
            "arn:aws:sagemaker:us-east-1:701145280839:endpoint/panic-row",
            "arn:aws:sagemaker:us-east-1:701145280839:endpoint/panic-col",
        ],
        "states:StartExecution": "arn:aws:states:us-east-1:701145280839:stateMachine:panic-actions",
    }


def test_demo_action_role_trust_is_limited_to_the_demo_lambda():
    trust = json.loads((ROOT / "infra/iam/lambda-demo-action-trust.json").read_text())["Statement"][0]
    assert trust["Principal"] == {"Service": "lambda.amazonaws.com"}
    assert trust["Condition"]["StringEquals"]["aws:SourceAccount"] == "701145280839"
    assert trust["Condition"]["ArnLike"]["aws:SourceArn"] == (
        "arn:aws:lambda:us-east-1:701145280839:function:panic-demo-action"
    )


def test_demo_action_is_opt_in_and_requires_the_bank_endpoint():
    variables = (DEV / "variables.tf").read_text()
    tfvars = (DEV / "terraform.tfvars").read_text()
    root = (DEV / "main.tf").read_text()
    predict = (TF / "modules/predict/main.tf").read_text()
    api = (TF / "modules/api/main.tf").read_text()
    assert re.search(r"(?m)^demo_actions_enabled\s*=\s*false\s*$", tfvars)
    assert "!var.demo_actions_enabled || var.demo_endpoint" in variables
    assert 'var.demo_actions_enabled ? module.iam.role_arns["panic-lambda-demo-action"] : null' in root
    assert predict.count("count            = var.demo_actions_enabled ? 1 : 0") >= 1
    assert 'var.demo_actions_enabled ? { "POST /demo/actions" = "demo_action" } : {}' in api
    assert 'authorization_type = "AWS_IAM"' in api
    assert 'each.key == "demo_action" ?' in api and "/$default/POST/demo/actions" in api


def test_pause_disables_demo_entry_and_rebuild_requires_explicit_opt_in():
    teardown = (ROOT / "infra/teardown.ps1").read_text()
    rebuild = (ROOT / "infra/rebuild.ps1").read_text()
    assert "'demo_actions_enabled = false'" in teardown
    assert teardown.index("'demo_actions_enabled = false'") < teardown.index('tf.ps1") apply')
    assert "if ($EnableDemoActions)" in rebuild and "'demo_actions_enabled = true'" in rebuild


def test_demo_app_user_is_opt_in_least_privilege_and_has_no_terraform_key():
    api = (TF / "modules/api/main.tf").read_text()
    decide = (ROOT / "lambdas/decide/app.py").read_text()
    assert api.count("count         = var.demo_actions_enabled ? 1 : 0") == 1  # the user
    assert 'resource "aws_iam_user" "demo_app"' in api and "force_destroy = true" in api
    assert 'name          = "panic-demo-app"' in api and 'DEMO_CALLER = "panic-demo-app"' in decide
    policy = api[api.index('resource "aws_iam_user_policy" "demo_app"'):api.index('output "demo_app_user_name"')]
    assert re.findall(r'Action\s*=\s*\[("[^"]+")\]', policy) == ['"execute-api:Invoke"']
    routes = re.findall(r'\$default/(GET|POST)/([a-z/]+)"', policy)
    assert sorted(routes) == sorted([("GET", "summary"), ("GET", "alerts"), ("GET", "scores"),
                                     ("POST", "predict"), ("POST", "demo/actions"), ("POST", "decisions")])
    assert '"*"' not in policy and "iam:" not in policy
    # A key made here would be stored in the Terraform state file; the person creates it by hand instead.
    assert not [p for p in TF.rglob("*.tf") if "aws_iam_access_key" in p.read_text()]


def test_demo_app_user_follows_the_demo_switch_so_pause_and_teardown_remove_it():
    api = (TF / "modules/api/main.tf").read_text()
    user = api[api.index('resource "aws_iam_user" "demo_app"'):api.index('resource "aws_iam_user_policy"')]
    assert "var.demo_actions_enabled" in user
    assert "'demo_actions_enabled = false'" in (ROOT / "infra/teardown.ps1").read_text()
