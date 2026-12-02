"""The local fleet simulator and the replay pool the cloud tick uses."""
import hashlib
import pathlib
import subprocess
import sys

import pandas as pd

from conftest import DATA, ROOT, load, read_csv

PER_HOUR = {"row": 150, "col": 150, "bank": 75}  # only 75 real banks exist


def simulate(out, hours=2):
    subprocess.run([sys.executable, str(ROOT / "sim" / "fleet_simulator.py"), "--start", "2026-12-01T00:00:00Z",
                    "--hours", str(hours), "--out", str(out)], check=True, capture_output=True)


def fingerprint(folder):
    return {p.relative_to(folder).as_posix(): hashlib.md5(p.read_bytes()).hexdigest()
            for p in sorted(pathlib.Path(folder).rglob("*.csv"))}


def test_every_part_reports_once_per_hour_with_a_truth_label(tmp_path):
    simulate(tmp_path)
    for level, n in PER_HOUR.items():
        for hour in ("00", "01"):
            part = f"level={level}/dt=2026-12-01/hour={hour}"
            telemetry = read_csv(tmp_path / "landing" / "telemetry" / part / "telemetry.csv")
            truth = read_csv(tmp_path / "simulation" / "truth" / part / "truth.csv")
            assert len(telemetry) == len(truth) == n
            ids = [r["entity_id"] for r in telemetry if r["entity_id"]]
            assert len(ids) == len(set(ids))
            assert {t["failed_next_hour"] for t in truth} <= {"0", "1"}


def test_same_seed_gives_the_same_fleet(tmp_path):
    simulate(tmp_path / "a")
    simulate(tmp_path / "b")
    assert fingerprint(tmp_path / "a") == fingerprint(tmp_path / "b")


def test_replay_pool_never_contains_a_training_row(pool):
    """The simulated fleet must only replay held-out rows, or the live numbers would be inflated by leakage."""
    sim = load("sim/fleet_simulator.py", "fleet_simulator_leak")
    for level, n_addresses in (("row", 5715), ("col", 232), ("bank", 75)):
        table = pd.read_csv(DATA / "processed_data" / sim.FILES[level])
        X = table[list(table.columns[:-1])].astype(float)
        held = sim.dup_safe_split(X, 0.3, 0)[1]
        train = {tuple(round(v, 6) for v in row) for row in X[~held].values}
        replay = [tuple(round(float(v), 6) for v in r.values())
                  for name in ("healthy.csv", "failing.csv") for r in read_csv(pool / level / name)]
        assert replay and not any(r in train for r in replay)
        assert len(read_csv(pool / level / "addresses.csv")) == n_addresses
        assert read_csv(pool / level / "failing.csv")
