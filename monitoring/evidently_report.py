"""PANIC daily drift report with Evidently (the Lab 6 pattern).

The hourly panic-monitor Lambda already computes PSI on three features and drives the panic-drift alarm. This job is
the deeper daily look: every model feature, compared with Evidently, with an HTML report a person can open.

  Reference  the held-out stretches the v4 models were tested on: s3://<bucket>/simulation/pool/<level>/sequence.csv
  Current    every row the data contract accepted in the last --hours hours:
             s3://<bucket>/features/level=<level>/dt=<day>/hour=<hh>/validated.csv
  Test       PSI per feature, drift when PSI > 0.25: the same test and threshold as the hourly alarm. PSI is a
             statistic that RISES with drift (unlike KS, a p-value that falls with it; see the Lab 6 note), so one
             comparison direction is right for every feature here.
  Writes     s3://<bucket>/monitoring/evidently/dt=<day>/<level>-report.html   the Evidently report
             s3://<bucket>/monitoring/evidently/dt=<day>/summary.json          drifted features and worst PSI per level
             CloudWatch PANIC/Evidently: DriftedShare and WorstPSI per Level (the dashboard shows them)

Runs every morning as a SageMaker Processing job (ml.t3.medium, about 2 minutes) started by EventBridge Scheduler;
see infra/terraform/modules/monitoring. Evidently is pinned (0.7.21): its API changed at 0.7.

Local run on simulated data (pip install evidently==0.7.21 "pandas<3"):
    python sim/fleet_simulator.py --export-pool build/pool
    python sim/fleet_simulator.py --start 2026-12-01T00:00:00Z --hours 6 --out build/sim
    python glue/validate_and_ingest.py --local-root build/sim
    python monitoring/evidently_report.py --local-root build/sim --reference-root build/pool --now 2026-12-01T06:00:00Z
Drift check (the end-to-end test, by hand): set TEMP_SHIFT=1.3 for the second command; temp must be listed as drifted.
"""
import argparse
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone

LEVELS = ["row", "col", "bank"]
NOT_FEATURES = {"entity_id", "event_time", "server_id", "datacenter", "failed_next_hour"}
PSI_THRESHOLD = 0.25
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--bucket", default=os.environ.get("BUCKET", "panic-dev-data-701145280839"))
    p.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    p.add_argument("--hours", type=int, default=24)
    p.add_argument("--now", default=None, help="end of the window, e.g. 2026-12-02T06:00:00Z (default: this hour)")
    p.add_argument("--levels", default=",".join(LEVELS))
    p.add_argument("--local-root", default="", help="read features from this folder and write reports there")
    p.add_argument("--reference-root", default="", help="local replay pool (sim/fleet_simulator.py --export-pool)")
    return p.parse_args(argv)


def window(now, hours):
    """(day, hour) folder names for the `hours` whole hours before `now`, oldest first."""
    end = now.replace(minute=0, second=0, microsecond=0)
    return [((end - timedelta(hours=k)).strftime("%Y-%m-%d"), (end - timedelta(hours=k)).strftime("%H"))
            for k in range(hours, 0, -1)]


def feature_columns(reference_columns, current_columns):
    """Model features present on both sides, in reference order (ids, time and the label left out)."""
    current = set(current_columns)
    return [c for c in reference_columns if c in current and c not in NOT_FEATURES]


def summarize(psi_by_feature, threshold=PSI_THRESHOLD, rows=None):
    """Turn per-feature PSI into the summary the dashboard and people read."""
    drifted = sorted((f for f, v in psi_by_feature.items() if v > threshold), key=lambda f: -psi_by_feature[f])
    worst = max(psi_by_feature, key=psi_by_feature.get) if psi_by_feature else None
    return {"features": len(psi_by_feature), "drifted": drifted,
            "drifted_share": round(len(drifted) / len(psi_by_feature), 3) if psi_by_feature else 0.0,
            "worst_feature": worst, "worst_psi": round(psi_by_feature[worst], 4) if worst else 0.0,
            "threshold": threshold, "rows": rows or {},
            "psi": {f: round(v, 4) for f, v in sorted(psi_by_feature.items())}}


def psi_from_snapshot(result):
    """Per-feature PSI out of an Evidently snapshot dict (ValueDrift metrics carry the column and the value)."""
    out = {}
    for m in result.get("metrics", []):
        config = m.get("config", {})
        if str(config.get("type", "")).endswith("ValueDrift") and isinstance(m.get("value"), (int, float)):
            out[config["column"]] = float(m["value"])
    return out


