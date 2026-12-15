"""Training data must match the approved schema and be identified before any fit."""
import csv
import hashlib
import io
import json
import subprocess
import sys

import pytest

from conftest import DATA, ROOT, load

prep = load("ml/prep.py", "panic_prep_validation")


def table(level, labels=(0, 1)):
    return [list(prep.COLUMNS[level])] + [
        ["1"] * (len(prep.COLUMNS[level]) - 1) + [str(label)] for label in labels]


def encode(rows):
    stream = io.StringIO(newline="")
    csv.writer(stream).writerows(rows)
    return stream.getvalue().encode()


def dataset(folder):
    for level, filename in prep.FILES.items():
        (folder / filename).write_bytes(encode(table(level)))


@pytest.mark.parametrize("level", prep.FILES)
def test_exact_schema_and_identity_for_every_level(level):
    content = encode(table(level))
    assert prep.validate_bytes(content, level) == {
        "level": level, "file_name": prep.FILES[level], "row_count": 2, "failure_count": 1,
        "columns": list(prep.COLUMNS[level]), "sha256": hashlib.sha256(content).hexdigest(),
    }


@pytest.mark.parametrize("change", ["missing", "extra", "reordered", "duplicate", "label_first"])
def test_schema_differences_are_rejected(change):
    rows = table("row")
    if change == "missing":
        rows[0].pop(0)
    elif change == "extra":
        rows[0].append("unapproved")
    elif change == "reordered":
        rows[0][0], rows[0][1] = rows[0][1], rows[0][0]
    elif change == "duplicate":
        rows[0][1] = rows[0][0]
    else:
        rows[0].insert(0, rows[0].pop())
    with pytest.raises(ValueError, match="columns must match"):
        prep.validate_bytes(encode(rows), "row")


@pytest.mark.parametrize("value", ["NaN", "inf", "-inf", "", "abc"])
def test_features_must_be_finite_numbers(value):
    rows = table("bank")
    rows[1][0] = value
    with pytest.raises(ValueError, match="not (finite|a number)"):
        prep.validate_bytes(encode(rows), "bank")


@pytest.mark.parametrize("column,value", [
    ("Temp", "20.01"), ("Peak Power", "-0.1"), ("Aver Power", "21"),
    ("CE_Cell", "-1"), ("CE_Cell", "0.5"), ("SID_0", "-1"), ("NumType", "0.1"),
])
def test_hourly_feature_range_and_whole_number_rules_apply(column, value):
    rows = table("row")
    rows[1][prep.COLUMNS["row"].index(column)] = value
    with pytest.raises(ValueError, match="(outside 0-20|whole number)"):
        prep.validate_bytes(encode(rows), "row")


@pytest.mark.parametrize("label", ["-1", "2", "0.5", "1.00000000000000000001", "NaN", "inf", "", "fail"])
def test_labels_are_binary_before_any_integer_conversion(label):
    rows = table("bank")
    rows[1][-1] = label
    with pytest.raises(ValueError, match="label must be 0 or 1"):
        prep.validate_bytes(encode(rows), "bank")


@pytest.mark.parametrize("labels,reason", [((), "empty"), ((0, 0), "at least one failure")])
def test_empty_or_all_healthy_tables_are_rejected(labels, reason):
    with pytest.raises(ValueError, match=reason):
        prep.validate_bytes(encode(table("bank", labels)), "bank")


@pytest.mark.parametrize("delta", [-1, 1])
def test_rows_must_have_the_exact_number_of_fields(delta):
    rows = table("bank")
    rows[1] = rows[1][:-1] if delta < 0 else rows[1] + ["extra"]
    with pytest.raises(ValueError, match="fields"):
        prep.validate_bytes(encode(rows), "bank")


def test_report_is_deterministic_and_does_not_modify_input_order_or_bytes(tmp_path):
    dataset(tmp_path)
    before = {name: (tmp_path / name).read_bytes() for name in prep.FILES.values()}
    report = tmp_path / "report.json"
    prep.prepare(tmp_path, report)
    first = report.read_bytes()
    prep.prepare(tmp_path, report)
    assert report.read_bytes() == first
    assert before == {name: (tmp_path / name).read_bytes() for name in prep.FILES.values()}
    assert len(json.loads(first)["files"]) == 4


def test_one_invalid_level_fails_cli_without_a_report(tmp_path):
    dataset(tmp_path)
    (tmp_path / prep.FILES["server"]).write_bytes(encode(table("server", (0,))))
    report = tmp_path / "report.json"
    result = subprocess.run([sys.executable, str(ROOT / "ml/prep.py"), "--input-dir", str(tmp_path),
                             "--report", str(report)], capture_output=True, text=True)
    assert result.returncode != 0
    assert "TRAINING DATA CONTRACT FAILED" in result.stderr and "server" in result.stderr
    assert not report.exists()


def test_training_checks_the_prep_hash_and_returns_the_validated_bytes(tmp_path):
    dataset(tmp_path)
    report = tmp_path / "report.json"
    prep.prepare(tmp_path, report)
    path = tmp_path / prep.FILES["bank"]
    content, identity = prep.training_input(tmp_path, "bank", report)
    assert content == path.read_bytes() and identity["sha256"] == hashlib.sha256(content).hexdigest()
    path.write_bytes(content.replace(b"\r\n", b"\n"))  # same records, different exact input bytes
    with pytest.raises(ValueError, match="does not match"):
        prep.training_input(tmp_path, "bank", report)


def test_training_rejects_an_ambiguous_report(tmp_path):
    dataset(tmp_path)
    report = tmp_path / "report.json"
    manifest = prep.prepare(tmp_path, report)
    manifest["files"].append(manifest["files"][0])
    report.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="does not match"):
        prep.training_input(tmp_path, "row", report)


def test_committed_served_level_tables_satisfy_the_approved_rules():
    for level in ("row", "col", "bank"):
        content, identity = prep.training_input(DATA / "processed_data", level)
        assert identity["failure_count"] > 0 and identity["row_count"] > 0
        assert hashlib.sha256(content).hexdigest() == identity["sha256"]


def test_committed_server_outlier_is_rejected_by_the_approved_range():
    with pytest.raises(ValueError, match="server row 18425: Temp is outside 0-20"):
        prep.training_input(DATA / "processed_data", "server")
