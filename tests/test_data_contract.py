"""The Glue data contract (glue/validate_and_ingest.py): every kind of bad row is caught, good rows pass."""
import subprocess
import sys
from datetime import datetime

import pytest

from conftest import ROOT, load, read_csv

glue = load("glue/validate_and_ingest.py", "glue_contract")
HOUR = datetime(2026, 12, 1, 5)


def good_row(level="row"):
    features = glue.expected_features(level)
    row = {"entity_id": "dc8:0.108.37.241:DSA8:s0:sid1:pc4:bg0:ba2:r5", "event_time": "2026-12-01T05:00:00Z",
           "server_id": "0.108.37.241", "datacenter": "dc8"}
    row.update({f: "1.01" if f in glue.RATIO_FEATURES else "3" for f in features})
    return row, features


@pytest.mark.parametrize("level", ["row", "col", "bank"])
def test_a_clean_row_passes(level):
    row, features = good_row(level)
    assert glue.check_row(row, features, HOUR, set()) is None


@pytest.mark.parametrize("change, reason", [
    ({"entity_id": " "}, "missing entity_id"),
    ({"event_time": "yesterday"}, "event_time not ISO 8601 UTC"),
    ({"event_time": "2026-12-01T07:00:00Z"}, "event_time outside the hour"),
    ({"temp": "NaN"}, "temp not finite"),
    ({"temp": "25"}, "temp out of range 0-20"),
    ({"ce_row": "-1"}, "ce_row must be a whole number >= 0"),
    ({"ce_row": "2.5"}, "ce_row must be a whole number >= 0"),
    ({"ce_row": "lots"}, "ce_row not a number"),
])
def test_each_kind_of_bad_row_is_caught(change, reason):
    row, features = good_row()
    row.update(change)
    assert glue.check_row(row, features, HOUR, set()) == reason


def test_a_repeated_report_is_caught():
    row, features = good_row()
    seen = set()
    assert glue.check_row(row, features, HOUR, seen) is None
    assert glue.check_row(dict(row), features, HOUR, seen) == "duplicate entity_id and event_time"


def test_simulated_hours_load_with_only_injected_faults_quarantined(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "sim" / "fleet_simulator.py"), "--start", "2026-12-01T00:00:00Z",
                    "--hours", "3", "--out", str(tmp_path)], check=True, capture_output=True)
    subprocess.run([sys.executable, str(ROOT / "glue" / "validate_and_ingest.py"), "--local-root", str(tmp_path)],
                   check=True, capture_output=True)
    received = sum(len(read_csv(p)) for p in tmp_path.glob("landing/telemetry/*/*/*/telemetry.csv"))
    valid = sum(len(read_csv(p)) for p in tmp_path.glob("features/*/*/*/validated.csv"))
    rejected = [r for p in tmp_path.glob("quarantine/*/*/*/rejected.csv") for r in read_csv(p)]
    assert received == 3 * (150 + 150 + 75) == valid + len(rejected)
    assert len(rejected) / received < 0.05
    allowed = ("missing entity_id", "event_time not ISO 8601 UTC", "temp not finite", "must be a whole number >= 0")
    assert all(any(a in r["reason"] for a in allowed) for r in rejected)
    assert len(list(tmp_path.glob("features/*/*/*/_SUCCESS"))) == 9
