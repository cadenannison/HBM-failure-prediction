"""Reliability tools (reliability/): SLO math, the promotion gate, rollout plans, and their contract with the monitor."""
import json
import re
from datetime import datetime, timedelta, timezone

import boto3
import pytest

from conftest import ROOT, load
from test_monitor import BUCKET, put_hour, setup

slo = load("reliability/slo_report.py", "slo_report")
promote = load("reliability/promote.py", "promote")
T0 = datetime(2026, 12, 2, 0, 0, tzinfo=timezone.utc)


def run(hour, minutes=1.5, status="SUCCEEDED", start_minute=5):
    start = T0 + timedelta(hours=hour, minutes=start_minute)
    return {"name": f"h{hour}", "status": status, "startDate": start, "stopDate": start + timedelta(minutes=minutes)}


# ---------------- SLO math ----------------

def test_freshness_counts_on_time_successes_only():
    execs = [run(h) for h in range(10)]
    execs[2] = run(2, minutes=20)            # finished at 00:25, after the 00:20 deadline
    execs[3] = run(3, status="FAILED")
    execs.append(run(3, minutes=3, start_minute=9))  # a retry by hand that made the deadline: hour 3 is good
    r = slo.freshness(execs, T0, T0 + timedelta(hours=10))
    assert (r["good"], r["bad"], r["paused"]) == (9, 1, 0)
    assert r["bad_hours"] == ["2026-12-02T02:00Z"]


def test_short_gaps_are_missed_hours_long_gaps_are_pauses():
    execs = [run(h) for h in (0, 1, 3, 4, 9, 10)]  # hour 2 missing (missed), hours 5 to 8 missing (paused)
    r = slo.freshness(execs, T0, T0 + timedelta(hours=11))
    assert (r["good"], r["bad"], r["paused"]) == (6, 1, 4)
    strict = slo.freshness(execs, T0, T0 + timedelta(hours=11), strict=True)
    assert (strict["bad"], strict["paused"]) == (5, 0)


def test_an_hour_before_its_deadline_is_not_counted_yet():
    r = slo.freshness([run(0)], T0, T0 + timedelta(hours=1, minutes=10))  # hour 1 is due at 01:20
    assert r["good"] + r["bad"] == 1


def test_budget_and_data_quality_and_actions():
    b = slo.budget(good=713, bad=7, target=0.99)
    assert b["within"] and b["budget_allowed"] == 7.2 and b["budget_left"] == 0.2
    assert not slo.budget(good=712, bad=8, target=0.99)["within"]
    dq = slo.data_quality({T0: 1.0, T0 + timedelta(hours=1): 5.0, T0 + timedelta(hours=2): 9.5})
    assert (dq["good"], dq["bad"]) == (2, 1)
    acts = slo.actions([{"status": s} for s in ("SUCCEEDED", "SUCCEEDED", "FAILED", "RUNNING", "ABORTED")])
    assert (acts["good"], acts["bad"]) == (2, 2)


def test_model_quality_floors():
    rows = [{"level": "row", "tp": "3", "fp": "20", "fn": "1"}, {"level": "bank", "tp": "1", "fp": "9", "fn": "0"}]
    q = slo.model_quality(rows)
    assert q["row"]["within"] and q["row"]["precision"] == 0.13
    assert not q["bank"]["within"]  # 10% real alerts is under the bank's 20% floor
    assert q["col"]["within"] and q["col"]["precision"] is None  # no data is not a breach


# ---------------- promotion gate and rollout plan ----------------

def quality(level, tp, fp, fn, hours):
    return [{"level": level, "shadow_version": "4", "shadow_tp": str(tp), "shadow_fp": str(fp), "shadow_fn": str(fn),
             "shadow_tn": "100"} for _ in range(hours)]


def test_gate_passes_a_healthy_challenger_and_says_why_it_blocks():
    good = quality("row", 1, 3, 0, 24) + quality("col", 1, 4, 1, 24) + quality("bank", 1, 2, 1, 24)
    verdicts, passed = promote.gate(good)
    assert passed, verdicts
    bad = quality("row", 1, 3, 0, 10) + quality("col", 0, 5, 1, 24) + quality("bank", 1, 2, 1, 24)
    verdicts, passed = promote.gate(bad, shadow_errors=2)
    assert not passed
    assert any("graded shadow hours" in r for r in verdicts["row"]["reasons"])
    assert any("precision" in r for r in verdicts["col"]["reasons"])
    assert any("shadow scoring errors" in r for r in verdicts["bank"]["reasons"])


