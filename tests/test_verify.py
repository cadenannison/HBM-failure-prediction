"""scripts/verify.py: the deployment and teardown evidence check (class pattern: verify-lab2, verify-lab6-teardown).

Stub AWS clients: a healthy running stack, a correct teardown, a teardown that left things on, and an empty account.
"""
import datetime as dt

from botocore.exceptions import ClientError

from conftest import load

verify = load("scripts/verify.py", "panic_verify")
T = dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.timezone.utc)


def missing(*_, **__):
    raise ClientError({"Error": {"Code": "ResourceNotFoundException", "Message": "not found"}}, "op")


class Stub:
    """Answers method calls from a dict; anything not listed is 'not found'."""

    def __init__(self, answers):
        self.answers = answers

    def __getattr__(self, name):
        answer = self.answers.get(name, missing)
        return answer if callable(answer) else (lambda *a, **k: answer)


def account(paused=False, endpoints=True, leftovers=False):
    state = "DISABLED" if paused else "ENABLED"
    alarms = [{"AlarmName": n, "ActionsEnabled": not paused, "StateValue": "OK"} for n in verify.ALARMS]
    live = endpoints and (not paused or leftovers)

    def endpoint(EndpointName):
        if not live:
            missing()
        return {"EndpointStatus": "InService"}

    services = {
        "sts": {"get_caller_identity": {"Account": verify.ACCOUNT, "Arn": f"arn:aws:iam::{verify.ACCOUNT}:user/PANIC-RJ"}},
        "s3": {"head_bucket": {}, "get_bucket_versioning": {"Status": "Enabled"},
               "get_public_access_block": {"PublicAccessBlockConfiguration": dict.fromkeys(
                   ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"), True)},
               "get_bucket_encryption": {"ServerSideEncryptionConfiguration": {"Rules": [
                   {"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}}},
        "dynamodb": {"describe_table": {"Table": {"TableStatus": "ACTIVE"}}},
        "glue": {"get_job": {"Job": {}}},
        "sagemaker": {
            "describe_feature_group": {"FeatureGroupStatus": "Created"},
            "list_mlflow_apps": {"Summaries": [{"Name": "panic-mlflow", "Status": "Created"}]},
            "describe_pipeline": {"PipelineStatus": "Active"},
            "list_pipeline_executions": {"PipelineExecutionSummaries": [
                {"PipelineExecutionStatus": "Succeeded", "StartTime": T}]},
            "list_model_packages": {"ModelPackageSummaryList": [{"ModelApprovalStatus": "Approved"},
                                                                {"ModelApprovalStatus": "Rejected"}]},
            "describe_endpoint": endpoint,
            "list_training_jobs": {"TrainingJobSummaries": [{"TrainingJobName": "pipelines-abc-TrainRow"}]
                                   if leftovers else []},
            "list_processing_jobs": {"ProcessingJobSummaries": []},
        },
        "lambda": {"get_function_configuration": {"State": "Active"}},
        "stepfunctions": {"list_state_machines": {"stateMachines": [{"name": n} for n in verify.STATE_MACHINES]}},
        "scheduler": {"get_schedule": {"State": "ENABLED" if leftovers else state}},
        "apigatewayv2": {"get_apis": {"Items": [{"Name": "panic-api", "ApiEndpoint": "https://voglyl9mih.execute-api"}]}},
        "sns": {"list_topics": {"Topics": [{"TopicArn": f"arn:aws:sns:us-east-1:{verify.ACCOUNT}:panic-alerts"}]},
                "list_subscriptions_by_topic": {"Subscriptions": [{"SubscriptionArn": "arn:aws:sns:x"}]}},
        "cloudwatch": {"describe_alarms": {"MetricAlarms": alarms}, "get_dashboard": {}},
        "cloudformation": {"describe_stacks": {"Stacks": [{"StackStatus": "CREATE_COMPLETE"}]}},
        "codeconnections": {"list_connections": {"Connections": [
            {"ConnectionName": "panic-github", "ConnectionStatus": "AVAILABLE"}]}},
        "codebuild": {"list_builds_for_project": {"ids": ["panic-ci:1"]},
                      "batch_get_builds": {"builds": [{"buildStatus": "SUCCEEDED", "startTime": T}]}},
    }
    return lambda name: Stub(services[name])


def lines(report, status):
    return [line for line in report.lines if line.startswith(status)]


def test_a_healthy_running_stack_passes():
    r = verify.run(account(), "running")
    assert r.failed == 0 and r.warned == 0, "\n".join(r.lines)
    assert any("endpoint panic-row: InService" in line for line in r.lines)


def test_a_correct_teardown_passes_and_keeps_the_data():
    r = verify.run(account(paused=True), "paused")
    assert r.failed == 0, "\n".join(lines(r, "FAIL"))
    assert any("endpoint panic-bank removed while paused: gone" in line for line in r.lines)
    assert any("alarm actions muted: 0 of 8 armed" in line for line in r.lines)
    assert any("DynamoDB panic-audit: ACTIVE" in line for line in r.lines)


def test_a_teardown_that_left_things_on_fails_and_says_what():
    r = verify.run(account(paused=True, leftovers=True), "paused")
    failed = "\n".join(lines(r, "FAIL"))
    assert "schedule panic-hourly: ENABLED" in failed
    assert "endpoint panic-row removed while paused: InService" in failed
    assert "no training jobs in progress: pipelines-abc-TrainRow" in failed


def test_running_before_any_model_is_approved_warns_instead_of_failing():
    r = verify.run(account(endpoints=False), "running")
    assert r.failed == 0
    assert any(line.startswith("WARN") and "endpoint panic-col" in line for line in r.lines)


def test_an_empty_account_reports_every_missing_piece_without_crashing():
    r = verify.run(lambda name: Stub({}), "running")
    assert r.failed >= 20
    assert any("MLflow App panic-mlflow" in line for line in lines(r, "FAIL"))
    assert any("CloudFormation panic-cicd" in line for line in lines(r, "FAIL"))
