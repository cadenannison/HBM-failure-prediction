"""The MLflow App survives a build from an empty account (Dec 12: panic-mlflow ended CreateFailed on the first apply).

Text checks, like tests/test_host_account.py: no AWS, no terraform binary.
"""
import json
import re

from conftest import ROOT

DEV = ROOT / "infra" / "terraform" / "environments" / "dev"
MAIN = (DEV / "main.tf").read_text(encoding="utf-8")
POLICY = json.loads((ROOT / "infra" / "iam" / "mlflow-artifacts-policy.json").read_text(encoding="utf-8"))
BUCKET = "arn:aws:s3:::panic-dev-data-701145280839"


def test_sagemaker_waits_for_new_roles_before_using_them():
    sleep = re.search(r'resource "time_sleep" "iam_propagation" \{(.*?)\n\}', MAIN, re.S)
    assert sleep and "module.iam.role_arns" in sleep.group(1)
    seconds = int(re.search(r'create_duration = "(\d+)s"', sleep.group(1)).group(1))
    assert seconds >= 20
    ml = re.search(r'module "ml" \{(.*?)\n\}', MAIN, re.S).group(1)
    assert re.search(r"depends_on\s*=\s*\[[^\]]*time_sleep\.iam_propagation", ml)
    assert 'source  = "hashicorp/time"' in (DEV / "versions.tf").read_text(encoding="utf-8")


def test_the_mlflow_role_has_the_documented_s3_access_on_its_artifact_store_only():
    by_resource = {}
    for s in POLICY["Statement"]:
        assert s["Effect"] == "Allow" and "Condition" not in s
        by_resource[s["Resource"]] = set(s["Action"])
    assert set(by_resource) == {BUCKET, f"{BUCKET}/artifacts/mlflow/*"}
    assert {"s3:Get*", "s3:List*"} <= by_resource[BUCKET]                       # find and list the store
    assert {"s3:Get*", "s3:Put*"} <= by_resource[f"{BUCKET}/artifacts/mlflow/*"]  # read and write artifacts
