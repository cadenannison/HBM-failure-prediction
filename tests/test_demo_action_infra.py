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
        "sagemaker:InvokeEndpoint": "arn:aws:sagemaker:us-east-1:701145280839:endpoint/panic-bank-demo",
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
