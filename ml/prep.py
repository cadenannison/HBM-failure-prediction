"""Clean then validate Calchas training tables, retaining source positions and identities.

    python ml/prep.py --input-dir sources/03-dataset/calchas-data/processed_data --clean-output build/clean-review
    python ml/prep.py --input-dir build/clean-review/data --report build/prep.json

SageMaker runs Clean then strict Prep over all four levels before any Train step.
File/schema errors or empty/no-failure cleaned tables stop the run. Row exclusions
are audited with their original positions; Train verifies both identities and
preserves the original split assignments. Standard library only; no AWS calls.
"""
import argparse
import csv
import hashlib
import io
import json
import math
from decimal import Decimal, InvalidOperation
from pathlib import Path

FILES = {level: f"data_for_{level}-level_prediction.csv" for level in ("row", "col", "bank", "server")}

# The label is last. These are the exact original training headers, not the
# lower-case names used by the hourly telemetry/Feature Store interface.
COLUMNS = {
    "row": (
        "Peak Power", "Aver Power", "Temp", "CE_Row", "CE_Col", "CE_Cell",
        "UER_Row", "UER_Col", "UER_Cell", "UEO_Row", "UEO_Col", "UEO_Cell",
        "All_Row", "All_Col", "All_Cell", "SID_0", "SID_1", "NumType",
        "CE_Row_cell_number", "UER_Row_cell_number", "UEO_Row_cell_number",
        "All_Row_cell_number", "label_row_p1h_l0",
    ),
    "col": (
        "Peak Power", "Aver Power", "Temp", "CE_Row", "CE_Col", "CE_Cell",
        "UER_Row", "UER_Col", "UER_Cell", "UEO_Row", "UEO_Col", "UEO_Cell",
        "All_Row", "All_Col", "All_Cell", "SID_0", "SID_1", "NumType",
        "CE_Col_cell_number", "UER_Col_cell_number", "UEO_Col_cell_number",
        "All_Col_cell_number", "label_col_p1h_l0",
    ),
    "bank": (
        "Peak Power", "Aver Power", "Temp", "CE_Row", "CE_Col", "CE_Cell",
        "UER_Row", "UER_Col", "UER_Cell", "UEO_Row", "UEO_Col", "UEO_Cell",
        "All_Row", "All_Col", "All_Cell", "SID_0", "SID_1", "label",
    ),
    "server": (
        "Temp", "Peak Power", "Aver Power", "CE_Name", "CE_Stack", "CE_SID",
        "CE_PcId", "CE_BankGroup", "CE_BankArray", "CE_Col", "CE_Row", "CE_Cell",
        "UER_Name", "UER_Stack", "UER_SID", "UER_PcId", "UER_BankGroup",
        "UER_BankArray", "UER_Col", "UER_Row", "UER_Cell", "UEO_Name", "UEO_Stack",
        "UEO_SID", "UEO_PcId", "UEO_BankGroup", "UEO_BankArray", "UEO_Col",
        "UEO_Row", "UEO_Cell", "All_Name", "All_Stack", "All_SID", "All_PcId",
        "All_BankGroup", "All_BankArray", "All_Col", "All_Row", "All_Cell", "label",
    ),
}
RATIO_FEATURES = {"Peak Power", "Aver Power", "Temp"}


def feature_error(name, value):
    """Numeric rules shared in behavior with hourly and on-demand inference."""
    if not math.isfinite(value):
        return f"{name} is not finite"
    if name in RATIO_FEATURES:
        if not 0 <= value <= 20:
            return f"{name} is outside 0-20"
    elif value < 0 or value != int(value):
        return f"{name} must be a whole number >= 0"
    return None


def row_error(row, level):
    """Return the first hard-rule violation; a training label is checked separately from features."""
    columns = COLUMNS[level]
    if len(row) != len(columns):
        return f"expected {len(columns)} fields, got {len(row)}"
    for column, raw in zip(columns[:-1], row[:-1]):
        try:
            value = float(raw)
        except ValueError:
            return f"{column} is not a number"
        reason = feature_error(column, value)
        if reason:
            return reason
    try:
        label = Decimal(row[-1])
    except InvalidOperation:
        return "label must be 0 or 1"
    if not label.is_finite() or label not in (0, 1):
        return "label must be 0 or 1"
    return None


def csv_rows(content, level):
    """Require a trustworthy schema and CSV structure before considering individual rows."""
    try:
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != list(COLUMNS[level]):
            raise ValueError(f"{level}: columns must match COLUMNS exactly, in order, with the label last")
        yield from reader
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError(f"{level}: invalid UTF-8 CSV: {exc}") from exc