def test_hours_without_shadow_scores_do_not_count():
    rows = quality("row", 1, 3, 0, 24) + [{"level": "row", "shadow_tp": "", "shadow_fp": "", "shadow_fn": ""}] * 5
    verdicts, _ = promote.gate(rows)
    assert verdicts["row"]["hours"] == 24


LIVE_ENV = {"BUCKET": "panic-dev-data-278634873542", "TABLE": "panic-audit", "DEDUP_HOURS": "24",
            "STATE_MACHINE_ARN": "arn:aws:states:us-east-1:278634873542:stateMachine:panic-actions",
            "MODEL_VERSION": "3", "ROW_THRESHOLD": "0.95", "COL_THRESHOLD": "0.97", "BANK_THRESHOLD": "0.97",
            "SHADOW_VERSION": "4", "SHADOW_ROW_THRESHOLD": "0.96", "SHADOW_COL_THRESHOLD": "0.95",
            "SHADOW_BANK_THRESHOLD": "0.98"}
LIVE_CONFIGS = {lv: f"panic-{lv}-v3" for lv in ("row", "col", "bank")}


def test_promotion_keeps_every_other_setting_and_turns_shadow_off():
    after = promote.promoted_environment(LIVE_ENV, 4, {"row": 0.96, "col": 0.95, "bank": 0.98})
    assert after["MODEL_VERSION"] == "4" and after["ROW_THRESHOLD"] == "0.96" and after["BANK_THRESHOLD"] == "0.98"
    assert not any(k.startswith("SHADOW_") for k in after)
    assert {k: after[k] for k in ("BUCKET", "TABLE", "DEDUP_HOURS", "STATE_MACHINE_ARN")} == \
        {k: LIVE_ENV[k] for k in ("BUCKET", "TABLE", "DEDUP_HOURS", "STATE_MACHINE_ARN")}


def test_rollback_restores_exactly_what_was_live():
    rec = promote.plan_record(LIVE_ENV, LIVE_CONFIGS, 4, {"row": 0.96, "col": 0.95, "bank": 0.98}, {}, True)
    assert rec["before"]["scorer_environment"] == LIVE_ENV
    rollback_env = next(v for k, v in rec["env_files"].items() if k.endswith("rollback-env.json"))
    assert rollback_env == {"Variables": dict(sorted(LIVE_ENV.items()))}
    assert "panic-row-v3" in " ".join(rec["rollback_commands"])
    assert "panic-row-v4" in " ".join(rec["promote_commands"])
    # endpoints switch before the scorer's thresholds do, in both directions
    for cmds in (rec["promote_commands"], rec["rollback_commands"]):
        assert max(i for i, c in enumerate(cmds) if "update-endpoint " in c) < \
            next(i for i, c in enumerate(cmds) if "update-function-configuration" in c)
        assert all(c.startswith("aws ") for c in cmds)  # plain CLI lines: same in PowerShell, bash and zsh


# ---------------- contracts with the rest of the repo ----------------

def test_precision_floors_match_training():
    train = (ROOT / "ml" / "train.py").read_text()
    floors = json.loads(re.search(r"PRECISION_FLOOR = (\{.*?\})", train).group(1).replace("'", '"'))
    for module in (slo, promote):
        assert module.PRECISION_FLOOR == {lv: floors[lv] for lv in ("row", "col", "bank")}


