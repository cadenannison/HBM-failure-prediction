"""Offline tests of permanent teardown boundaries and destructive dependencies."""
import copy
from pathlib import Path
from unittest.mock import Mock

import boto3
from botocore import xform_name
from botocore.exceptions import ClientError
from botocore.stub import Stubber
import pytest

from conftest import load


@pytest.fixture
def mod():
    return load("infra/destroy.py", "panic_destroy")


def signed_plan(mod, resources=()):
    plan = {"schema": mod.SCHEMA, "account": mod.ACCOUNT, "scope": mod.Scope().settings(),
            "regions": ["us-east-1"], "resources": list(resources), "blockers": []}
    plan["sha256"] = mod.digest(plan)
    return plan


def sdk_client(service):
    return boto3.Session(aws_access_key_id="testing", aws_secret_access_key="testing",
                         region_name="us-east-1").client(service)


def test_scope_does_not_confuse_other_projects_with_panic(mod):
    scope = mod.Scope()
    assert scope.owns("panic-row")
    assert scope.owns("arn:aws:iam::278634873542:policy/panic-boundaries/app")
    assert scope.owns("northstar-dev-data-278634873542") is False
    assert scope.owns("not-panic-row") is False
    assert scope.owns("tesplin") is False
    assert scope.owns("PANIC")
    assert scope.owns_log("/aws/lambda/panic-api")
    assert not scope.owns_log("/aws/sagemaker/TrainingJobs")
    assert mod.Scope(True).owns("northstar-dev-data-278634873542")
    assert scope.owns_tags([{"Key": "Project", "Value": "PANIC"}])


def test_execution_requires_explicit_account_and_data_loss_flags(mod):
    plan = signed_plan(mod)
    for account, acknowledge in [(None, False), (mod.ACCOUNT, False), ("000000000000", True)]:
        with pytest.raises(ValueError, match="Execution requires"):
            mod.check_plan(plan, plan, account, acknowledge)


def test_modified_plan_is_rejected(mod):
    plan = signed_plan(mod)
    plan["resources"].append(mod.resource("bucket", "global", "panic-data"))
    with pytest.raises(ValueError, match="modified"):
        mod.check_plan(plan, plan, mod.ACCOUNT, True)


def test_new_and_replaced_resources_are_not_implicitly_approved(mod):
    original = mod.resource("iam_user", "global", "panic-joe", fingerprint="original-user")
    plan = signed_plan(mod, [original])
    fresh = copy.deepcopy(plan)
    fresh["resources"][0]["fingerprint"] = "replacement-user"
    with pytest.raises(ValueError, match="replaced"):
        mod.check_plan(plan, fresh, mod.ACCOUNT, True)
    fresh = copy.deepcopy(plan)
    fresh["resources"].append(mod.resource("bucket", "global", "panic-new-data"))
    with pytest.raises(ValueError, match="New"):
        mod.check_plan(plan, fresh, mod.ACCOUNT, True)


def test_new_model_version_needs_a_new_review(mod):
    group = mod.resource("model_group", "us-east-1", "panic-bank", packages=["version1"])
    plan = signed_plan(mod, [group])
    fresh = copy.deepcopy(plan)
    fresh["resources"][0]["details"]["packages"].append("version2")
    with pytest.raises(ValueError, match="New"):
        mod.check_plan(plan, fresh, mod.ACCOUNT, True)


def test_blockers_and_region_drift_prevent_deletion(mod):
    plan = signed_plan(mod)
    fresh = copy.deepcopy(plan)
    fresh["blockers"] = ["unknown resource"]
    with pytest.raises(ValueError, match="blockers"):
        mod.check_plan(plan, fresh, mod.ACCOUNT, True)
    fresh = copy.deepcopy(plan)
    fresh["regions"].append("us-west-2")
    with pytest.raises(ValueError, match="regions"):
        mod.check_plan(plan, fresh, mod.ACCOUNT, True)


def test_missing_resources_are_safe_for_a_rerun(mod):
    plan = signed_plan(mod, [mod.resource("bucket", "global", "panic-data")])
    mod.check_plan(plan, signed_plan(mod), mod.ACCOUNT, True)


