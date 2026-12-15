"""Cleaning excludes invalid observations with provenance and preserves pre-clean split assignments."""
import csv
import hashlib
import io
import json
import subprocess
import sys

import numpy as np
import pytest

from conftest import DATA, ROOT, load

prep = load("ml/prep.py", "training_cleaning_prep")


def content(level, changes=()):
    rows = [["1"] * (len(prep.COLUMNS[level]) - 1) + [str(i % 2)] for i in range(6)]
    for position, column, value in changes:
        rows[position][prep.COLUMNS[level].index(column)] = value
    stream = io.StringIO(newline="")
    csv.writer(stream).writerows([prep.COLUMNS[level], *rows])
    return stream.getvalue().encode()


def dataset(path, changes=()):
    path.mkdir()
    for level, filename in prep.FILES.items():
        (path / filename).write_bytes(content(level, changes if level == "server" else ()))


@pytest.mark.parametrize("column,value", [
    ("Temp", "27.46472211"), ("Temp", "NaN"), ("Aver Power", "inf"),
    ("Peak Power", "-0.1"), ("CE_Cell", "-1"), ("UER_Cell", "0.5"),
    ("label", "0.5"), ("label", "2"), ("label", "fail"),
])
def test_row_violations_are_removed_with_original_values_positions_and_reason(column, value):
    original = content("server", [(2, column, value)])
    cleaned, report = prep.clean_bytes(original, "server")
    rows = list(csv.reader(io.StringIO(cleaned.decode())))
    source_rows = list(csv.reader(io.StringIO(original.decode())))
    assert rows == [source_rows[0], *source_rows[1:3], *source_rows[4:]]
    assert report["source_row_count"] == 6 and report["cleaned"]["row_count"] == 5
    assert report["source_sha256"] == hashlib.sha256(original).hexdigest()
    assert report["cleaned"]["sha256"] == hashlib.sha256(cleaned).hexdigest()
    assert report["rejected_rows"][0]["source_row"] == 2
    assert report["rejected_rows"][0]["csv_line"] == 4
    assert report["rejected_rows"][0]["values"] == source_rows[3]
    assert report["rejected_rows"][0]["reason"]


def test_clean_tables_keep_exact_original_bytes():
    original = content("bank")
    cleaned, report = prep.clean_bytes(original, "bank")
    assert cleaned == original and report["rejected_rows"] == []


def test_bad_width_is_removed_but_bad_header_aborts():
    original = content("bank")
    cleaned, report = prep.clean_bytes(original + b"1,2,3\r\n", "bank")
    assert report["cleaned"]["row_count"] == 6
    assert report["rejected_rows"][0]["reason"] == "expected 18 fields, got 3"
    assert len(list(csv.reader(io.StringIO(cleaned.decode())))) == 7
    with pytest.raises(ValueError, match="columns must match"):
        prep.clean_bytes(original.replace(b"Peak Power", b"Wrong Name", 1), "bank")


def test_cleaning_cannot_remove_the_last_failure_and_continue():
    original = content("server")
    rows = list(csv.reader(io.StringIO(original.decode())))
    for row in rows[1:]:
        if row[-1] == "1":
            row[0] = "NaN"
    stream = io.StringIO(newline="")
    csv.writer(stream).writerows(rows)
    with pytest.raises(ValueError, match="at least one failure"):
        prep.clean_bytes(stream.getvalue().encode(), "server")


def test_all_invalid_rows_cannot_produce_a_trainable_snapshot():
    bad = [(i, "Temp", "NaN") for i in range(6)]
    with pytest.raises(ValueError, match="empty"):
        prep.clean_bytes(content("server", bad), "server")


