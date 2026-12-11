"""The Prep step (ml/prep.py): a good table passes through unchanged, a bad one fails with a reason."""
import hashlib
import json
import subprocess
import sys

import pytest

from conftest import DATA, ROOT, load

prep = load("ml/prep.py", "panic_prep")
HEADER = prep.COLUMNS["bank"]


def table(rows=4, failures=1):
    """A small bank table as text cells: the header, then rows of ones with the label last."""
    return [list(HEADER)] + [["1"] * (len(HEADER) - 1) + ["1" if i < failures else "0"] for i in range(rows)]


def run(tmp_path, cells):
    (tmp_path / prep.FILES["bank"]).write_text("".join(",".join(r) + "\n" for r in cells), encoding="utf-8")
    return subprocess.run([sys.executable, str(ROOT / "ml" / "prep.py"), "--level", "bank", "--input-dir", str(tmp_path),
                           "--out-dir", str(tmp_path / "train"), "--report-dir", str(tmp_path / "report")],
                          capture_output=True, text=True)


def assert_fails(tmp_path, cells, message):
    result = run(tmp_path, cells)
    assert result.returncode != 0
    assert message in result.stderr and "Prep bank" in result.stderr
    assert not (tmp_path / "train").exists() and not (tmp_path / "report").exists()  # nothing for Train to read


def test_a_good_table_is_copied_unchanged_and_described(tmp_path):
    result = run(tmp_path, table(rows=5, failures=2))
    assert result.returncode == 0, result.stderr
    source = (tmp_path / prep.FILES["bank"]).read_bytes()
    assert (tmp_path / "train" / prep.FILES["bank"]).read_bytes() == source
    report = json.loads((tmp_path / "report" / "prep.json").read_text())
    assert report["rows"] == 5 and report["failures"] == 2 and report["columns"] == HEADER
    assert report["sha256"] == hashlib.sha256(source).hexdigest()


def test_a_missing_column_fails(tmp_path):
    drop = HEADER.index("Temp")
    assert_fails(tmp_path, [r[:drop] + r[drop + 1:] for r in table()], "missing ['Temp']")


def test_swapped_columns_fail(tmp_path):
    cells = table()
    cells[0][0], cells[0][1] = cells[0][1], cells[0][0]
    assert_fails(tmp_path, cells, "out of order")


@pytest.mark.parametrize("value", ["hot", "", "inf"])
def test_a_non_numeric_feature_fails(tmp_path, value):
    cells = table()
    cells[2][HEADER.index("Temp")] = value
    assert_fails(tmp_path, cells, "feature 'Temp' is not numeric in 1 row(s), first at data row 2")


@pytest.mark.parametrize("value", ["2", "0.5", "", "yes"])
def test_a_bad_label_fails(tmp_path, value):
    cells = table()
    cells[3][-1] = value
    assert_fails(tmp_path, cells, "label 'label' is not 0 or 1 in 1 row(s), first at data row 3")


def test_a_table_with_no_failures_fails(tmp_path):
    assert_fails(tmp_path, table(failures=0), "no failures")


def test_a_table_with_no_rows_fails(tmp_path):
    assert_fails(tmp_path, table(rows=0), "no rows")


@pytest.mark.parametrize("level", sorted(prep.FILES))
def test_the_committed_calchas_tables_pass(level):
    import pandas as pd

    assert prep.FILES[level] == load("ml/train.py", "panic_train_for_prep").FILES[level]
    assert prep.problems(pd.read_csv(DATA / "processed_data" / prep.FILES[level]), level) == []


def test_every_script_that_uploads_the_pipeline_code_uploads_prep():
    for path in ("infra/train.ps1", "infra/ci/train.yml", "infra/iam/github-deploy-policy.json"):
        assert "artifacts/code/prep.py" in (ROOT / path).read_text(encoding="utf-8"), path
