"""Static checks on the infrastructure files: valid JSON, least-privilege IAM, workflows wired correctly."""
import json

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
    called = {n if n.startswith("arn:") else f"arn:aws:lambda:us-east-1:278634873542:function:{n}" for n in names}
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
        assert a["AlarmName"] == name and a["AlarmActions"] == ["arn:aws:sns:us-east-1:278634873542:panic-alerts"]