def test_default_command_only_creates_a_read_only_plan(mod, monkeypatch, tmp_path):
    monkeypatch.setattr(mod, "discover", Mock(return_value=signed_plan(mod)))
    executor = Mock(side_effect=AssertionError("default command must not execute"))
    monkeypatch.setattr(mod, "execute", executor)
    path = tmp_path / "plan.json"
    assert mod.main(["--plan", str(path)]) == 0
    assert path.exists()
    executor.assert_not_called()


def test_iam_is_retained_when_workload_verification_fails(mod, monkeypatch, tmp_path):
    bucket = mod.resource("bucket", "global", "panic-data")
    user = mod.resource("iam_user", "global", "panic-joe")
    plan = signed_plan(mod, [bucket, user])
    deleted = []
    monkeypatch.setattr(mod, "AWS", Mock())
    monkeypatch.setattr(mod.Destroyer, "destroy", lambda self, item: deleted.append(item["id"]))
    monkeypatch.setattr(mod, "discover", Mock(return_value=plan))
    with pytest.raises(RuntimeError, match="IAM was retained"):
        mod.execute("default", plan, tmp_path / "plan.json")
    assert deleted == [bucket["id"]]
    assert (tmp_path / "plan.remaining.json").exists()


def test_s3_deletes_versions_and_delete_markers_before_bucket(mod, tmp_path):
    client = sdk_client("s3")
    aws = Mock()
    aws.client.return_value = client
    aws.items.return_value = iter([])
    owner = {"Bucket": "panic-data", "ExpectedBucketOwner": mod.ACCOUNT}
    with Stubber(client) as stub:
        stub.add_response("list_object_versions", {
            "IsTruncated": False, "Versions": [{"Key": "model", "VersionId": "v1"}],
            "DeleteMarkers": [{"Key": "model", "VersionId": "v2"}]}, owner)
        stub.add_response("delete_objects", {}, {**owner, "Delete": {"Objects": [
            {"Key": "model", "VersionId": "v1"}, {"Key": "model", "VersionId": "v2"}], "Quiet": True}})
        stub.add_response("delete_bucket", {}, owner)
        stub.add_client_error("head_bucket", service_error_code="404", http_status_code=404,
                              expected_params=owner)
        mod.Destroyer(aws, tmp_path / "journal").destroy_bucket("panic-data")
        stub.assert_no_pending_responses()


def test_s3_http_200_partial_failure_prevents_bucket_deletion(mod, tmp_path):
    client = sdk_client("s3")
    aws = Mock()
    aws.client.return_value = client
    aws.items.return_value = iter([])
    owner = {"Bucket": "panic-data", "ExpectedBucketOwner": mod.ACCOUNT}
    with Stubber(client) as stub:
        stub.add_response("list_object_versions", {"IsTruncated": False,
                          "Versions": [{"Key": "retained", "VersionId": "v1"}]}, owner)
        stub.add_response("delete_objects", {"Errors": [{"Key": "retained", "Code": "AccessDenied"}]},
                          {**owner, "Delete": {"Objects": [{"Key": "retained", "VersionId": "v1"}], "Quiet": True}})
        with pytest.raises(RuntimeError, match="refused"):
            mod.Destroyer(aws, tmp_path / "journal").destroy_bucket("panic-data")
        stub.assert_no_pending_responses()


def test_pagination_does_not_drop_the_second_page(mod):
    client = sdk_client("iam")
    aws = object.__new__(mod.AWS)
    aws.clients = {("iam", "us-east-1"): client}
    with Stubber(client) as stub:
        stub.add_response("list_user_policies", {"PolicyNames": ["first"], "IsTruncated": True, "Marker": "next"},
                          {"UserName": "panic-joe"})
        stub.add_response("list_user_policies", {"PolicyNames": ["second"], "IsTruncated": False},
                          {"UserName": "panic-joe", "Marker": "next"})
        assert list(aws.items("iam", "us-east-1", "list_user_policies", "PolicyNames", UserName="panic-joe")) == ["first", "second"]


def test_every_catalog_entry_uses_a_real_sdk_operation_and_result(mod):
    import botocore.session
    session = botocore.session.get_session()
    for service, operation, key, *_ in mod.CATALOG.values():
        model = session.get_service_model(service)
        name = next(n for n in model.operation_names if xform_name(n) == operation)
        assert key in model.operation_model(name).output_shape.members


