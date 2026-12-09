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


# ---- infra/12-drills.ps1: every drill puts back what it changes and keeps BUCKET ----
DRILLS = (INFRA / "12-drills.ps1").read_text(encoding="utf-8")
DRILL_NAMES = ("drift", "data-quality", "refused-hour", "missed-hour")
ENV_WRITE = "update-function" + "-configuration"


def function_body(text, name):
    m = re.search(rf"function {re.escape(name)}[^\n]*\{{\n(.*?)\n\}}\n", text, re.S)
    assert m, name
    return m.group(1)


def test_drills_script_is_ascii():
    (INFRA / "12-drills.ps1").read_bytes().decode("ascii")


def test_every_drill_is_defined_with_its_alarm_and_a_limit():
    table = DRILLS.split("$Drills = @{")[1].split("\n}\n")[0]
    for name, alarm in (("drift", "panic-drift"), ("data-quality", "panic-data-quality"),
                        ("refused-hour", "panic-hourly-failed"), ("missed-hour", "panic-hourly-missed")):
        line = next(ln for ln in table.splitlines() if ln.strip().startswith(f'"{name}"'))
        assert f'Alarm = "{alarm}"' in line and "LimitMin =" in line
    assert '"rollback-plan"' in DRILLS.split("param(")[1].split("[switch]")[0]


def test_drill_variables_match_the_testing_guide():
    table = DRILLS.split("$Drills = @{")[1]
    assert 'TEMP_SHIFT = "1.05"' in next(ln for ln in table.splitlines() if '"drift"' in ln)
    assert 'BAD_SHARE = "0.10"' in next(ln for ln in table.splitlines() if '"data-quality"' in ln)
    assert 'BAD_SHARE = "0.30"' in next(ln for ln in table.splitlines() if '"refused-hour"' in ln)


def test_every_environment_write_keeps_bucket():
    # the Lambda environment is replaced as a whole: the only writer starts from BUCKET, and nothing else writes
    assert '$B = "panic-dev-data-$Acct"' in DRILLS and '$Acct = "278634873542"' in DRILLS
    writes = [ln for ln in DRILLS.splitlines() if ENV_WRITE in ln]
    assert len(writes) == 1 and "--environment file://" in writes[0]
    body = function_body(DRILLS, "Set-SimEnv")
    assert ENV_WRITE in body
    assert "[ordered]@{ BUCKET = $B }" in body
    assert "Variables=" not in DRILLS


def test_every_drill_restores_in_finally():
    assert "Set-SimEnv @{}" in function_body(DRILLS, "Restore-Environment")
    finally_block = DRILLS.split("} finally {")[1]
    assert "Restore-Environment" in finally_block and "Enable-Schedule" in finally_block
    # the drill is applied inside try, before finally restores it
    assert DRILLS.index("Set-SimEnv $d.Vars") < DRILLS.index("} finally {")
    assert DRILLS.index("Disable-Schedule }") < DRILLS.index("} finally {")


def test_restore_switch_restores_environment_and_schedule_without_a_drill():
    restore_block = DRILLS.split("if ($Restore) {")[1].split("# ---- rollback-plan")[0]
    assert "Restore-Environment" in restore_block and "Enable-Schedule" in restore_block
    assert "Set-SimEnv $d.Vars" not in restore_block and "Disable-Schedule" not in restore_block


def test_schedule_lines_are_the_teardown_and_rebuild_lines():
    off = next(ln.strip() for ln in TEARDOWN.splitlines() if ln.startswith("aws scheduler update-schedule"))
    on = next(ln.strip() for ln in REBUILD.splitlines() if ln.startswith("aws scheduler update-schedule"))
    assert off in function_body(DRILLS, "Disable-Schedule")
    assert on.replace("| Out-Null", "").strip() in function_body(DRILLS, "Enable-Schedule")
    for f in SCHEDULE_FLAGS:
        assert flag(off, f) and flag(off, f) == flag(on, f)


def test_rollback_plan_changes_nothing():
    block = DRILLS.split('if ($Drill -eq "rollback-plan") {')[1].split("# ---- a live drill")[0]
    assert "reliability/promote.py plan" in block and "--force-plan" in block
    for writer in ("Set-SimEnv", "Disable-Schedule", "Enable-Schedule", "update-", "put-", "create-", "delete-"):
        assert writer not in block
    assert "rollback-plan-$stamp.txt" in block


def test_drills_save_evidence_and_the_evidence_table_lists_them():
    assert "docs\\evidence\\drill-$Drill-$stamp.txt" in DRILLS and "describe-alarm-history" in DRILLS
    assert 'Get-Date -Format "yyyyMMdd-HHmm"' in DRILLS
    lines = (ROOT / "docs" / "evidence" / "README.md").read_text(encoding="utf-8").splitlines()
    header = next(ln for ln in lines if ln.startswith("| Drill"))
    for col in ("Date", "Alarm", "Minutes to alarm", "Minutes to recover", "Runbook section followed",
                "What we would change"):
        assert col in header
    for name in DRILL_NAMES + ("rollback-plan",):
        assert any(ln.startswith(f"| {name} |") for ln in lines)
