"""PANIC fleet simulator: hourly HBM telemetry for a synthetic data center.

Each hour it emits one feature snapshot per active HBM row, column and bank.
  - Addresses (data center, server, stack, channel, bank, row/column) are real ones from the Calchas raw log.
  - Feature values are drawn from the HELD-OUT test rows of the Calchas tables, which the models never trained on.
  - The true outcome (did it fail in the next hour?) goes to a separate truth file that scoring never reads;
    monitoring uses it later to measure live precision and recall.
  - A small share of rows is deliberately corrupted so the data contract has something to catch.

Writes files laid out like the S3 bucket:
  <out>/landing/telemetry/level=<lv>/dt=<YYYY-MM-DD>/hour=<HH>/telemetry.csv
  <out>/simulation/truth/level=<lv>/dt=<YYYY-MM-DD>/hour=<HH>/truth.csv

    python sim/fleet_simulator.py --start 2026-12-01T00:00:00Z --hours 6 --out build/sim

--export-pool writes the replay pool instead (real addresses plus held-out healthy and failing feature rows, per
level), which the panic-sim-tick Lambda reads from s3://<bucket>/simulation/pool/ to run the same fleet in the cloud:
    python sim/fleet_simulator.py --export-pool build/pool
"""
import argparse
import csv
import os
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {"row": "data_for_row-level_prediction.csv", "col": "data_for_col-level_prediction.csv",
         "bank": "data_for_bank-level_prediction.csv"}


def dup_safe_split(X, holdout, seed):
    """Same split as ml/train.py (copied so this script needs only pandas and numpy).
    Only the held-out rows the models never trained on are replayed."""
    groups = pd.util.hash_pandas_object(X, index=False).values
    unique = np.unique(groups)
    rng = np.random.RandomState(seed)
    picked = rng.choice(unique, size=int(round(len(unique) * holdout)), replace=False)
    held = np.isin(groups, picked)
    return ~held, held

DATA = os.path.join(HERE, "..", "sources", "03-dataset", "calchas-data")
BANK_KEY = ["Datacenter", "Server", "Name", "Stack", "SID", "PcId", "BankGroup", "BankArray"]
LEVELS = ["row", "col", "bank"]


def fname(col):
    """Feature Store name for a Calchas column: lower case, spaces to underscores."""
    return col.strip().lower().replace(" ", "_")


def hexpart(v):
    return str(v).lower().replace("0x", "")


def addresses(events, level):
    """Real HBM addresses from the raw log, as (entity_id, server_id, datacenter)."""
    cols = BANK_KEY + (["Row"] if level == "row" else ["Col"] if level == "col" else [])
    out = []
    for r in events[cols].drop_duplicates().itertuples(index=False):
        r = dict(zip(cols, r))
        dc = r["Datacenter"].replace("Datacenter", "dc")
        server = f"{dc}:{r['Server']}"
        eid = (f"{server}:{r['Name']}:s{hexpart(r['Stack'])}:sid{hexpart(r['SID'])}:pc{hexpart(r['PcId'])}"
               f":bg{hexpart(r['BankGroup'])}:ba{hexpart(r['BankArray'])}")
        if level == "row":
            eid += f":r{hexpart(r['Row'])}"
        elif level == "col":
            eid += f":c{hexpart(r['Col'])}"
        out.append((eid, server, dc))
    return out


def fmt(v):
    """CSV value: whole numbers without a decimal point, everything else to 6 places."""
    return int(v) if float(v).is_integer() else round(float(v), 6)


def load_level(level, events):
    """Feature names, held-out healthy rows, held-out failing rows and real addresses for one level."""
    table = pd.read_csv(os.path.join(DATA, "processed_data", FILES[level]))
    source_cols = list(table.columns[:-1])
    features = [fname(c) for c in source_cols]
    X = table[source_cols].astype(float)
    y = table[table.columns[-1]].astype(int).values
    _, held = dup_safe_split(X, 0.3, 0)
    return features, X[held & (y == 0)].values, X[held & (y == 1)].values, addresses(events, level)


