"""The guard recognizes /tmp without allowing traversal out of it."""

from conftest import load


def test_slash_tmp_stays_within_its_directory(tmp_path):
    guard = load("scripts/agents/guard.py", "panic_guard_tmp_paths")
    assert guard.outside_ok("/tmp/panic-note.txt", str(tmp_path))
    assert not guard.outside_ok("/tmp/panic/../../outside.txt", str(tmp_path))