def test_iam_user_cleanup_covers_credentials_and_admin_membership(mod, tmp_path):
    calls = []
    iam = Mock()
    for method in ("update_access_key", "delete_access_key", "delete_signing_certificate", "delete_ssh_public_key",
                   "delete_service_specific_credential", "deactivate_mfa_device", "delete_virtual_mfa_device",
                   "delete_user_policy", "detach_user_policy", "remove_user_from_group",
                   "delete_user_permissions_boundary", "delete_user"):
        getattr(iam, method).side_effect = lambda _method=method, **kw: calls.append((_method, kw))
    iam.get_user.return_value = {"User": {"PermissionsBoundary": {"PermissionsBoundaryArn": "boundary"}}}
    records = {
        "list_access_keys": [{"AccessKeyId": "example"}],
        "list_signing_certificates": [{"CertificateId": "certificate"}],
        "list_ssh_public_keys": [{"SSHPublicKeyId": "ssh"}],
        "list_service_specific_credentials": [{"ServiceSpecificCredentialId": "git"}],
        "list_virtual_mfa_devices": [{"SerialNumber": "virtual"}],
        "list_mfa_devices": [{"SerialNumber": "virtual"}, {"SerialNumber": "hardware"}],
        "list_user_policies": ["inline"],
        "list_attached_user_policies": [{"PolicyArn": mod.ADMIN_POLICY}],
        "list_groups_for_user": [{"GroupName": "panic-administrators"}],
    }
    aws = Mock()
    aws.client.return_value = iam
    aws.items.side_effect = lambda service, region, operation, key, **kw: iter(records[operation])
    mod.Destroyer(aws, tmp_path / "journal").destroy_iam_user("panic-joe")
    methods = [name for name, _ in calls]
    assert methods[-1] == "delete_user"
    assert methods.index("update_access_key") < methods.index("delete_access_key")
    assert methods.count("deactivate_mfa_device") == 2
    assert methods.count("delete_virtual_mfa_device") == 1
    assert "remove_user_from_group" in methods
    assert "detach_user_policy" in methods
    aws.optional.assert_called_once_with("iam", "us-east-1", "delete_login_profile", UserName="panic-joe")


def test_powershell_wrapper_parses_without_execution():
    # This check does not start any process or contact AWS.
    script = Path(__file__).resolve().parents[1] / "infra" / "destroy.ps1"
    script.read_bytes().decode("ascii")


def test_wrong_account_fails_before_inventory_or_deletion(mod, monkeypatch):
    aws = Mock()
    aws.call.return_value = {"Account": "000000000000", "Arn": "wrong-account"}
    monkeypatch.setattr(mod, "AWS", Mock(return_value=aws))
    with pytest.raises(ValueError, match="Wrong AWS account"):
        mod.discover("default", mod.Scope(), regions=[])
    aws.call.assert_called_once_with("sts", "us-east-1", "get_caller_identity")
    aws.items.assert_not_called()


def test_executing_identity_is_never_a_deletion_target(mod):
    arn = f"arn:aws:iam::{mod.ACCOUNT}:user/panic-team/panic-rj"
    aws = Mock()
    records = {"list_users": [{"UserName": "panic-rj", "Arn": arn, "UserId": "uid"}]}
    aws.items.side_effect = lambda service, region, operation, key, **kw: iter(records.get(operation, []))
    _, protected, blockers = mod.discover_global(aws, mod.Scope(), {"Arn": arn})
    assert arn in protected
    assert any("executing identity" in b for b in blockers)


def test_caller_cannot_lose_its_only_admin_group(mod):
    caller = {"Arn": f"arn:aws:iam::{mod.ACCOUNT}:user/tesplin"}
    group = {"GroupName": "panic-administrators", "Arn": f"arn:aws:iam::{mod.ACCOUNT}:group/panic-administrators"}
    records = {"list_groups": [group], "list_groups_for_user": [group]}
    aws = Mock()
    aws.items.side_effect = lambda service, region, operation, key, **kw: iter(records.get(operation, []))
    _, _, blockers = mod.discover_global(aws, mod.Scope(), caller)
    assert any("relies on a group" in b for b in blockers)
    records["list_attached_user_policies"] = [{"PolicyArn": mod.ADMIN_POLICY}]
    _, _, blockers = mod.discover_global(aws, mod.Scope(), caller)
    assert not blockers


