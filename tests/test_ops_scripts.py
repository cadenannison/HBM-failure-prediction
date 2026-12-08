"""Checks on infra/teardown.ps1 and infra/rebuild.ps1: a pause must lose nothing and a rebuild must restore it all."""
import re

import pytest

from conftest import ROOT

INFRA = ROOT / "infra"
TEARDOWN = (INFRA / "teardown.ps1").read_text(encoding="utf-8")
REBUILD = (INFRA / "rebuild.ps1").read_text(encoding="utf-8")
SCHEDULE_FLAGS = ("--schedule-expression", "--flexible-time-window", "--target", "--description")
# Commands that would destroy state the rebuild depends on (data, models, configs, the API URL, subscriptions)
DESTRUCTIVE = ("s3 rm", "s3 rb", "delete-bucket", "delete-table", "delete-model-package", "delete-endpoint-config",
               "delete-model ", "delete-function", "delete-state-machine", "delete-api", "delete-topic",
               "delete-alarms", "delete-dashboards", "delete-schedule", "delete-pipeline", "delete-job",
               "delete-role", "delete-policy", "delete-feature-group")


def flag(text, name):
    m = re.search(rf'{name} ("[^"]*"|\S+)', text)
    return m.group(1) if m else None


@pytest.mark.parametrize("name", ["teardown.ps1", "rebuild.ps1"])
def test_scripts_are_ascii(name):
    # Windows PowerShell 5.1 reads a file without a byte-order mark as ANSI, so any other character breaks strings
    (INFRA / name).read_bytes().decode("ascii")


def test_teardown_deletes_no_state():
    found = [cmd for cmd in DESTRUCTIVE if cmd in TEARDOWN]
    assert not found, f"teardown must only pause; it calls {found}"


def test_teardown_saves_state_before_deleting_endpoints():
    assert TEARDOWN.index("ops/paused-state.json") < TEARDOWN.index("delete-endpoint ")
    assert "ops/paused-state.json" in REBUILD


@pytest.mark.parametrize("script", [TEARDOWN, REBUILD], ids=["teardown", "rebuild"])
def test_schedule_pause_and_resume_keep_its_definition(script):
    created = (INFRA / "09-hourly-automation.ps1").read_text(encoding="utf-8")
    create = next(line for line in created.splitlines() if line.startswith("aws scheduler create-schedule"))
    update = next(line for line in script.splitlines() if line.startswith("aws scheduler update-schedule"))
    for f in SCHEDULE_FLAGS:
        assert flag(update, f) == flag(create, f), f
    target = flag(update, "--target").removeprefix("file://")
    assert (ROOT / target).is_file()


def test_rebuild_turns_back_on_what_teardown_turns_off():
    assert "--state DISABLED" in TEARDOWN and "--state ENABLED" in REBUILD
    assert "disable-alarm-actions" in TEARDOWN and "enable-alarm-actions" in REBUILD
    assert "delete-endpoint " in TEARDOWN and "create-endpoint " in REBUILD


def test_teardown_covers_every_endpoint_the_setup_creates():
    setup = "".join((INFRA / f).read_text(encoding="utf-8") for f in ("05-deploy-endpoints.ps1", "11-v4-shadow-rollout.ps1"))
    created = {name.replace("$l", lv) for name in re.findall(r'create-endpoint --endpoint-name "([^"]+)"', setup)
               for lv in ("row", "col", "bank")}
    listed = set(re.findall(r'"(panic-[a-z]+(?:-shadow)?)"', TEARDOWN.split("$Endpoints =")[1].splitlines()[0]))
    assert created == listed
