"""The LocalStack check (class Labs 1 and 2): environments/local builds the same modules as dev, against the emulator.

Text checks only: no Docker and no terraform binary needed.
"""
import re

import yaml

from conftest import ROOT

TF = ROOT / "infra" / "terraform" / "environments"
LOCAL = "\n".join(p.read_text(encoding="utf-8") for p in sorted((TF / "local").glob("*.tf")))
DEV = (TF / "dev" / "main.tf").read_text(encoding="utf-8")
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["localstack"]
SCRIPT = (ROOT / "scripts" / "validate-local.ps1").read_bytes().decode("ascii")  # 5.1 reads BOM-less files as ANSI


def module_sources(text):
    return dict(re.findall(r'module "(\w+)" \{\s*source\s*=\s*"([^"]+)"', text))


def role_map(text):
    found = re.findall(r'"(panic-[\w-]+)"\s*=\s*\{\s*trust\s*=\s*"([^"]+)",\s*policy\s*=\s*"([^"]+)"', text)
    return {name: (trust, policy) for name, trust, policy in found}


def test_local_builds_the_same_storage_and_iam_modules_as_dev():
    local, dev = module_sources(LOCAL), module_sources(DEV)
    assert set(local) == {"storage", "iam"}
    assert all(local[m] == dev[m] for m in local)
    assert 'policy_dir = "${local.repo_root}/infra/iam"' in LOCAL


def test_local_roles_use_the_same_policy_documents_as_dev():
    local, dev = role_map(LOCAL), role_map(DEV)
    assert len(local) >= 10
    for name, docs in local.items():
        assert dev[name] == docs, name


def test_local_never_reaches_aws():
    assert not re.search(r'^\s*backend\s+"', LOCAL, re.M)
    assert 'access_key = "test"' in LOCAL and 'secret_key = "test"' in LOCAL
    endpoints = set(re.findall(r'(\w+)\s*=\s*"http://localhost:4566"', LOCAL))
    assert endpoints == {"dynamodb", "iam", "s3", "sts"}
    assert set(COMPOSE["environment"][0].split("=", 1)[1].split(",")) == endpoints


def test_the_emulator_image_runs_without_an_account_token():
    assert COMPOSE["image"] == "localstack/localstack:4.14"   # newer images need LOCALSTACK_AUTH_TOKEN (March 2026)
    assert COMPOSE["ports"] == ["127.0.0.1:4566:4566"]        # not exposed beyond this machine


def test_the_script_saves_evidence_restores_credentials_and_never_destroys():
    assert "docs\\evidence\\final-localstack-output.txt" in SCRIPT
    assert "$env:AWS_PROFILE = $null" in SCRIPT and "finally" in SCRIPT
    assert "--endpoint-url', 'http://localhost:4566'" in SCRIPT
    for word in ("terraform destroy", "'destroy'", "&&", "--profile"):
        assert word not in SCRIPT, word
    assert "ErrorActionPreference = 'Stop'" not in SCRIPT.split("#>", 1)[1].replace("not ErrorActionPreference = Stop", "")