def test_iam_boundary_paths_are_included_even_with_generic_policy_name(mod):
    arn = f"arn:aws:iam::{mod.ACCOUNT}:policy/panic-boundaries/app"
    aws = Mock()
    records = {"list_policies": [{"PolicyName": "app", "Arn": arn, "PolicyId": "id"}]}
    aws.items.side_effect = lambda service, region, operation, key, **kw: iter(records.get(operation, []))
    found, _, _ = mod.discover_global(aws, mod.Scope(), {"Arn": f"arn:aws:iam::{mod.ACCOUNT}:root"})
    assert [r["arn"] for r in found] == [arn]


def test_regional_discovery_is_read_only_and_uses_canonical_arns(mod, monkeypatch):
    arns = [f"arn:aws:glue:us-east-1:{mod.ACCOUNT}:job/panic-job",
            f"arn:aws:dynamodb:us-east-1:{mod.ACCOUNT}:table/panic-audit",
            "arn:aws:apigateway:us-east-1::/apis/api123"]
    records = {
        ("get_resources", "ResourceTagMappingList"): [{"ResourceARN": a, "Tags": [{"Key": "project", "Value": "panic"}]} for a in arns],
        ("get_jobs", "Jobs"): [{"Name": "panic-job"}],
        ("list_tables", "TableNames"): ["panic-audit", "unrelated"],
        ("get_apis", "Items"): [{"Name": "panic-api", "ApiId": "api123"}],
    }
    class ReadOnlyAWS:
        def __init__(self, profile):
            pass

        def items(self, service, region, operation, key, **kwargs):
            assert operation.startswith(("list_", "get_", "describe_"))
            return iter(records.get((operation, key), []))

        def call(self, service, region, operation, **kwargs):
            assert operation == "describe_table"
            return {"Table": {"TableId": "table-id"}}

    monkeypatch.setattr(mod, "AWS", ReadOnlyAWS)
    found, blockers = mod.discover_region("default", "us-east-1", mod.Scope())
    assert {r["arn"] for r in found} == set(arns)
    assert not blockers
    records[("get_resources", "ResourceTagMappingList")].append(
        {"ResourceARN": "arn:aws:ec2:us-east-1:278634873542:vpc/vpc-123", "Tags": [{"Key": "project", "Value": "panic"}]})
    _, blockers = mod.discover_region("default", "us-east-1", mod.Scope())
    assert len(blockers) == 1


def test_policies_still_used_by_surviving_identities_are_not_deleted(mod, tmp_path):
    client = sdk_client("iam")
    aws = Mock()
    aws.client.return_value = client
    arn = f"arn:aws:iam::{mod.ACCOUNT}:policy/panic-something"
    with Stubber(client) as stub:
        stub.add_response("list_entities_for_policy", {"PolicyUsers": [{"UserName": "tesplin", "UserId": "AIDAEXAMPLEUSERID12345"}]},
                          {"PolicyArn": arn, "PolicyUsageFilter": "PermissionsPolicy"})
        with pytest.raises(RuntimeError, match="surviving identity"):
            mod.Destroyer(aws, tmp_path / "journal").destroy_iam_policy(arn)
        stub.assert_no_pending_responses()


def test_sagemaker_absence_does_not_swallow_other_validation_errors(mod):
    client = sdk_client("sagemaker")
    aws = object.__new__(mod.AWS)
    aws.clients = {("sagemaker", "us-east-1"): client}
    with Stubber(client) as stub:
        stub.add_client_error("describe_endpoint", service_error_code="ValidationException",
                              service_message="Could not find endpoint panic-row", expected_params={"EndpointName": "panic-row"})
        assert aws.optional("sagemaker", "us-east-1", "describe_endpoint", EndpointName="panic-row") is None
        stub.add_client_error("describe_endpoint", service_error_code="ValidationException",
                              service_message="Invalid request", expected_params={"EndpointName": "panic-row"})
        with pytest.raises(ClientError):
            aws.optional("sagemaker", "us-east-1", "describe_endpoint", EndpointName="panic-row")


def test_logs_are_removed_before_job_ownership_metadata(mod):
    # A failed/resumed cleanup must still be able to identify shared job logs.
    for kind in ("glue_job", "training_job", "processing_job"):
        assert mod.PHASE["pipeline"] < mod.PHASE["log_stream"] < mod.PHASE[kind] < mod.PHASE["bucket"]
