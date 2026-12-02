"""Shared helpers for the PANIC test suite. Run from the repo root: pytest -q"""
import csv
import importlib
import importlib.util
import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "sources" / "03-dataset" / "calchas-data"
sys.path.insert(0, str(ROOT / "tests"))


def load(relpath, name):
    """Import a repo file as a fresh module. Every Lambda is called app.py, so each gets its own name."""
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def aws(monkeypatch):
    """Fake AWS (moto): no real account is touched, no credentials needed."""
    for key, value in {"AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "testing",
                       "AWS_SECRET_ACCESS_KEY": "testing", "AWS_SESSION_TOKEN": "testing"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    try:
        importlib.import_module("cryptography.x509")  # moto needs this native library
        from moto import mock_aws
    except ImportError as e:
        if os.environ.get("CI"):  # never skip in GitHub Actions: a broken CI environment must fail
            raise
        pytest.skip(f"fake AWS (moto) cannot load on this machine ({e}); these tests run in GitHub Actions")
    with mock_aws():
        yield


@pytest.fixture(scope="session")
def pool(tmp_path_factory):
    """The replay pool, exported the same way infra/09 does it."""
    out = tmp_path_factory.mktemp("pool")
    load("sim/fleet_simulator.py", "fleet_simulator_pool").export_pool(str(out))
    return out


def upload_dir(s3, bucket, local, prefix):
    for path in pathlib.Path(local).rglob("*"):
        if path.is_file():
            s3.upload_file(str(path), bucket, f"{prefix}/{path.relative_to(local).as_posix()}")


def download_prefix(s3, bucket, prefix, local):
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            target = pathlib.Path(local, *obj["Key"].split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(bucket, obj["Key"], str(target))