def evidently_report(reference, current, columns):
    """Run the Evidently data-drift preset with PSI. Returns (html string, per-feature PSI)."""
    import tempfile
    import warnings

    warnings.filterwarnings("ignore")
    from evidently import DataDefinition, Dataset, Report
    from evidently.presets import DataDriftPreset

    definition = DataDefinition(numerical_columns=columns)
    snapshot = Report([DataDriftPreset(columns=columns, num_method="psi", num_threshold=PSI_THRESHOLD)]).run(
        current_data=Dataset.from_pandas(current[columns].astype(float), data_definition=definition),
        reference_data=Dataset.from_pandas(reference[columns].astype(float), data_definition=definition))
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "report.html")
        snapshot.save_html(path)
        with open(path, encoding="utf-8") as f:
            html = f.read()
    return html, psi_from_snapshot(snapshot.dict())


class Store:
    """Reads and writes either S3 (the processing job) or a local folder (laptop runs)."""

    def __init__(self, args):
        self.args, self.local = args, args.local_root
        if not self.local:
            import boto3
            self.s3 = boto3.client("s3", region_name=args.region)
            self.cloudwatch = boto3.client("cloudwatch", region_name=args.region)

    def read_csv(self, key, local_root=None):
        import pandas as pd
        if self.local or local_root:
            path = os.path.join(local_root or self.local, *key.split("/"))
            return pd.read_csv(path) if os.path.exists(path) else None
        try:
            body = self.s3.get_object(Bucket=self.args.bucket, Key=key)["Body"].read()
        except self.s3.exceptions.NoSuchKey:
            return None
        return pd.read_csv(io.BytesIO(body))

    def write(self, key, text, content_type):
        if self.local:
            path = os.path.join(self.local, *key.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return path
        self.s3.put_object(Bucket=self.args.bucket, Key=key, Body=text.encode("utf-8"), ContentType=content_type)
        return f"s3://{self.args.bucket}/{key}"

    def metrics(self, level, summary, when):
        if self.local:
            return
        self.cloudwatch.put_metric_data(Namespace="PANIC/Evidently", MetricData=[
            {"MetricName": name, "Dimensions": [{"Name": "Level", "Value": level}], "Timestamp": when, "Value": value}
            for name, value in (("DriftedShare", summary["drifted_share"]), ("WorstPSI", summary["worst_psi"]))])


def run(args):
    import pandas as pd

    now = (datetime.strptime(args.now, TIME_FORMAT).replace(tzinfo=timezone.utc) if args.now
           else datetime.now(timezone.utc))
    hours = window(now, args.hours)
    day = now.strftime("%Y-%m-%d")
    store, report = Store(args), {"window": {"from": f"{hours[0][0]}T{hours[0][1]}:00:00Z", "hours": args.hours,
                                             "to": now.strftime(TIME_FORMAT)}, "levels": {}}
    for level in args.levels.split(","):
        reference = store.read_csv(f"{level}/sequence.csv", args.reference_root) if args.reference_root else \
            store.read_csv(f"simulation/pool/{level}/sequence.csv")
        parts = [store.read_csv(f"features/level={level}/dt={d}/hour={h}/validated.csv") for d, h in hours]
        parts = [p for p in parts if p is not None and len(p)]
        if reference is None or not parts:
            report["levels"][level] = {"status": "no data", "hours_found": len(parts)}
            print(f"{level}: no data (reference {'found' if reference is not None else 'missing'}, "
                  f"{len(parts)} hours of features)", flush=True)
            continue
        current = pd.concat(parts, ignore_index=True)
        columns = feature_columns(list(reference.columns), list(current.columns))
        html, psi = evidently_report(reference, current, columns)
        summary = summarize(psi, rows={"reference": int(len(reference)), "current": int(len(current))})
        summary.update(status="ok", hours_found=len(parts),
                       report=store.write(f"monitoring/evidently/dt={day}/{level}-report.html", html, "text/html"))
        store.metrics(level, summary, now)
        report["levels"][level] = summary
        print(f"{level}: {len(current)} rows from {len(parts)} hours vs {len(reference)} reference rows; "
              f"{len(summary['drifted'])}/{summary['features']} features drifted (PSI > {PSI_THRESHOLD}); "
              f"worst {summary['worst_feature']} PSI {summary['worst_psi']}", flush=True)
    where = store.write(f"monitoring/evidently/dt={day}/summary.json", json.dumps(report, indent=2), "application/json")
    print(f"Wrote {where}", flush=True)
    return report


if __name__ == "__main__":
    run(parse_args(sys.argv[1:]))