def export_pool(out):
    """Write <out>/<level>/addresses.csv, healthy.csv and failing.csv for the cloud tick."""
    events = pd.read_csv(os.path.join(DATA, "raw_data", "dataset(opensource).csv"))
    for level in LEVELS:
        features, healthy, failing, pool = load_level(level, events)
        folder = os.path.join(out, level)
        os.makedirs(folder, exist_ok=True)
        for name, header, rows in (("addresses.csv", ["entity_id", "server_id", "datacenter"], pool),
                                   ("healthy.csv", features, ([fmt(v) for v in r] for r in healthy)),
                                   ("failing.csv", features, ([fmt(v) for v in r] for r in failing))):
            with open(os.path.join(folder, name), "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(header)
                w.writerows(rows)
        print(f"{level:4s}: {len(pool)} addresses, {len(healthy)} healthy and {len(failing)} failing held-out rows")
    print(f"Wrote the replay pool to {out}")


def corrupt(row, features, rng):
    """Break one value the way real telemetry breaks."""
    kind = rng.randint(4)
    if kind == 0:
        row["entity_id"] = ""
    elif kind == 1:
        row[features[3]] = -1 * abs(float(row[features[3]]) + 1)  # negative error count
    elif kind == 2:
        row["temp"] = "NaN"
    else:
        row["event_time"] = "yesterday"
    return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--start", default="2026-12-01T00:00:00Z")
    p.add_argument("--hours", type=int, default=6)
    p.add_argument("--rows-per-hour", type=int, default=150, help="snapshots per level per hour")
    p.add_argument("--failures-per-hour", type=float, default=1.0, help="average real failures per level per hour")
    p.add_argument("--bad-share", type=float, default=0.01, help="share of rows corrupted for the data contract")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--out", default=os.path.join("build", "sim"))
    p.add_argument("--export-pool", metavar="DIR", help="write the replay pool for the cloud tick and stop")
    a = p.parse_args()
    if a.export_pool:
        return export_pool(a.export_pool)

    rng = np.random.RandomState(a.seed)
    events = pd.read_csv(os.path.join(DATA, "raw_data", "dataset(opensource).csv"))
    start = datetime.strptime(a.start, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)

    for level in LEVELS:
        features, healthy, failing, pool = load_level(level, events)
        total = {"rows": 0, "failures": 0, "corrupted": 0}
        per_hour = min(a.rows_per_hour, len(pool))  # only 75 real banks exist

        for h in range(a.hours):
            t = start + timedelta(hours=h)
            stamp = t.strftime("%Y-%m-%dT%H:%M:%SZ")
            part = f"level={level}/dt={t:%Y-%m-%d}/hour={t:%H}"
            n_fail = min(rng.poisson(a.failures_per_hour), per_hour)
            picks = rng.choice(len(pool), size=per_hour, replace=False)
            values = np.vstack([failing[rng.randint(len(failing), size=n_fail)],
                                healthy[rng.randint(len(healthy), size=per_hour - n_fail)]])
            labels = [1] * n_fail + [0] * (per_hour - n_fail)
            order = rng.permutation(per_hour)

            tel_rows, truth_rows = [], []
            for i in order:
                eid, server, dc = pool[picks[i]]
                row = {"entity_id": eid, "event_time": stamp, "server_id": server, "datacenter": dc}
                row.update({f: fmt(v) for f, v in zip(features, values[i])})
                if rng.rand() < a.bad_share:
                    row = corrupt(row, features, rng)
                    total["corrupted"] += 1
                tel_rows.append(row)
                truth_rows.append({"entity_id": eid, "event_time": stamp, "failed_next_hour": labels[i]})

            for sub, rows, cols in (("landing/telemetry", tel_rows, ["entity_id", "event_time", "server_id", "datacenter"] + features),
                                    ("simulation/truth", truth_rows, ["entity_id", "event_time", "failed_next_hour"])):
                folder = os.path.join(a.out, *sub.split("/"), *part.split("/"))
                os.makedirs(folder, exist_ok=True)
                name = "telemetry.csv" if sub.startswith("landing") else "truth.csv"
                with open(os.path.join(folder, name), "w", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=cols)
                    w.writeheader()
                    w.writerows(rows)
            total["rows"] += per_hour
            total["failures"] += n_fail
        print(f"{level:4s}: {a.hours} hours, {total['rows']} snapshots, {total['failures']} real failures, "
              f"{total['corrupted']} corrupted on purpose ({len(pool)} real addresses)")
    print(f"Wrote {a.out}/landing/telemetry and {a.out}/simulation/truth, starting {a.start}")


if __name__ == "__main__":
    main()
