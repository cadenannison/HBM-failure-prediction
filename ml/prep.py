"""PANIC data preparation step: check one level's Calchas table before training uses it.

Runs as a SageMaker Processing job before Train{Level}, or locally:
    python ml/prep.py --level bank --input-dir <folder with the CSVs> --out-dir build/prep --report-dir build/prep

Checks that the columns are the expected ones in the expected order (ml/train.py takes the last column as the label
and the endpoint takes features in training order), that every feature value is a number, that every label is 0 or 1
and that there is at least one failure. Any violation fails the step. A table that passes is copied byte for byte to
the output Train reads, and prep.json records its row count, failure count, columns and SHA-256.

The job runs in the XGBoost 1.7-1 image, so this file stays compatible with Python 3.8.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys

import numpy as np
import pandas as pd

FILES = {level: f"data_for_{level}-level_prediction.csv" for level in ("row", "col", "bank", "server")}

_POWER = ["Peak Power", "Aver Power", "Temp"]
_COUNTS = [f"{kind}_{unit}" for kind in ("CE", "UER", "UEO", "All") for unit in ("Row", "Col", "Cell")]
_SERVER_UNITS = ("Name", "Stack", "SID", "PcId", "BankGroup", "BankArray", "Col", "Row", "Cell")


def _cell_numbers(unit):
    return [f"{kind}_{unit}_cell_number" for kind in ("CE", "UER", "UEO", "All")]


COLUMNS = {
    "row": _POWER + _COUNTS + ["SID_0", "SID_1", "NumType"] + _cell_numbers("Row") + ["label_row_p1h_l0"],
    "col": _POWER + _COUNTS + ["SID_0", "SID_1", "NumType"] + _cell_numbers("Col") + ["label_col_p1h_l0"],
    "bank": _POWER + _COUNTS + ["SID_0", "SID_1", "label"],
    "server": ["Temp", "Peak Power", "Aver Power"]
    + [f"{kind}_{unit}" for kind in ("CE", "UER", "UEO", "All") for unit in _SERVER_UNITS] + ["label"],
}

MESSAGE_FILE = "/opt/ml/output/message"  # SageMaker shows this as the failed job's exit message


def problems(data, level):
    """Every reason this table must not be trained on; an empty list means it passes."""
    expected = COLUMNS[level]
    found = list(data.columns)
    if found != expected:
        missing = [c for c in expected if c not in found]
        extra = [c for c in found if c not in expected]
        if missing or extra:
            return [f"wrong columns: missing {missing}, unexpected {extra}"]
        return [f"columns are out of order: expected {expected}"]
    if data.empty:
        return ["the table has no rows"]

    out = []
    label = expected[-1]
    for column in expected[:-1]:
        values = pd.to_numeric(data[column], errors="coerce")
        bad = ~np.isfinite(values.to_numpy(dtype=float))
        if bad.any():
            first = int(np.argmax(bad))
            out.append(f"feature {column!r} is not numeric in {int(bad.sum())} row(s), "
                       f"first at data row {first + 1}: {data[column].iloc[first]!r}")
    labels = pd.to_numeric(data[label], errors="coerce")
    bad = ~labels.isin([0, 1])
    if bad.any():
        first = int(np.argmax(bad.to_numpy()))
        out.append(f"label {label!r} is not 0 or 1 in {int(bad.sum())} row(s), "
                   f"first at data row {first + 1}: {data[label].iloc[first]!r}")
    elif not (labels == 1).any():
        out.append(f"no failures: label {label!r} is 0 in every row")
    return out


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fail(message):
    if os.path.isdir(os.path.dirname(MESSAGE_FILE)):
        with open(MESSAGE_FILE, "w") as f:
            f.write(message[:1024])
    sys.exit(message)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--level", choices=sorted(FILES), required=True)
    p.add_argument("--input-dir", default="/opt/ml/processing/input/data")
    p.add_argument("--out-dir", default="/opt/ml/processing/train")
    p.add_argument("--report-dir", default="/opt/ml/processing/report")
    a = p.parse_args()

    name = FILES[a.level]
    source = os.path.join(a.input_dir, name)
    try:
        data = pd.read_csv(source)
    except (OSError, ValueError) as e:  # missing file, empty file, not a CSV
        fail(f"Prep {a.level}: cannot read {name}: {e}")
    found = problems(data, a.level)
    if found:
        fail(f"Prep {a.level}: {name} failed the data checks: " + "; ".join(found))

    report = {"level": a.level, "file": name, "rows": int(len(data)),
              "failures": int((pd.to_numeric(data[COLUMNS[a.level][-1]]) == 1).sum()),
              "columns": list(data.columns), "sha256": sha256(source)}
    for folder in (a.out_dir, a.report_dir):
        os.makedirs(folder, exist_ok=True)
    shutil.copyfile(source, os.path.join(a.out_dir, name))
    with open(os.path.join(a.report_dir, "prep.json"), "w") as f:
        json.dump(report, f, indent=2)
    print(json.dumps({k: report[k] for k in ("level", "rows", "failures", "sha256")}))


if __name__ == "__main__":
    main()
