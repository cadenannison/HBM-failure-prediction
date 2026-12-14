"""ml/leak_audit.py catches the leak that inflated v3, and passes the split v4 trains with (synthetic data, fast)."""
import numpy as np

from conftest import load

audit = load("ml/leak_audit.py", "panic_leak_audit")


def fleet(n=5000, blocks=50, every=3, length=6, offset=40):
    """A file of n rows in the shape of the Calchas tables: failure episodes are runs of consecutive rows.
    Episodes sit inside the stretches episode_safe_split cuts the file into (n / blocks rows each)."""
    y = np.zeros(n, dtype=int)
    size = n // blocks
    for b in range(0, blocks, every):
        start = b * size + offset
        y[start:start + length] = 1
    return y


def test_episodes_are_runs_of_failing_rows():
    y = np.array([0, 1, 1, 0, 0, 1, 0, 1, 1, 1])
    assert audit.episodes(y) == [(1, 3), (5, 6), (7, 10)]


def test_a_random_split_like_v3s_is_caught():
    y = fleet()
    rng = np.random.RandomState(0)
    test = rng.rand(len(y)) < 0.3
    s = audit.split_checks(y, ~test, test)
    assert s["cut"] > 0 and s["near"] > 0     # hours of the same failure on both sides: FAIL in the report


def test_the_episode_safe_split_keeps_every_failure_on_one_side():
    y = fleet()
    fit, test = audit.episode_safe_split(len(y), 0.3, 0)
    s = audit.split_checks(y, fit, test)
    assert s["cut"] == 0
    assert s["near"] == 0 and s["test_failures"] > 0


def test_twins_count_identical_rows_on_both_sides():
    X = np.array([[1.0, 0], [2, 0], [1, 0], [3, 1], [3, 1], [4, 0]])
    y = np.array([0, 0, 0, 1, 1, 0])
    fit = np.array([True, True, False, True, False, False])
    seen, share, failure_twins = audit.twins(X, y, fit, ~fit)
    assert seen.tolist() == [True, True, False]   # rows 2 and 4 have a twin in training, row 5 does not
    assert round(share, 2) == 0.67 and failure_twins == 1
