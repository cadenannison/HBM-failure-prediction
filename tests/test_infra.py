"""Static checks on the infrastructure files: valid JSON, least-privilege IAM, workflows wired correctly."""
import json
import re

import pytest

from conftest import ROOT

JSON_FILES = sorted(p for d in ("infra", "statemachine") for p in (ROOT / d).rglob("*.json"))
POLICIES = sorted((ROOT / "infra" / "iam").glob("*-policy.json"))
# Actions AWS does not let you scope to a resource, so "*" is the only option
UNSCOPABLE = {"ecr:GetAuthorizationToken", "ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer",
              "ecr:BatchGetImage", "states:SendTaskSuccess", "states:SendTaskFailure"}


def as_list(x):
    return x if isinstance(x, list) else [x]


def statements(path):
    return json.loads(path.read_text())["Statement"]


@pytest.mark.parametrize("path", JSON_FILES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_json_is_valid(path):
    json.loads(path.read_text())


@pytest.mark.parametrize("path", POLICIES, ids=lambda p: p.name)
def test_policies_are_least_privilege(path):
    for s in statements(path):
        actions = as_list(s["Action"])
        assert s["Effect"] == "Allow"
        assert not any(a == "*" or a.endswith(":*") for a in actions), f"wildcard action in {s.get('Sid')}"
        if "*" in as_list(s["Resource"]):
            assert "Condition" in s or set(actions) <= UNSCOPABLE, f"unscoped resource in {s.get('Sid')}"


def asl(name):
    return json.loads((ROOT / "statemachine" / f"{name}.asl.json").read_text())


def targets(state):
    out = [state.get("Next"), state.get("Default")]
    out += [c.get("Next") for c in state.get("Choices", []) + state.get("Catch", [])]
    return [t for t in out if t]


@pytest.mark.parametrize("name", ["panic-actions", "panic-hourly"])
def test_workflow_transitions_exist_and_every_state_is_reachable(name):
    d = asl(name)
    states = d["States"]
    seen, todo = set(), [d["StartAt"]]
    while todo:
        s = todo.pop()
        if s in seen:
            continue
        assert s in states, f"{name}: transition to missing state {s}"
        seen.add(s)
        todo += targets(states[s])
    assert seen == set(states), f"{name}: unreachable {set(states) - seen}"


@pytest.mark.parametrize("name, policy", [("panic-hourly", "hourly-states-policy"), ("panic-actions", "states-policy")])
def test_workflow_role_may_invoke_every_lambda_it_calls(name, policy):
    names = {s["Parameters"]["FunctionName"] for s in asl(name)["States"].values()
             if s.get("Type") == "Task" and "lambda:invoke" in s["Resource"]}
    called = {n if n.startswith("arn:") else f"arn:aws:lambda:us-east-1:701145280839:function:{n}" for n in names}
    allowed = {r for st in statements(ROOT / "infra" / "iam" / f"{policy}.json")
               if "lambda:InvokeFunction" in as_list(st["Action"]) for r in as_list(st["Resource"])}
    assert called and called <= allowed


def test_schedule_starts_the_hourly_workflow_and_may_do_so():
    target = json.loads((ROOT / "infra" / "scheduler" / "panic-hourly-target.json").read_text())
    assert target["Arn"].endswith(":stateMachine:panic-hourly")
    allowed = [r for st in statements(ROOT / "infra" / "iam" / "scheduler-policy.json") for r in as_list(st["Resource"])]
    assert target["Arn"] in allowed


def test_every_alarm_emails_the_team_and_is_on_the_dashboard():
    alarms = {p.stem: json.loads(p.read_text()) for p in (ROOT / "infra" / "monitoring" / "alarms").glob("*.json")}
    dashboard = json.loads((ROOT / "infra" / "monitoring" / "dashboard.json").read_text())
    shown = {a.rsplit(":", 1)[1] for w in dashboard["widgets"] if w["type"] == "alarm" for a in w["properties"]["alarms"]}
    assert alarms and shown == set(alarms)
    for name, a in alarms.items():
        assert a["AlarmName"] == name and a["AlarmActions"] == ["arn:aws:sns:us-east-1:701145280839:panic-alerts"]


RETRAINING = (ROOT / "infra" / "terraform" / "modules" / "retraining" / "main.tf").read_text(encoding="utf-8")
DEV = ROOT / "infra" / "terraform" / "environments" / "dev"


def test_retrain_trigger_may_only_start_the_training_pipeline():
    (s,) = statements(ROOT / "infra" / "iam" / "retrain-trigger-policy.json")
    assert as_list(s["Action"]) == ["sagemaker:StartPipelineExecution"]
    assert as_list(s["Resource"]) == ["arn:aws:sagemaker:us-east-1:701145280839:pipeline/panic-training"]


def test_only_scheduler_and_events_may_assume_the_retrain_trigger_role():
    (s,) = statements(ROOT / "infra" / "iam" / "retrain-trigger-trust.json")
    assert s["Action"] == "sts:AssumeRole" and set(s["Principal"]) == {"Service"}
    assert sorted(as_list(s["Principal"]["Service"])) == ["events.amazonaws.com", "scheduler.amazonaws.com"]
    main = (DEV / "main.tf").read_text(encoding="utf-8")
    assert re.search(r'"panic-retrain-trigger"\s+= \{ trust = "retrain-trigger-trust.json", '
                     r'policy = "retrain-trigger-policy.json" \}', main)


def test_drift_rule_fires_only_when_one_of_the_two_alarms_enters_alarm():
    assert re.search(r'source\s+= \["aws.cloudwatch"\]', RETRAINING)
    assert re.search(r'"detail-type"\s+= \["CloudWatch Alarm State Change"\]', RETRAINING)
    names = json.loads(re.search(r"alarmName\s+= (\[.*?\])", RETRAINING).group(1))
    assert sorted(names) == ["panic-drift", "panic-live-recall"]
    for name in names:
        assert (ROOT / "infra" / "monitoring" / "alarms" / f"{name}.json").exists()
    assert re.findall(r"state\s+= \{ value = (\[.*?\]) \}", RETRAINING) == ['["ALARM"]']


def test_pausing_disables_both_retraining_triggers():
    for switch in ("weekly_enabled", "drift_enabled"):
        assert re.search(rf'state\s+= !var.paused && var.{switch} \? "ENABLED" : "DISABLED"', RETRAINING), switch


def test_weekly_schedule_sends_the_fields_the_api_requires():
    assert re.search(r"PipelineName\s+= var.pipeline_name", RETRAINING)
    assert '"panic-retrain-weekly-<aws.scheduler.execution-id>"' in RETRAINING


def test_weekly_retraining_is_off_by_default():
    for name in ("terraform.tfvars", "variables.tf"):
        text = (DEV / name).read_text(encoding="utf-8")
        assert re.findall(r"(?m)^\s*weekly_enabled\s*=\s*(\w+)$", text)[-1] == "false", name


def test_weekly_request_token_is_new_on_every_run_and_long_enough():
    (prefix,) = re.findall(r'ClientRequestToken\s+= "([^"<]*)<aws\.scheduler\.execution-id>"', RETRAINING)
    example_id = "d32c5kddcf5bb8c3"  # the execution-id example in the Scheduler user guide
    assert 32 <= len(prefix + example_id) <= 128
    # jsonencode escapes < and >; Scheduler only fills in the literal form
    assert r'"\\u003c", "<"), "\\u003e", ">")' in RETRAINING
