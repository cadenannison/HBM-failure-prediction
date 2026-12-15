"""An hour is ready only after it passes quality checks and all outputs finish."""
import csv
import io
import json

import pytest

from conftest import load

glue = load("glue/validate_and_ingest.py", "hourly_publication")
PART = "level=bank/dt=2026-12-01/hour=05/"
LANDING = f"landing/telemetry/{PART}telemetry.csv"
READY = f"features/{PART}_SUCCESS"
VALIDATED = f"features/{PART}validated.csv"
REJECTED = f"quarantine/{PART}rejected.csv"


def telemetry(good, bad=0):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=glue.ID_COLUMNS + glue.expected_features("bank"))
    writer.writeheader()
    for i in range(good + bad):
        row = dict.fromkeys(glue.expected_features("bank"), "1")
        row.update(entity_id=f"bank-{i}", event_time="2026-12-01T05:00:00Z",
                   server_id="server-1", datacenter="dc1")
        if i >= good:
            row["temp"] = "NaN"
        writer.writerow(row)
    return stream.getvalue()


class MemoryStore:
    """Capture publication order and inject write failures without AWS."""

    def __init__(self, content):
        self.data = {LANDING: content}
        self.records = []
        self.events = []
        self.fail_record = None
        self.fail_key = None

    def keys(self, prefix):
        return [key for key in self.data if key.startswith(prefix)]

    def read(self, key):
        return self.data[key]

    def write(self, key, text):
        if key == self.fail_key:
            raise RuntimeError("interrupted output")
        self.data[key] = text
        self.events.append(key)

    def put_record(self, group, record):
        if len(self.records) + 1 == self.fail_record:
            raise RuntimeError("interrupted Feature Store")
        self.records.append((group, record))
        self.events.append("PutRecord")

    def metrics(self, *counts):
        self.events.append(counts)


def configure(monkeypatch, content):
    store = MemoryStore(content)
    monkeypatch.setattr(glue, "get_args", lambda: {"max_bad_share": "0.2"})
    monkeypatch.setattr(glue, "Store", lambda args: store)
    return store


def test_bad_hour_publishes_quarantine_and_metrics_but_no_accepted_data(monkeypatch):
    store = configure(monkeypatch, telemetry(7, 3))
    for _ in range(2):
        with pytest.raises(SystemExit, match="DATA CONTRACT FAILED"):
            glue.main()
        assert READY not in store.data and VALIDATED not in store.data
        assert store.records == []
    assert len(list(csv.DictReader(io.StringIO(store.data[REJECTED])))) == 3
    assert ("bank", 10, 7, 3) in store.events


def test_a_corrected_rejected_hour_can_be_retried_and_marker_is_last(monkeypatch):
    store = configure(monkeypatch, telemetry(7, 3))
    with pytest.raises(SystemExit):
        glue.main()
    store.data[LANDING] = telemetry(10)
    glue.main()
    assert json.loads(store.data[READY]) == {"received": 10, "valid": 10, "quarantined": 0}
    assert store.events[-1] == READY
    assert store.events.index(VALIDATED) > store.events.index("PutRecord")
    before = list(store.events)
    glue.main()
    assert store.events == before  # accepted hours are not published twice


def test_exactly_twenty_percent_bad_is_accepted(monkeypatch):
    store = configure(monkeypatch, telemetry(8, 2))
    glue.main()
    assert len(store.records) == 8
    assert json.loads(store.data[READY]) == {"received": 10, "valid": 8, "quarantined": 2}
    assert store.events[-1] == READY


@pytest.mark.parametrize("content", ["", telemetry(0)])
def test_empty_and_header_only_hours_are_rejected(monkeypatch, content):
    store = configure(monkeypatch, content)
    with pytest.raises(SystemExit, match="DATA CONTRACT FAILED"):
        glue.main()
    assert READY not in store.data and VALIDATED not in store.data and not store.records
    assert ("bank", 0, 0, 0) in store.events


def test_interrupted_feature_store_write_never_publishes_ready(monkeypatch):
    store = configure(monkeypatch, telemetry(3))
    store.fail_record = 2
    with pytest.raises(RuntimeError, match="Feature Store"):
        glue.main()
    assert READY not in store.data and VALIDATED not in store.data
    store.fail_record = None
    glue.main()
    assert store.events[-1] == READY
    assert json.loads(store.data[READY])["valid"] == 3


def test_interrupted_csv_write_leaves_hour_retryable(monkeypatch):
    store = configure(monkeypatch, telemetry(3))
    store.fail_key = VALIDATED
    with pytest.raises(RuntimeError, match="output"):
        glue.main()
    assert READY not in store.data
    store.fail_key = None
    glue.main()
    assert store.events[-1] == READY


def test_interrupted_marker_write_leaves_hour_retryable(monkeypatch):
    store = configure(monkeypatch, telemetry(3))
    store.fail_key = READY
    with pytest.raises(RuntimeError, match="output"):
        glue.main()
    assert VALIDATED in store.data and READY not in store.data
    store.fail_key = None
    glue.main()
    assert store.events[-1] == READY