def test_clean_snapshot_reports_and_training_identity_match_without_editing_sources(tmp_path):
    source, output = tmp_path / "source", tmp_path / "clean"
    dataset(source, [(2, "Temp", "27")])
    before = {p.name: p.read_bytes() for p in source.iterdir()}
    cleaning = prep.clean_dataset(source, output)
    validation_path = tmp_path / "validation.json"
    validation = prep.prepare(output / "data", validation_path)
    result, info = prep.cleaned_training_input(source, "server", output / "cleaning.json", validation_path)
    assert result == (output / "data" / prep.FILES["server"]).read_bytes()
    assert info["cleaned"] == validation["files"][-1]
    assert cleaning["files"][-1]["source_row_count"] == 6
    assert before == {p.name: p.read_bytes() for p in source.iterdir()}


@pytest.mark.parametrize("change", ["source", "clean_report", "prep_report"])
def test_changed_source_or_reports_cannot_reach_training(tmp_path, change):
    source, output = tmp_path / "source", tmp_path / "clean"
    dataset(source, [(2, "Temp", "27")])
    prep.clean_dataset(source, output)
    report = tmp_path / "validation.json"
    prep.prepare(output / "data", report)
    if change == "source":
        path = source / prep.FILES["server"]
        path.write_bytes(path.read_bytes().replace(b"27,", b"28,"))  # same retained data, changed raw source
    else:
        path = output / "cleaning.json" if change == "clean_report" else report
        data = json.loads(path.read_text())
        data["files"][-1]["source_sha256" if change == "clean_report" else "sha256"] = "0" * 64
        path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="does not match"):
        prep.cleaned_training_input(source, "server", output / "cleaning.json", report)


def test_cleaner_refuses_in_place_or_existing_output(tmp_path):
    source = tmp_path / "source"
    dataset(source)
    with pytest.raises(ValueError, match="separate empty"):
        prep.clean_dataset(source, source)
    output = tmp_path / "clean"
    prep.clean_dataset(source, output)
    with pytest.raises(ValueError, match="separate empty"):
        prep.clean_dataset(source, output)


def test_global_cleaning_failure_does_not_publish_a_partial_snapshot(tmp_path):
    source, output = tmp_path / "source", tmp_path / "clean"
    dataset(source, [(i, "Temp", "NaN") for i in range(6)])
    with pytest.raises(ValueError, match="empty"):
        prep.clean_dataset(source, output)
    assert not output.exists()


def test_dropped_rows_keep_the_original_test_and_cross_validation_assignments():
    train = load("ml/train.py", "train_original_positions")
    source_count, seed = 503, 0
    positions = np.array([i for i in range(source_count) if i not in {0, 9, 10, 50, 250}])
    fit_idx, test_idx, folds = train.source_partitions(source_count, positions, 0.3, seed, 4)
    original_fit, original_test = train.episode_safe_split(source_count, 0.3, seed)
    assert np.array_equal(positions[fit_idx], np.flatnonzero(original_fit & np.isin(np.arange(source_count), positions)))
    assert np.array_equal(positions[test_idx], np.flatnonzero(original_test & np.isin(np.arange(source_count), positions)))
    full_fit = np.flatnonzero(original_fit)
    original_folds = train.blocked_folds(len(full_fit), 4, seed + 1)
    assert np.array_equal(folds, original_folds[np.searchsorted(full_fit, positions[fit_idx])])


def test_cli_cleans_the_real_data_and_prep_accepts_every_level(tmp_path):
    output, report = tmp_path / "clean", tmp_path / "validation.json"
    result = subprocess.run([sys.executable, str(ROOT / "ml/prep.py"), "--input-dir", str(DATA / "processed_data"),
                             "--clean-output", str(output)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    cleaning = json.loads((output / "cleaning.json").read_text())
    assert [len(item["rejected_rows"]) for item in cleaning["files"]] == [0, 0, 0, 1]
    server = cleaning["files"][-1]
    assert server["source_row_count"] == 105826 and server["cleaned"]["row_count"] == 105825
    assert server["rejected_rows"][0]["csv_line"] == 18425
    validation = prep.prepare(output / "data", report)
    assert len(validation["files"]) == 4
    assert server["cleaned"] == validation["files"][-1]
