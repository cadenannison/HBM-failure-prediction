"""PANIC fleet simulator: hourly HBM telemetry for a synthetic data center, run locally.

Two jobs:
  --export-pool DIR   Build the replay pool the panic-sim-tick Lambda reads from s3://<bucket>/simulation/pool/:
                        <level>/addresses.csv  real HBM addresses from the Calchas raw log
                        <level>/sequence.csv   the stretches of the Calchas table the v4 models never trained on
                                               (episode-safe split, seed 0, same as ml/train.py), in file order,
                                               with the true label as the last column
  --start/--hours     Write simulated hours to a local folder laid out like the S3 bucket, using the Lambda's own
                      make_hour (lambdas/sim_tick/app.py), so local and cloud fleets are identical:
                        <out>/landing/telemetry/level=<lv>/dt=<YYYY-MM-DD>/hour=<HH>/telemetry.csv
                        <out>/simulation/truth/level=<lv>/dt=<YYYY-MM-DD>/hour=<HH>/truth.csv

Why a sequence: rows in the Calchas tables are ordered by component and hour, so walking the held-out stretches one
row per hour replays real component histories, error build-up before a failure included.

    python sim/fleet_simulator.py --export-pool build/pool
    python sim/fleet_simulator.py --start 2026-12-01T00:00:00Z --hours 6 --out build/sim
"""
import argparse
import csv
import importlib.util
import os
import tempfile
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "sources", "03-dataset", "calchas-data")
FILES = {"row": "data_for_row-level_prediction.csv", "col": "data_for_col-level_prediction.csv",
         "bank": "data_for_bank-level_prediction.csv"}
BANK_KEY = ["Datacenter", "Server", "Name", "Stack", "SID", "PcId", "BankGroup", "BankArray"]
LEVELS = ["row", "col", "bank"]


def episode_safe_split(n, holdout, seed, blocks=50):
    """Same split as ml/train.py (copied so this script needs only pandas and numpy; a test checks they agree)."""
    chunks = np.array_split(np.arange(n), blocks)
    rng = np.random.RandomState(seed)
    held = np.zeros(n, dtype=bool)
    for i in rng.choice(blocks, size=int(round(blocks * holdout)), replace=False):
        held[chunks[i]] = True
    return ~held, held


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


def export_pool(out):
    """Write <out>/<level>/addresses.csv and sequence.csv for the cloud tick."""
    events = pd.read_csv(os.path.join(DATA, "raw_data", "dataset(opensource).csv"))
    for level in LEVELS:
        table = pd.read_csv(os.path.join(DATA, "processed_data", FILES[level]))
        source_cols = list(table.columns[:-1])
        _, held = episode_safe_split(len(table), 0.3, 0)
        sequence = table[held]
        real = addresses(events, level)
        folder = os.path.join(out, level)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "addresses.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["entity_id", "server_id", "datacenter"])
            w.writerows(real)
        with open(os.path.join(folder, "sequence.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow([fname(c) for c in source_cols] + ["failed_next_hour"])
            for values, label in zip(sequence[source_cols].values, sequence[table.columns[-1]].astype(int).values):
                w.writerow([fmt(v) for v in values] + [int(label)])
        n_fail = int(sequence[table.columns[-1]].sum())
        print(f"{level:4s}: {len(real)} addresses; held-out sequence of {len(sequence)} hours with {n_fail} "
              f"failing hours (1 per {(len(sequence) - n_fail) / max(n_fail, 1):.0f} healthy)")
    print(f"Wrote the replay pool to {out}")


def tick_module():
    """The cloud tick's code, imported from lambdas/sim_tick/app.py."""
    path = os.path.join(HERE, "..", "lambdas", "sim_tick", "app.py")
    spec = importlib.util.spec_from_file_location("sim_tick_app", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--start", default="2026-12-01T00:00:00Z")
    p.add_argument("--hours", type=int, default=6)
    p.add_argument("--rows-per-hour", type=int, default=150, help="addresses reporting per level (75 banks exist)")
    p.add_argument("--bad-share", type=float, default=0.01, help="share of rows corrupted for the data contract")
    p.add_argument("--seed", default="panic-fleet")
    p.add_argument("--out", default=os.path.join("build", "sim"))
    p.add_argument("--export-pool", metavar="DIR", help="write the replay pool for the cloud tick and stop")
    a = p.parse_args()
    if a.export_pool:
        return export_pool(a.export_pool)

    os.environ.update(ROWS_PER_HOUR=str(a.rows_per_hour), BAD_SHARE=str(a.bad_share), SEED=str(a.seed))
    tick = tick_module()
    start = datetime.strptime(a.start, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory() as tmp:
        export_pool(tmp)
        pools = {}
        for lv in LEVELS:
            pools[lv] = tick.load_pool(lambda path: open(os.path.join(tmp, path), encoding="utf-8").read(), lv)
    for level in LEVELS:
        total = {"rows": 0, "failures": 0, "corrupted": 0}
        for h in range(a.hours):
            telemetry, truth, stats = tick.make_hour(pools[level], level, start + timedelta(hours=h))
            for sub, name, rows, cols in (("landing/telemetry", "telemetry.csv", telemetry,
                                           tick.ID_COLUMNS + pools[level]["features"]),
                                          ("simulation/truth", "truth.csv", truth, tick.TRUTH_COLUMNS)):
                folder = os.path.join(a.out, *sub.split("/"), *stats["part"].strip("/").split("/"))
                os.makedirs(folder, exist_ok=True)
                with open(os.path.join(folder, name), "wb") as f:
                    f.write(tick.to_csv(rows, cols))
            for k in total:
                total[k] += stats[k]
        print(f"{level:4s}: {a.hours} hours, {total['rows']} snapshots, {total['failures']} failing, "
              f"{total['corrupted']} corrupted on purpose")
    print(f"Wrote {a.out}/landing/telemetry and {a.out}/simulation/truth, starting {a.start}")


if __name__ == "__main__":
    main()
