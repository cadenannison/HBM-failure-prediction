"""The daily Evidently drift job (monitoring/evidently_report.py). Evidently itself is only needed for the last test."""
import importlib.util
from datetime import datetime, timezone

import pytest

from conftest import load

ev = load("monitoring/evidently_report.py", "panic_evidently_report")


def test_window_is_the_whole_hours_before_now_oldest_first():
    now = datetime(2026, 12, 2, 6, 30, tzinfo=timezone.utc)
    hours = ev.window(now, 24)
    assert len(hours) == 24
    assert hours[0] == ("2026-12-01", "06") and hours[-1] == ("2026-12-02", "05")


def test_only_model_features_are_compared():
    reference = ["peak_power", "temp", "ce_row", "sid_0", "failed_next_hour"]
    current = ["entity_id", "event_time", "server_id", "datacenter", "temp", "peak_power", "ce_row", "sid_0"]
    assert ev.feature_columns(reference, current) == ["peak_power", "temp", "ce_row", "sid_0"]


def test_psi_rises_with_drift_so_one_comparison_fits_every_feature():
    summary = ev.summarize({"temp": 9.47, "peak_power": 0.05, "ce_row": 0.26, "aver_power": 0.25})
    assert summary["drifted"] == ["temp", "ce_row"]  # worst first; exactly 0.25 is not drift
    assert summary["drifted_share"] == 0.5 and summary["worst_feature"] == "temp"
    assert ev.summarize({})["drifted_share"] == 0.0


def test_psi_is_read_from_the_value_drift_metrics_only():
    snapshot = {"metrics": [
        {"config": {"type": "evidently:metric_v2:DriftedColumnsCount"}, "value": {"count": 1, "share": 0.5}},
        {"config": {"type": "evidently:metric_v2:ValueDrift", "column": "temp", "method": "psi"}, "value": 9.47},
        {"config": {"type": "evidently:metric_v2:ValueDrift", "column": "ce_row", "method": "psi"}, "value": 0.07},
    ]}
    assert ev.psi_from_snapshot(snapshot) == {"temp": 9.47, "ce_row": 0.07}


@pytest.mark.skipif(importlib.util.find_spec("evidently") is None, reason="evidently not installed")
def test_a_hotter_fleet_is_reported_as_drift(tmp_path, pool):
    """End to end on simulated data: a 30% temperature shift must show up as temp drift."""
    import os
    import subprocess
    import sys

    from conftest import ROOT
    out = tmp_path / "sim"
    env = {**os.environ, "TEMP_SHIFT": "1.3"}
    subprocess.run([sys.executable, "sim/fleet_simulator.py", "--start", "2026-12-01T00:00:00Z", "--hours", "3",
                    "--out", str(out)], cwd=ROOT, check=True, env=env, capture_output=True)
    subprocess.run([sys.executable, "glue/validate_and_ingest.py", "--local-root", str(out)], cwd=ROOT, check=True,
                   capture_output=True)
    args = ev.parse_args(["--local-root", str(out), "--reference-root", str(pool), "--now", "2026-12-01T03:00:00Z",
                          "--hours", "3", "--levels", "row"])
    report = ev.run(args)
    assert "temp" in report["levels"]["row"]["drifted"]