def test_monitor_output_feeds_the_gate_and_the_slo_report(aws, monkeypatch, pool):
    s3, rows, monitor = setup(monkeypatch, pool, "monitor_app_contract")
    put_hour(s3, rows, 3, ["tp"] * 2 + ["fp"] + ["fn"] + ["tn"] * 146, shadow_alerts={0, 1, 3})
    monitor.handler({"now": "2026-12-02T05:07:00Z"}, None)
    window = (T0, T0 + timedelta(days=1))
    for module in (slo, promote):
        got = module.live_quality_rows(boto3.client("s3"), *window, bucket=BUCKET)
        assert len(got) == 1 and got[0]["level"] == "row"
    verdicts, _ = promote.gate(promote.live_quality_rows(boto3.client("s3"), *window, bucket=BUCKET), min_hours=1,
                               min_failures=1)
    assert (verdicts["row"]["tp"], verdicts["row"]["fp"], verdicts["row"]["fn"]) == (3, 0, 0)
    assert verdicts["row"]["pass"]
    q = slo.model_quality(slo.live_quality_rows(boto3.client("s3"), *window, bucket=BUCKET))
    assert (q["row"]["tp"], q["row"]["fp"], q["row"]["fn"]) == (2, 1, 1)


def test_slo_report_reads_the_alarm_metric_math():
    queries = json.loads((ROOT / "infra" / "monitoring" / "alarms" / "panic-data-quality.json").read_text())["Metrics"]
    assert any(q["Id"] == "share" and q.get("ReturnData") for q in queries)


ALARMS = sorted((ROOT / "infra" / "monitoring" / "alarms").glob("*.json"))
RUNBOOK = (ROOT / "docs" / "runbook.md").read_text()


@pytest.mark.parametrize("path", ALARMS, ids=lambda p: p.stem)
def test_every_alarm_links_its_runbook_section(path):
    alarm = json.loads(path.read_text())
    assert f"### {alarm['AlarmName']}\n" in RUNBOOK, "add a runbook section with this exact heading"
    assert alarm["AlarmDescription"].endswith(f"docs/runbook.md#{alarm['AlarmName']}")
    assert len(alarm["AlarmDescription"]) <= 1024  # CloudWatch's limit


def test_runbook_internal_links_resolve():
    def anchor(heading):
        return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")
    anchors = {anchor(h) for h in re.findall(r"^#+ (.+)$", RUNBOOK, re.M)}
    for target in re.findall(r"\]\(#([^)]+)\)", RUNBOOK):
        assert target in anchors, target


def test_every_alarm_is_named_in_the_slo_doc():
    doc = (ROOT / "docs" / "slo.md").read_text()
    for path in ALARMS:
        assert f"`{path.stem}`" in doc, path.stem


def test_every_alarm_has_one_tier_that_matches_the_runbook_table():
    rows = {}
    for line in RUNBOOK.split("## Alert tiers and escalation", 1)[1].split("\n## ", 1)[0].splitlines():
        m = re.match(r"\| (P[1-4]) \|", line)
        if m:
            for name in re.findall(r"`(panic-[a-z-]+)`", line):
                rows[name] = m.group(1)
    for path in ALARMS:
        alarm = json.loads(path.read_text())
        tier = re.match(r"(P[1-4])\. ", alarm["AlarmDescription"])
        assert tier, f"{path.stem}: description must start with its tier, e.g. 'P2. '"
        assert rows.get(alarm["AlarmName"]) == tier.group(1), alarm["AlarmName"]
    assert len(ALARMS) >= 6 and {"P1", "P2", "P3", "P4"} <= set(rows.values())


def test_every_alarm_runbook_has_the_six_sections():
    sections = ["**Detection.**", "**Triage (< 5 minutes).**", "**Containment options.**", "**Escalation.**",
                "**Resolution verification.**", "**Post-incident actions.**"]
    for path in ALARMS:
        body = RUNBOOK.split(f"### {path.stem}\n", 1)[1].split("\n### ", 1)[0]
        positions = [body.find(s) for s in sections]
        assert -1 not in positions and positions == sorted(positions), path.stem
        assert "Postmortem required:" in body, path.stem


def test_alert_storm_is_a_share_so_catch_up_runs_do_not_trip_it():
    alarm = json.loads((ROOT / "infra" / "monitoring" / "alarms" / "panic-alert-storm.json").read_text())
    expr = next(m for m in alarm["Metrics"] if m.get("ReturnData"))["Expression"]
    assert "/" in expr and 0 < alarm["Threshold"] < 1
    names = {m["MetricStat"]["Metric"]["MetricName"] for m in alarm["Metrics"] if "MetricStat" in m}
    assert names == {"Alerts", "PartsScored"}