def validate_bytes(content, level):
    """Check one complete file and return its reproducible identity, or raise ValueError."""
    columns = COLUMNS[level]
    row_count, failure_count = 0, 0
    for number, row in enumerate(csv_rows(content, level), start=2):
        reason = row_error(row, level)
        if reason:
            raise ValueError(f"{level} row {number}: {reason}")
        row_count += 1
        failure_count += int(Decimal(row[-1]))
    if not row_count:
        raise ValueError(f"{level}: table is empty")
    if not failure_count:
        raise ValueError(f"{level}: table must contain at least one failure")
    return {"level": level, "file_name": FILES[level], "row_count": row_count,
            "failure_count": failure_count, "columns": list(columns),
            "sha256": hashlib.sha256(content).hexdigest()}


def training_input(input_dir, level, report_path=None):
    """Read once, validate, and optionally match Prep; return those same bytes for pandas."""
    content = (Path(input_dir) / FILES[level]).read_bytes()
    identity = validate_bytes(content, level)
    if report_path:
        report = json.loads(Path(report_path).read_text(encoding="utf-8"))
        matches = [item for item in report["files"] if item["level"] == level]
        if matches != [identity]:
            raise ValueError(f"{level}: training input does not match the Prep report")
    return content, identity


def prepare(input_dir, report_path):
    """Validate every level before publishing a report; never drop, reorder or rewrite rows."""
    report = {"files": [training_input(input_dir, level)[1] for level in FILES]}
    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def clean_bytes(content, level):
    """Drop violating rows without changing retained values/order; report every source position."""
    kept, rejected, source_count = [], [], 0
    for position, row in enumerate(csv_rows(content, level)):
        source_count += 1
        reason = row_error(row, level)
        if reason:
            rejected.append({"source_row": position, "csv_line": position + 2,
                             "reason": reason, "values": row})
        else:
            kept.append(row)
    if rejected:
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(COLUMNS[level])
        writer.writerows(kept)
        cleaned = stream.getvalue().encode("utf-8")
    else:
        cleaned = content  # preserve byte identity too when no cleaning is needed
    identity = validate_bytes(cleaned, level)  # still fail if empty or no failures remain
    info = {"level": level, "file_name": FILES[level], "source_row_count": source_count,
            "source_sha256": hashlib.sha256(content).hexdigest(),
            "cleaned": identity, "rejected_rows": rejected}
    return cleaned, info


def clean_dataset(input_dir, output_dir):
    """Write a separate per-run snapshot, all rejection details, then its report last."""
    source, output = Path(input_dir).resolve(), Path(output_dir).resolve()
    if source == output or (output.exists() and any(output.iterdir())):
        raise ValueError("clean output must be a separate empty directory")
    artifacts = [(level, *clean_bytes((source / FILES[level]).read_bytes(), level)) for level in FILES]
    data_dir = output / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    for level, content, _ in artifacts:
        (data_dir / FILES[level]).write_bytes(content)
    report = {"files": [info for _, _, info in artifacts]}
    (output / "cleaning.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def cleaned_training_input(input_dir, level, cleaning_report, validation_report):
    """Reproduce the audited cleaning from the original input and verify both stage identities."""
    content, info = clean_bytes((Path(input_dir) / FILES[level]).read_bytes(), level)
    cleaning = json.loads(Path(cleaning_report).read_text(encoding="utf-8"))
    validation = json.loads(Path(validation_report).read_text(encoding="utf-8"))
    if [item for item in cleaning["files"] if item["level"] == level] != [info]:
        raise ValueError(f"{level}: source or cleaning does not match the Clean report")
    if [item for item in validation["files"] if item["level"] == level] != [info["cleaned"]]:
        raise ValueError(f"{level}: cleaned data does not match the Prep report")
    return content, info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--report")
    mode.add_argument("--clean-output")
    args = parser.parse_args()
    try:
        report = (clean_dataset(args.input_dir, args.clean_output) if args.clean_output
                  else prepare(args.input_dir, args.report))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"TRAINING DATA CONTRACT FAILED: {exc}\n")
    for item in report["files"]:
        identity = item.get("cleaned", item)
        removed = len(item.get("rejected_rows", []))
        print(f"{identity['level']}: {identity['row_count']} rows, {identity['failure_count']} failures, "
              f"{removed} rejected, SHA-256 {identity['sha256']}")


if __name__ == "__main__":
    main()
