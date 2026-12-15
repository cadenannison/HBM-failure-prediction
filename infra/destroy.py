"""Plan or permanently destroy PANIC resources. Planning is the default.

Unlike teardown.ps1, this deletes data and identities. See docs/destroy.md.
Only fixed handlers below can mutate AWS; a plan cannot supply executable API calls.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


ACCOUNT = "278634873542"
ADMIN_POLICY = "arn:aws:iam::aws:policy/AdministratorAccess"
SCHEMA = 1
CONFIG = Config(retries={"mode": "standard", "total_max_attempts": 4},
                connect_timeout=10, read_timeout=45)

# kind: service, list operation, response array, name field, ARN field, phase
CATALOG = {
    "schedule": ("scheduler", "list_schedules", "Schedules", "Name", "Arn", 0),
    "schedule_group": ("scheduler", "list_schedule_groups", "ScheduleGroups", "Name", "Arn", 1),
    "event_rule": ("events", "list_rules", "Rules", "Name", "Arn", 0),
    "http_api": ("apigatewayv2", "get_apis", "Items", "Name", "ApiId", 2),
    "rest_api": ("apigateway", "get_rest_apis", "items", "name", "id", 2),
    "state_machine": ("stepfunctions", "list_state_machines", "stateMachines", "name", "stateMachineArn", 8),
    "lambda": ("lambda", "list_functions", "Functions", "FunctionName", "FunctionArn", 10),
    "glue_job": ("glue", "get_jobs", "Jobs", "Name", None, 67),
    "endpoint": ("sagemaker", "list_endpoints", "Endpoints", "EndpointName", "EndpointArn", 20),
    "notebook": ("sagemaker", "list_notebook_instances", "NotebookInstances", "NotebookInstanceName", "NotebookInstanceArn", 20),
    "mlflow": ("sagemaker", "list_mlflow_tracking_servers", "TrackingServerSummaries", "TrackingServerName", "TrackingServerArn", 20),
    "pipeline": ("sagemaker", "list_pipelines", "PipelineSummaries", "PipelineName", "PipelineArn", 14),
    "training_job": ("sagemaker", "list_training_jobs", "TrainingJobSummaries", "TrainingJobName", "TrainingJobArn", 68),
    "processing_job": ("sagemaker", "list_processing_jobs", "ProcessingJobSummaries", "ProcessingJobName", "ProcessingJobArn", 68),
    "endpoint_config": ("sagemaker", "list_endpoint_configs", "EndpointConfigs", "EndpointConfigName", "EndpointConfigArn", 30),
    "model": ("sagemaker", "list_models", "Models", "ModelName", "ModelArn", 32),
    "model_group": ("sagemaker", "list_model_package_groups", "ModelPackageGroupSummaryList", "ModelPackageGroupName", "ModelPackageGroupArn", 34),
    "feature_group": ("sagemaker", "list_feature_groups", "FeatureGroupSummaries", "FeatureGroupName", "FeatureGroupArn", 36),
    "trial_component": ("sagemaker", "list_trial_components", "TrialComponentSummaries", "TrialComponentName", "TrialComponentArn", 40),
    "trial": ("sagemaker", "list_trials", "TrialSummaries", "TrialName", "TrialArn", 42),
    "experiment": ("sagemaker", "list_experiments", "ExperimentSummaries", "ExperimentName", "ExperimentArn", 44),
    "action": ("sagemaker", "list_actions", "ActionSummaries", "ActionName", "ActionArn", 46),
    "context": ("sagemaker", "list_contexts", "ContextSummaries", "ContextName", "ContextArn", 46),
    "artifact": ("sagemaker", "list_artifacts", "ArtifactSummaries", "ArtifactArn", "ArtifactArn", 46),
    "ecr": ("ecr", "describe_repositories", "repositories", "repositoryName", "repositoryArn", 50),
    "kinesis": ("kinesis", "list_streams", "StreamSummaries", "StreamName", "StreamARN", 50),
    "table": ("dynamodb", "list_tables", "TableNames", None, None, 60),
    "sns": ("sns", "list_topics", "Topics", "TopicArn", "TopicArn", 62),
    "alarm": ("cloudwatch", "describe_alarms", "MetricAlarms", "AlarmName", "AlarmArn", 64),
    "dashboard": ("cloudwatch", "list_dashboards", "DashboardEntries", "DashboardName", "DashboardArn", 64),
    "log_group": ("logs", "describe_log_groups", "logGroups", "logGroupName", "arn", 66),
}
PHASE = {kind: spec[-1] for kind, spec in CATALOG.items()}
PHASE.update(glue_table=38, glue_database=39, bucket=80, iam_user=90,
             iam_group=92, iam_role=94, iam_policy=96, iam_instance_profile=95,
             iam_virtual_mfa=91, log_stream=65)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, default=str) + "\n", encoding="utf-8")


class Scope:
    def __init__(self, include_northstar=False, extra_users=()):
        self.prefixes = ("panic-", "northstar-") if include_northstar else ("panic-",)
        self.extra_users = set(extra_users)
        self.include_northstar = include_northstar

    def owns(self, name):
        # Recognize reserved IAM/ECR paths as well as names; not arbitrary substrings.
        name = name.split(":", 5)[-1] if name.startswith("arn:") else name
        parts = name.lower().replace(":", "/").strip("/").split("/")
        return any(part.startswith(self.prefixes) or part == "panic" for part in parts)

    def owns_log(self, name):
        # Shared /aws/sagemaker/TrainingJobs and /aws-glue/* groups are NOT owned.
        return self.owns(name) or any(
            name.lower().startswith(f"/aws/sagemaker/endpoints/{prefix}") for prefix in self.prefixes)

    def owns_tags(self, tags):
        values = {str(t["Key"]).lower(): str(t["Value"]).lower() for t in tags}
        projects = {"panic", "northstar"} if self.include_northstar else {"panic"}
        return values.get("project") in projects

    def settings(self):
        return {"include_northstar": self.include_northstar, "extra_users": sorted(self.extra_users)}


class AWS:
    """An explicit profile, cached clients, complete pagination, and bounded polling."""
    def __init__(self, profile):
        self.session = boto3.Session(profile_name=profile, region_name="us-east-1")
        self.clients = {}

    def client(self, service, region="us-east-1"):
        key = service, region
        if key not in self.clients:
            self.clients[key] = self.session.client(service, region_name=region, config=CONFIG)
        return self.clients[key]

    def call(self, service, region, operation, **kwargs):
        return getattr(self.client(service, region), operation)(**kwargs)

    def items(self, service, region, operation, key, **kwargs):
        client = self.client(service, region)
        if client.can_paginate(operation):
            pages = client.get_paginator(operation).paginate(**kwargs)
        else:
            response = getattr(client, operation)(**kwargs)
            # Do not silently count a truncated result on a newer API.
            if any(response.get(k) for k in ("NextToken", "nextToken", "NextMarker", "IsTruncated", "HasMoreStreams")):
                raise RuntimeError(f"SDK needs a paginator for {service}.{operation}; update boto3")
            pages = [response]
        for page in pages:
            yield from page.get(key, [])

    def optional(self, service, region, operation, **kwargs):
        client = self.client(service, region)
        absent = tuple(client.exceptions.from_code(code) for code in (
            "NoSuchEntity", "NoSuchEntityException", "NoSuchBucket", "NotFoundException",
            "ResourceNotFound", "ResourceNotFoundException"))
        # Some clients map unknown codes to ClientError: never catch that base class.
        absent = tuple(t for t in set(absent) if t is not ClientError)
        try:
            return self.call(service, region, operation, **kwargs)
        except absent:
            return None
        except client.exceptions.from_code("ValidationException") as exc:
            # SageMaker describe APIs use ValidationException for missing names.
            # That error is unmodeled (from_code returns ClientError); check its
            # exact code so permissions/other failures cannot masquerade as absence.
            error = exc.response.get("Error", {})
            message = error.get("Message", "").lower()
            if (service == "sagemaker" and operation.startswith("describe_")
                    and error.get("Code") == "ValidationException" and any(text in message for text in (
                    "could not find", "does not exist", "not found"))):
                return None
            raise

    def wait(self, message, probe, done, timeout=1800):
        deadline = time.monotonic() + timeout
        while True:
            value = probe()
            if done(value):
                return value
            if time.monotonic() >= deadline:
                raise TimeoutError(message)
            time.sleep(5)


def resource(kind, region, name, arn=None, fingerprint=None, **details):
    item = {"kind": kind, "region": region, "name": name, "arn": arn or name,
            "fingerprint": str(fingerprint or arn or name), "details": details}
    item["id"] = f"{region}|{kind}|{item['arn']}"
    return item


def discover_region(profile, region, scope):
    aws = AWS(profile)  # Sessions are not shared across worker threads.
    result, blockers, tagged = [], [], set()
    mappings = list(aws.items("resourcegroupstaggingapi", region, "get_resources", "ResourceTagMappingList"))
    for mapping in mappings:
        if scope.owns_tags(mapping.get("Tags", [])):
            tagged.add(mapping["ResourceARN"])
    for kind, (service, operation, key, name_key, arn_key, _) in CATALOG.items():
        if kind == "dashboard" and region != "us-east-1":
            continue  # CloudWatch dashboards are global, not one per region.
        for entry in aws.items(service, region, operation, key):
            name = entry[name_key] if name_key else entry
            arn = entry.get(arn_key, name) if arn_key else name
            if not (scope.owns_log(name) if kind == "log_group" else scope.owns(name)) and arn not in tagged:
                # Artifacts have generated names; their S3 source identifies ownership.
                source = entry.get("Source", {}).get("SourceUri", "") if isinstance(entry, dict) else ""
                if not (kind == "artifact" and source.startswith(tuple(f"s3://{p}" for p in scope.prefixes))):
                    continue
            details = {}
            if kind in {"http_api", "rest_api"}:
                details["api_id"] = arn
                path = "apis" if kind == "http_api" else "restapis"
                arn = f"arn:aws:apigateway:{region}::/{path}/{arn}"
            elif kind == "table":
                arn = f"arn:aws:dynamodb:{region}:{ACCOUNT}:table/{name}"
            elif kind == "glue_job":
                arn = f"arn:aws:glue:{region}:{ACCOUNT}:job/{name}"
            if kind == "schedule":
                details["group"] = entry.get("GroupName", "default")
            if kind == "lambda":
                details["timeout"] = entry.get("Timeout", 900)
            if kind == "model_group":
                details["packages"] = sorted(p["ModelPackageArn"] for p in aws.items(
                    service, region, "list_model_packages", "ModelPackageSummaryList", ModelPackageGroupName=name))
            if kind == "feature_group":
                fg = aws.call(service, region, "describe_feature_group", FeatureGroupName=name)
                catalog = fg.get("OfflineStoreConfig", {}).get("DataCatalogConfig", {})
                details["offline_catalog"] = catalog
            stamp = next((entry[k] for k in ("UserId", "RoleId", "CreationTime", "CreatedTime", "CreationDateTime", "creationTime", "LastModified", "CreatedOn", "createdAt", "CreatedDate")
                          if isinstance(entry, dict) and k in entry), None)
            if kind == "table":
                table = aws.call(service, region, "describe_table", TableName=name)["Table"]
                stamp = table.get("TableId") or table.get("CreationDateTime")
            result.append(resource(kind, region, name, arn, stamp, **details))
    # Composite alarms are a separate array, and can prevent metric-alarm deletion.
    for entry in aws.items("cloudwatch", region, "describe_alarms", "CompositeAlarms", AlarmTypes=["CompositeAlarm"]):
        if scope.owns(entry["AlarmName"]):
            result.append(resource("alarm", region, entry["AlarmName"], entry["AlarmArn"], composite=True))
    for entry in aws.items("glue", region, "get_databases", "DatabaseList", CatalogId=ACCOUNT):
        db = entry["Name"]
        if scope.owns(db):
            result.append(resource("glue_database", region, db))
        owned_tables = {(r["details"]["offline_catalog"].get("Database"), r["details"]["offline_catalog"].get("TableName"))
                        for r in result if r["kind"] == "feature_group"}
        for table in aws.items("glue", region, "get_tables", "TableList", DatabaseName=db, CatalogId=ACCOUNT):
            location = table.get("StorageDescriptor", {}).get("Location", "")
            if (scope.owns(db) or scope.owns(table["Name"]) or (db, table["Name"]) in owned_tables
                    or location.startswith(tuple(f"s3://{p}" for p in scope.prefixes))):
                result.append(resource("glue_table", region, f"{db}/{table['Name']}",
                                       database=db, table=table["Name"]))
    # The groups are shared with NorthStar/AWS jobs; delete only project streams.
    prefixes = {
        "/aws/sagemaker/TrainingJobs": [r["name"] + "/" for r in result if r["kind"] == "training_job"],
        "/aws/sagemaker/ProcessingJobs": [r["name"] + "/" for r in result if r["kind"] == "processing_job"],
    }
    run_ids = []
    for job in [r for r in result if r["kind"] == "glue_job"]:
        run_ids.extend(r["Id"] for r in aws.items("glue", region, "get_job_runs", "JobRuns", JobName=job["name"]))
    for group in ("/aws-glue/python-jobs/output", "/aws-glue/jobs/error", "/aws-glue/jobs/output", "/aws-glue/jobs/logs-v2"):
        prefixes[group] = run_ids
    for group, starts in prefixes.items():
        if not starts:
            continue
        exists = list(aws.items("logs", region, "describe_log_groups", "logGroups", logGroupNamePrefix=group))
        if not any(g["logGroupName"] == group for g in exists):
            continue
        for prefix in starts:
            for stream in aws.items("logs", region, "describe_log_streams", "logStreams", logGroupName=group, logStreamNamePrefix=prefix):
                result.append(resource("log_stream", region, f"{group}/{stream['logStreamName']}", stream["arn"],
                                       group=group, stream=stream["logStreamName"]))
    known = {r["arn"].removesuffix(":*") for r in result}
    # Unknown tag records are leads, not proof that resources are live. Block
    # execution until an owning-service lookup/handler resolves each one.
    for arn in sorted(tagged - known):
        service = arn.split(":")[2]
        if service not in {"iam", "s3"}:
            blockers.append(f"Tagged resource needs an explicit handler/ownership check: {arn}")
    return result, blockers


def discover_global(aws, scope, caller):
    result, protected, blockers = [], [], []
    for entry in aws.items("s3", "us-east-1", "list_buckets", "Buckets"):
        if scope.owns(entry["Name"]):
            result.append(resource("bucket", "global", entry["Name"], f"arn:aws:s3:::{entry['Name']}", entry.get("CreationDate")))
    for kind, operation, key, field, unique in (
            ("iam_user", "list_users", "Users", "UserName", "UserId"),
            ("iam_role", "list_roles", "Roles", "RoleName", "RoleId"),
            ("iam_group", "list_groups", "Groups", "GroupName", "GroupId"),
            ("iam_policy", "list_policies", "Policies", "PolicyName", "PolicyId")):
        kwargs = {"Scope": "Local"} if kind == "iam_policy" else {}
        for entry in aws.items("iam", "us-east-1", operation, key, **kwargs):
            name = entry[field]
            if not (scope.owns(name) or scope.owns(entry["Arn"]) or (kind == "iam_user" and name in scope.extra_users)):
                continue
            if "/aws-service-role/" in entry["Arn"]:
                blockers.append(f"Service-linked role requires service-specific cleanup: {entry['Arn']}")
                continue
            if caller["Arn"] == entry["Arn"] or (kind == "iam_role" and
                    f":assumed-role/{name}/" in caller["Arn"]):
                blockers.append(f"Cannot delete the executing identity: {entry['Arn']}; use a separate retained administrator")
            result.append(resource(kind, "global", name, entry["Arn"], entry.get(unique)))
    for entry in aws.items("iam", "us-east-1", "list_instance_profiles", "InstanceProfiles"):
        if scope.owns(entry["InstanceProfileName"]):
            result.append(resource("iam_instance_profile", "global", entry["InstanceProfileName"],
                                   entry["Arn"], entry["InstanceProfileId"]))
    for entry in aws.items("iam", "us-east-1", "list_virtual_mfa_devices", "VirtualMFADevices", AssignmentStatus="Unassigned"):
        if scope.owns(entry["SerialNumber"]):
            result.append(resource("iam_virtual_mfa", "global", entry["SerialNumber"], entry["SerialNumber"]))
    caller_name = caller["Arn"].rsplit("/", 1)[-1] if ":user/" in caller["Arn"] else None
    if caller_name:
        protected.append(caller["Arn"])
        deleting_groups = {r["name"] for r in result if r["kind"] == "iam_group"}
        direct = list(aws.items("iam", "us-east-1", "list_attached_user_policies", "AttachedPolicies", UserName=caller_name))
        groups = list(aws.items("iam", "us-east-1", "list_groups_for_user", "Groups", UserName=caller_name))
        retained_admin = any(p["PolicyArn"] == ADMIN_POLICY for p in direct)
        for g in groups:
            if g["GroupName"] not in deleting_groups:
                retained_admin |= any(p["PolicyArn"] == ADMIN_POLICY for p in aws.items(
                    "iam", "us-east-1", "list_attached_group_policies", "AttachedPolicies", GroupName=g["GroupName"]))
        if any(g["GroupName"] in deleting_groups for g in groups) and not retained_admin:
            blockers.append("Executing user relies on a group being deleted; use a separate retained administrator")
    return result, protected, blockers


def discover(profile, scope, regions=None):
    aws = AWS(profile)
    caller = aws.call("sts", "us-east-1", "get_caller_identity")
    if caller["Account"] != ACCOUNT:
        raise ValueError(f"Wrong AWS account {caller['Account']}; expected {ACCOUNT}")
    if regions is None:
        regions = sorted(r["RegionName"] for r in aws.call("ec2", "us-east-1", "describe_regions")["Regions"])
    resources, protected, blockers = discover_global(aws, scope, caller)
    # Each future returns a complete region or fails the entire plan. No partial success.
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(discover_region, profile, r, scope) for r in regions]
        for region, future in zip(regions, futures):
            found, issues = future.result()
            print(f"Scanned {region}: {len(found)} resources", flush=True)
            resources.extend(found)
            blockers.extend(issues)
    resources = sorted({r["id"]: r for r in resources}.values(), key=lambda r: (PHASE[r["kind"]], r["id"]))
    plan = {"schema": SCHEMA, "account": ACCOUNT, "created_at": utc_now(), "caller": caller["Arn"],
            "scope": scope.settings(), "regions": sorted(regions), "resources": resources,
            "protected_identities": protected, "blockers": sorted(set(blockers))}
    plan["sha256"] = digest(plan)
    return plan


def check_plan(plan, fresh, confirmation, acknowledge):
    if confirmation != ACCOUNT or not acknowledge:
        raise ValueError("Execution requires --confirm-account 278634873542 and --acknowledge-data-loss")
    unsigned = {k: v for k, v in plan.items() if k != "sha256"}
    if plan.get("schema") != SCHEMA or plan.get("account") != ACCOUNT or digest(unsigned) != plan.get("sha256"):
        raise ValueError("Invalid or modified plan; generate a new plan")
    if plan["blockers"] or fresh["blockers"]:
        raise ValueError("Unresolved resources/blockers; deletion is refused")
    if plan["scope"] != fresh["scope"] or plan["regions"] != fresh["regions"]:
        raise ValueError("Scope or enabled regions changed; generate a new plan")
    old = {(r["id"], r["fingerprint"], digest(r["details"])) for r in plan["resources"]}
    new = {(r["id"], r["fingerprint"], digest(r["details"])) for r in fresh["resources"]}
    # Missing resources are safe on a rerun. New or recreated resources need review.
    if new - old:
        raise ValueError("New or replaced resources found; generate and review a new plan")


class Destroyer:
    def __init__(self, aws, journal):
        self.aws = aws
        self.journal = Path(journal)

    def record(self, item, status):
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        with self.journal.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"time": utc_now(), "id": item["id"], "status": status}) + "\n")

    def call(self, service, region, operation, **kwargs):
        return self.aws.call(service, region, operation, **kwargs)

    def items(self, service, region, operation, key, **kwargs):
        return list(self.aws.items(service, region, operation, key, **kwargs))

    def gone(self, service, region, operation, **kwargs):
        self.aws.wait(f"Timed out waiting for {operation} {kwargs}",
                      lambda: self.aws.optional(service, region, operation, **kwargs), lambda v: v is None)

    def destroy_bucket(self, name):
        s3 = self.aws.client("s3")
        owner = {"Bucket": name, "ExpectedBucketOwner": ACCOUNT}
        for upload in self.items("s3", "us-east-1", "list_multipart_uploads", "Uploads", **owner):
            s3.abort_multipart_upload(**owner, Key=upload["Key"], UploadId=upload["UploadId"])
        # Version IDs are mandatory: a plain recursive rm leaves old versions behind.
        for page in s3.get_paginator("list_object_versions").paginate(**owner):
            objects = [{"Key": v["Key"], "VersionId": v["VersionId"]}
                       for v in page.get("Versions", []) + page.get("DeleteMarkers", [])]
            for offset in range(0, len(objects), 1000):
                response = s3.delete_objects(**owner, Delete={"Objects": objects[offset:offset + 1000], "Quiet": True})
                if response.get("Errors"):
                    raise RuntimeError(f"S3 refused object deletion: {response['Errors']}")
        s3.delete_bucket(**owner)
        s3.get_waiter("bucket_not_exists").wait(Bucket=name, ExpectedBucketOwner=ACCOUNT,
                                                WaiterConfig={"Delay": 5, "MaxAttempts": 60})

    def destroy_iam_user(self, name):
        iam = self.aws.client("iam")
        # Remove all credential classes, not just the console password.
        self.aws.optional("iam", "us-east-1", "delete_login_profile", UserName=name)
        for k in self.items("iam", "us-east-1", "list_access_keys", "AccessKeyMetadata", UserName=name):
            iam.update_access_key(UserName=name, AccessKeyId=k["AccessKeyId"], Status="Inactive")
            iam.delete_access_key(UserName=name, AccessKeyId=k["AccessKeyId"])
        for operation, key, field, delete in (
                ("list_signing_certificates", "Certificates", "CertificateId", "delete_signing_certificate"),
                ("list_ssh_public_keys", "SSHPublicKeys", "SSHPublicKeyId", "delete_ssh_public_key"),
                ("list_service_specific_credentials", "ServiceSpecificCredentials", "ServiceSpecificCredentialId", "delete_service_specific_credential")):
            for cred in self.items("iam", "us-east-1", operation, key, UserName=name):
                getattr(iam, delete)(UserName=name, **{field: cred[field]})
        virtual = {m["SerialNumber"] for m in self.items("iam", "us-east-1", "list_virtual_mfa_devices", "VirtualMFADevices")}
        for device in self.items("iam", "us-east-1", "list_mfa_devices", "MFADevices", UserName=name):
            serial = device["SerialNumber"]
            iam.deactivate_mfa_device(UserName=name, SerialNumber=serial)
            if serial in virtual:
                iam.delete_virtual_mfa_device(SerialNumber=serial)
        for policy in self.items("iam", "us-east-1", "list_user_policies", "PolicyNames", UserName=name):
            iam.delete_user_policy(UserName=name, PolicyName=policy)
        for policy in self.items("iam", "us-east-1", "list_attached_user_policies", "AttachedPolicies", UserName=name):
            iam.detach_user_policy(UserName=name, PolicyArn=policy["PolicyArn"])
        for group in self.items("iam", "us-east-1", "list_groups_for_user", "Groups", UserName=name):
            iam.remove_user_from_group(UserName=name, GroupName=group["GroupName"])
        user = iam.get_user(UserName=name)["User"]
        if user.get("PermissionsBoundary"):
            iam.delete_user_permissions_boundary(UserName=name)
        iam.delete_user(UserName=name)

    def destroy_iam_role(self, name):
        iam = self.aws.client("iam")
        for profile in self.items("iam", "us-east-1", "list_instance_profiles_for_role", "InstanceProfiles", RoleName=name):
            # Removing the owned role does not authorize deleting a shared profile.
            iam.remove_role_from_instance_profile(InstanceProfileName=profile["InstanceProfileName"], RoleName=name)
        for policy in self.items("iam", "us-east-1", "list_role_policies", "PolicyNames", RoleName=name):
            iam.delete_role_policy(RoleName=name, PolicyName=policy)
        for policy in self.items("iam", "us-east-1", "list_attached_role_policies", "AttachedPolicies", RoleName=name):
            iam.detach_role_policy(RoleName=name, PolicyArn=policy["PolicyArn"])
        if iam.get_role(RoleName=name)["Role"].get("PermissionsBoundary"):
            iam.delete_role_permissions_boundary(RoleName=name)
        iam.delete_role(RoleName=name)

    def destroy_iam_group(self, name):
        iam = self.aws.client("iam")
        for user in self.items("iam", "us-east-1", "get_group", "Users", GroupName=name):
            iam.remove_user_from_group(GroupName=name, UserName=user["UserName"])
        for policy in self.items("iam", "us-east-1", "list_group_policies", "PolicyNames", GroupName=name):
            iam.delete_group_policy(GroupName=name, PolicyName=policy)
        for policy in self.items("iam", "us-east-1", "list_attached_group_policies", "AttachedPolicies", GroupName=name):
            iam.detach_group_policy(GroupName=name, PolicyArn=policy["PolicyArn"])
        iam.delete_group(GroupName=name)

    def destroy_iam_policy(self, arn):
        iam = self.aws.client("iam")
        # Don't silently detach a project policy from a surviving identity.
        for usage in ("PermissionsPolicy", "PermissionsBoundary"):
            for page in iam.get_paginator("list_entities_for_policy").paginate(PolicyArn=arn, PolicyUsageFilter=usage):
                if any(page.get(k) for k in ("PolicyUsers", "PolicyGroups", "PolicyRoles")):
                    raise RuntimeError(f"Policy still used by a surviving identity ({usage}): {arn}")
        for version in self.items("iam", "us-east-1", "list_policy_versions", "Versions", PolicyArn=arn):
            if not version["IsDefaultVersion"]:
                iam.delete_policy_version(PolicyArn=arn, VersionId=version["VersionId"])
        iam.delete_policy(PolicyArn=arn)

    def stop_sagemaker_job(self, kind, region, name):
        stem, field = ("training", "TrainingJob") if kind == "training_job" else ("processing", "ProcessingJob")
        args = {f"{field}Name": name}
        description = self.call("sagemaker", region, f"describe_{stem}_job", **args)
        if description[f"{field}Status"] not in {"Completed", "Failed", "Stopped"}:
            if description[f"{field}Status"] != "Stopping":
                self.call("sagemaker", region, f"stop_{stem}_job", **args)
            self.aws.wait(f"{name} did not stop", lambda: self.call("sagemaker", region, f"describe_{stem}_job", **args),
                          lambda v: v[f"{field}Status"] in {"Completed", "Failed", "Stopped"})

    def destroy_sagemaker_job(self, kind, region, name):
        self.stop_sagemaker_job(kind, region, name)
        stem, field = ("training", "TrainingJob") if kind == "training_job" else ("processing", "ProcessingJob")
        args = {f"{field}Name": name}
        if kind == "training_job":
            description = self.call("sagemaker", region, "describe_training_job", **args)
            if description.get("WarmPoolStatus", {}).get("Status") == "Available":
                self.call("sagemaker", region, "update_training_job", **args, ResourceConfig={"KeepAlivePeriodInSeconds": 0})
                self.aws.wait(f"Warm pool for {name} did not terminate",
                              lambda: self.call("sagemaker", region, "describe_training_job", **args),
                              lambda v: v.get("WarmPoolStatus", {}).get("Status") != "Available")
        self.call("sagemaker", region, f"delete_{stem}_job", **args)

    def stop_glue_job(self, region, name):
        runs = [r for r in self.items("glue", region, "get_job_runs", "JobRuns", JobName=name)
                if r["JobRunState"] in {"STARTING", "RUNNING", "WAITING", "STOPPING"}]
        for offset in range(0, len(runs), 25):
            response = self.call("glue", region, "batch_stop_job_run", JobName=name,
                                 JobRunIds=[r["Id"] for r in runs[offset:offset + 25]])
            if response.get("Errors"):
                raise RuntimeError(f"Glue could not stop runs: {response['Errors']}")
        self.aws.wait(f"Glue runs still active for {name}",
                      lambda: self.items("glue", region, "get_job_runs", "JobRuns", JobName=name),
                      lambda values: not any(v["JobRunState"] in {"STARTING", "RUNNING", "WAITING", "STOPPING"} for v in values))

    def detach_lineage(self, region, arn):
        edges = {}
        for field in ("SourceArn", "DestinationArn"):
            for edge in self.items("sagemaker", region, "list_associations", "AssociationSummaries", **{field: arn}):
                edges[(edge["SourceArn"], edge["DestinationArn"])] = edge
        for source, dest in edges:
            self.call("sagemaker", region, "delete_association", SourceArn=source, DestinationArn=dest)

    def destroy(self, item):
        kind, region, name, arn, details = (item[k] for k in ("kind", "region", "name", "arn", "details"))
        c = lambda service, operation, **kw: self.call(service, region, operation, **kw)
        if kind == "bucket":
            self.destroy_bucket(name)
        elif kind == "iam_user":
            self.destroy_iam_user(name)
        elif kind == "iam_group":
            self.destroy_iam_group(name)
        elif kind == "iam_role":
            self.destroy_iam_role(name)
        elif kind == "iam_policy":
            self.destroy_iam_policy(arn)
        elif kind == "iam_instance_profile":
            self.call("iam", "us-east-1", "delete_instance_profile", InstanceProfileName=name)
        elif kind == "iam_virtual_mfa":
            self.call("iam", "us-east-1", "delete_virtual_mfa_device", SerialNumber=arn)
        elif kind == "schedule":
            c("scheduler", "delete_schedule", Name=name, GroupName=details["group"])
        elif kind == "schedule_group":
            c("scheduler", "delete_schedule_group", Name=name)
        elif kind == "event_rule":
            targets = self.items("events", region, "list_targets_by_rule", "Targets", Rule=name)
            for offset in range(0, len(targets), 10):
                response = c("events", "remove_targets", Rule=name, Ids=[t["Id"] for t in targets[offset:offset + 10]])
                if response.get("FailedEntryCount"):
                    raise RuntimeError(f"Failed to detach EventBridge targets: {response}")
            c("events", "delete_rule", Name=name)
        elif kind in {"http_api", "rest_api"}:
            if kind == "http_api":
                c("apigatewayv2", "delete_api", ApiId=details["api_id"])
            else:
                c("apigateway", "delete_rest_api", restApiId=details["api_id"])
        elif kind == "state_machine":
            for execution in self.items("stepfunctions", region, "list_executions", "executions", stateMachineArn=arn, statusFilter="RUNNING"):
                c("stepfunctions", "stop_execution", executionArn=execution["executionArn"], cause="PANIC permanent teardown")
            self.aws.wait(f"Executions still running for {name}",
                          lambda: self.items("stepfunctions", region, "list_executions", "executions", stateMachineArn=arn, statusFilter="RUNNING"),
                          lambda v: not v)
            c("stepfunctions", "delete_state_machine", stateMachineArn=arn)
        elif kind == "lambda":
            for mapping in self.items("lambda", region, "list_event_source_mappings", "EventSourceMappings", FunctionName=name):
                c("lambda", "delete_event_source_mapping", UUID=mapping["UUID"])
            c("lambda", "delete_function", FunctionName=name)
        elif kind == "glue_job":
            self.stop_glue_job(region, name)
            c("glue", "delete_job", JobName=name)
        elif kind in {"training_job", "processing_job"}:
            self.destroy_sagemaker_job(kind, region, name)
        elif kind == "endpoint":
            c("sagemaker", "delete_endpoint", EndpointName=name)
            self.gone("sagemaker", region, "describe_endpoint", EndpointName=name)
        elif kind == "notebook":
            status = c("sagemaker", "describe_notebook_instance", NotebookInstanceName=name)["NotebookInstanceStatus"]
            if status not in {"Stopped", "Failed"}:
                if status != "Stopping":
                    c("sagemaker", "stop_notebook_instance", NotebookInstanceName=name)
                self.aws.wait(f"Notebook {name} did not stop",
                              lambda: c("sagemaker", "describe_notebook_instance", NotebookInstanceName=name),
                              lambda v: v["NotebookInstanceStatus"] in {"Stopped", "Failed"})
            c("sagemaker", "delete_notebook_instance", NotebookInstanceName=name)
            self.gone("sagemaker", region, "describe_notebook_instance", NotebookInstanceName=name)
        elif kind == "mlflow":
            c("sagemaker", "delete_mlflow_tracking_server", TrackingServerName=name)
            self.gone("sagemaker", region, "describe_mlflow_tracking_server", TrackingServerName=name)
        elif kind == "pipeline":
            executions = self.items("sagemaker", region, "list_pipeline_executions", "PipelineExecutionSummaries", PipelineName=name)
            for execution in executions:
                if execution["PipelineExecutionStatus"] == "Executing":
                    c("sagemaker", "stop_pipeline_execution", PipelineExecutionArn=execution["PipelineExecutionArn"])
            self.aws.wait(f"Pipeline {name} did not stop",
                          lambda: self.items("sagemaker", region, "list_pipeline_executions", "PipelineExecutionSummaries", PipelineName=name),
                          lambda values: not any(v["PipelineExecutionStatus"] in {"Executing", "Stopping"} for v in values))
            c("sagemaker", "delete_pipeline", PipelineName=name)
        elif kind == "endpoint_config":
            c("sagemaker", "delete_endpoint_config", EndpointConfigName=name)
        elif kind == "model":
            c("sagemaker", "delete_model", ModelName=name)
        elif kind == "model_group":
            for package in self.items("sagemaker", region, "list_model_packages", "ModelPackageSummaryList", ModelPackageGroupName=name):
                c("sagemaker", "delete_model_package", ModelPackageName=package["ModelPackageArn"])
            c("sagemaker", "delete_model_package_group", ModelPackageGroupName=name)
        elif kind == "feature_group":
            c("sagemaker", "delete_feature_group", FeatureGroupName=name)
            self.gone("sagemaker", region, "describe_feature_group", FeatureGroupName=name)
        elif kind == "glue_table":
            c("glue", "delete_table", CatalogId=ACCOUNT, DatabaseName=details["database"], Name=details["table"])
        elif kind == "glue_database":
            c("glue", "delete_database", CatalogId=ACCOUNT, Name=name)
        elif kind == "trial_component":
            for trial in self.items("sagemaker", region, "list_trials", "TrialSummaries", TrialComponentName=name):
                c("sagemaker", "disassociate_trial_component", TrialName=trial["TrialName"], TrialComponentName=name)
            self.detach_lineage(region, arn)
            c("sagemaker", "delete_trial_component", TrialComponentName=name)
        elif kind == "trial":
            for component in self.items("sagemaker", region, "list_trial_components", "TrialComponentSummaries", TrialName=name):
                c("sagemaker", "disassociate_trial_component", TrialName=name, TrialComponentName=component["TrialComponentName"])
            self.detach_lineage(region, arn)
            c("sagemaker", "delete_trial", TrialName=name)
        elif kind == "experiment":
            self.detach_lineage(region, arn)
            c("sagemaker", "delete_experiment", ExperimentName=name)
        elif kind in {"action", "context", "artifact"}:
            self.detach_lineage(region, arn)
            c("sagemaker", f"delete_{kind}", **{f"{kind.title()}{'Arn' if kind == 'artifact' else 'Name'}": arn if kind == "artifact" else name})
        elif kind == "ecr":
            c("ecr", "delete_repository", repositoryName=name, force=True)
        elif kind == "kinesis":
            c("kinesis", "delete_stream", StreamName=name, EnforceConsumerDeletion=True)
            self.gone("kinesis", region, "describe_stream_summary", StreamName=name)
        elif kind == "table":
            desc = c("dynamodb", "describe_table", TableName=name)["Table"]
            if desc.get("DeletionProtectionEnabled"):
                c("dynamodb", "update_table", TableName=name, DeletionProtectionEnabled=False)
                self.aws.client("dynamodb", region).get_waiter("table_exists").wait(TableName=name)
            c("dynamodb", "delete_table", TableName=name)
            self.aws.client("dynamodb", region).get_waiter("table_not_exists").wait(TableName=name)
        elif kind == "sns":
            c("sns", "delete_topic", TopicArn=arn)
        elif kind == "alarm":
            if details.get("composite"):
                c("cloudwatch", "put_composite_alarm", AlarmName=name, AlarmRule="FALSE", ActionsEnabled=False)
            c("cloudwatch", "delete_alarms", AlarmNames=[name])
        elif kind == "dashboard":
            c("cloudwatch", "delete_dashboards", DashboardNames=[name])
        elif kind == "log_group":
            c("logs", "delete_log_group", logGroupName=name)
        elif kind == "log_stream":
            c("logs", "delete_log_stream", logGroupName=details["group"], logStreamName=details["stream"])
        else:
            raise ValueError(f"No deletion handler for {kind}")


def execute(profile, plan, output):
    """Stop on failure; retain IAM access until workload/data verification passes."""
    aws = AWS(profile)
    destroyer = Destroyer(aws, output.with_suffix(".journal.jsonl"))
    resources = sorted(plan["resources"], key=lambda r: (PHASE[r["kind"]], r["id"]))
    drain = max((r["details"].get("timeout", 900) for r in resources if r["kind"] == "lambda"), default=0)
    drained = False
    jobs_stopped = False
    for item in resources:
        if not drained and PHASE[item["kind"]] > 10 and drain:
            print(f"Waiting {drain + 15}s for previously invoked Lambda writers to finish", flush=True)
            deadline = time.monotonic() + drain + 15
            while time.monotonic() < deadline:
                time.sleep(min(15, deadline - time.monotonic()))
            drained = True
        if not jobs_stopped and PHASE[item["kind"]] > 14:
            # Keep job metadata until AFTER shared log-stream cleanup, so a
            # partial failure cannot erase the evidence linking streams to PANIC.
            for job in resources:
                if job["kind"] in {"training_job", "processing_job"}:
                    destroyer.stop_sagemaker_job(job["kind"], job["region"], job["name"])
                elif job["kind"] == "glue_job":
                    destroyer.stop_glue_job(job["region"], job["name"])
            jobs_stopped = True
        if item["kind"].startswith("iam_"):
            break
        print(f"DELETE {item['id']}", flush=True)
        destroyer.record(item, "started")
        destroyer.destroy(item)
        destroyer.record(item, "deleted")
    scope = Scope(**scope_args(plan["scope"]))
    # Do not delete access if services or data are still present or verification fails.
    remaining = discover(profile, scope)
    if remaining["blockers"] or any(not r["kind"].startswith("iam_") for r in remaining["resources"]):
        save_json(output.with_suffix(".remaining.json"), remaining)
        raise RuntimeError("Workload resources remain; IAM was retained. See the remaining inventory")
    for item in resources:
        if item["kind"].startswith("iam_"):
            print(f"DELETE {item['id']}", flush=True)
            destroyer.record(item, "started")
            destroyer.destroy(item)
            destroyer.record(item, "deleted")
    remaining = discover(profile, scope)
    save_json(output.with_suffix(".remaining.json"), remaining)
    if remaining["resources"] or remaining["blockers"]:
        raise RuntimeError("Cleanup incomplete; see the remaining inventory")
    print("No resources remain in the scanned project scope. Retained administrator and AWS-managed history are excluded.")


def scope_args(settings):
    return {"include_northstar": settings["include_northstar"], "extra_users": settings["extra_users"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="default")
    parser.add_argument("--plan", type=Path, default=Path("build/destroy-plan.json"))
    parser.add_argument("--include-northstar", action="store_true")
    parser.add_argument("--extra-iam-user", action="append", default=[])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-account")
    parser.add_argument("--acknowledge-data-loss", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.execute:
            if args.confirm_account != ACCOUNT or not args.acknowledge_data_loss:
                raise ValueError("Execution requires --confirm-account 278634873542 and --acknowledge-data-loss")
            if args.include_northstar or args.extra_iam_user:
                raise ValueError("Execution uses the saved plan's scope; generate a new plan to change scope")
            plan = json.loads(args.plan.read_text(encoding="utf-8"))
            scope = Scope(**scope_args(plan["scope"]))
            fresh = discover(args.profile, scope)
            check_plan(plan, fresh, args.confirm_account, args.acknowledge_data_loss)
            execute(args.profile, fresh, args.plan)
        else:
            scope = Scope(args.include_northstar, args.extra_iam_user)
            plan = discover(args.profile, scope)
            save_json(args.plan, plan)
            print(json.dumps(dict(sorted(Counter(r["kind"] for r in plan["resources"]).items())), indent=2))
            print(f"READ-ONLY plan: {args.plan}; SHA256: {plan['sha256']}")
            if plan["blockers"]:
                print("BLOCKED:\n" + "\n".join(plan["blockers"]))
                return 2
        return 0
    except (BotoCoreError, ClientError, OSError, ValueError, KeyError, RuntimeError, TimeoutError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
