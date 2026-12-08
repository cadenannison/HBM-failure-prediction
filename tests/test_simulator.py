"""The local fleet simulator and the replay pool the cloud tick uses."""
import hashlib
import pathlib
import subprocess
import sys

import numpy as np
import pandas as pd

from conftest import DATA, ROOT, load, read_csv

PER_HOUR = {"row": 150, "col": 150, "bank": 75}  # only 75 real banks exist


def simulate(out, hours=2):
    subprocess.run([sys.executable, str(ROOT / "sim" / "fleet_simulator.py"), "--start", "2026-12-01T00:00:00Z",
                    "--hours", str(hours), "--out", str(out)], check=True, capture_output=True)


def fingerprint(folder):
    return {p.relative_to(folder).as_posix(): hashlib.md5(p.read_bytes()).hexdigest()
            for p in sorted(pathlib.Path(folder).rglob("*.csv"))}


def test_the_same_parts_report_every_hour_with_a_truth_label(tmp_path):
    simulate(tmp_path)
    for level, n in PER_HOUR.items():
        reporters = []
        for hour in ("00", "01"):
            part = f"level={level}/dt=2026-12-01/hour={hour}"
            telemetry = read_csv(tmp_path / "landing" / "telemetry" / part / "telemetry.csv")
            truth = read_csv(tmp_path / "simulation" / "truth" / part / "truth.csv")
            assert len(telemetry) == len(truth) == n
            assert {t["failed_next_hour"] for t in truth} <= {"0", "1"}
            reporters.append({t["entity_id"] for t in truth})
        assert reporters[0] == reporters[1]  # a fixed fleet, not a new random sample every hour


def test_same_seed_gives_the_same_fleet(tmp_path):
    simulate(tmp_path / "a")
    simulate(tmp_path / "b")
    assert fingerprint(tmp_path / "a") == fingerprint(tmp_path / "b")


def test_simulator_holds_out_exactly_what_training_holds_out():
    sim = load("sim/fleet_simulator.py", "fleet_simulator_split")
    sys.path.insert(0, str(ROOT / "ml"))
    from train import episode_safe_split
    for n in (62930, 105826):
        assert (sim.episode_safe_split(n, 0.3, 0)[1] == episode_safe_split(n, 0.3, 0)[1]).all()


def test_replay_pool_is_exactly_the_held_out_stretches(pool):
    """The fleet must only replay stretches the models never trained on, in file order (component histories)."""
    sim = load("sim/fleet_simulator.py", "fleet_simulator_leak")
    for level, n_addresses in (("row", 5715), ("col", 232), ("bank", 75)):
        table = pd.read_csv(DATA / "processed_data" / sim.FILES[level])
        held = sim.episode_safe_split(len(table), 0.3, 0)[1]
        expected = np.round(table[held].astype(float).values, 6)
        sequence = read_csv(pool / level / "sequence.csv")
        replay = np.array([[float(v) for v in r.values()] for r in sequence])
        assert replay.shape == expected.shape and np.allclose(replay, expected, atol=1e-6)
        assert replay[:, -1].sum() > 0
        assert len(read_csv(pool / level / "addresses.csv")) == n_addresses


def test_replayed_parts_change_smoothly_hour_to_hour(tmp_path):
    """Neighbouring sequence rows are the same component an hour apart, so a part's readings drift, not jump."""
    simulate(tmp_path, hours=6)
    temps = {}
    for h in range(6):
        for r in read_csv(tmp_path / "landing" / "telemetry" / f"level=row/dt=2026-12-01/hour={h:02d}" / "telemetry.csv"):
            if r["entity_id"] and r["temp"] not in ("", "NaN"):
                temps.setdefault(r["entity_id"], []).append(float(r["temp"]))
    steps = [abs(b - a) for t in temps.values() for a, b in zip(t, t[1:])]
    shuffled = np.random.RandomState(0).permutation([t[0] for t in temps.values()])
    random_steps = [abs(b - a) for a, b in zip(shuffled, shuffled[1:])]
    assert np.median(steps) < 0.5 * np.median(random_steps)
