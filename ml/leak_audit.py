"""PANIC leak audit: is the v4 test set really unseen, and how much do the reported numbers depend on the split?

v3's numbers were inflated because hours of the same failure landed on both sides of a random split
(docs/evaluation.md, section 2). This checks the v4 split the pipeline trains with, on the same data and seed, and
prints one line per check in scripts/verify.py's style (PASS / WARN / FAIL with the observed value):

    python ml/leak_audit.py --out docs/evidence/final-leak-audit.txt          # about a minute
    python ml/leak_audit.py --levels row --seeds 3                             # quicker

Checks, per level:
  split    no failure episode (a run of failing rows in file order) has rows on both sides; no test failure has a
           training failure within 24 rows (one day of the same part)                                   FAIL if not
  null     with the training labels shuffled, the model is no better than chance (lift under 3)        FAIL if not
  seeds    on other random episode-safe splits the model still clears the registry gate (lift >= 10)   WARN if not
  twins    how many test rows have an identical feature row in training, and how the model does on the
           test rows that have none (information: coarse features repeat; it is not a leak by itself)
Exit code 1 on any FAIL.
"""
import argparse
import datetime as dt
import os
import pathlib
import sys

import numpy as np
import pandas as pd
import xgboost as xgb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from train import FILES, PRECISION_FLOOR, episode_safe_split, fit_with_threshold, scores  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sources", "02-dataset", "calchas-data",
                    "processed_data")
NEAR_ROWS = 24     # the processed tables are ordered by component, then hour: 24 rows is a day of one part
NULL_LIFT = 3.0    # a model trained on shuffled labels must stay under this
GATE_LIFT = 10.0   # the registry gate (ml/make_pipeline.py MinLift)


def episodes(y):
    """Runs of consecutive failing rows, as (start, end) with end exclusive."""
    edges = np.flatnonzero(np.diff(np.r_[0, y, 0]))
    return list(zip(edges[0::2], edges[1::2]))


def split_checks(y, fit, test, near=NEAR_ROWS):
    """Episodes cut by the split, and test failures with a training failure within `near` rows."""
    cut = sum(1 for a, b in episodes(y) if fit[a:b].any() and test[a:b].any())
    pos_fit, pos_test = np.flatnonzero((y == 1) & fit), np.flatnonzero((y == 1) & test)
    close = int(sum(np.abs(pos_fit - i).min() <= near for i in pos_test)) if len(pos_fit) else 0
    return {"episodes": len(episodes(y)), "cut": cut, "test_failures": len(pos_test), "near": close}


def twins(X, y, fit, test):
    """Test rows whose exact feature row also appears in training (overall, and among test failures)."""
    key = pd.util.hash_pandas_object(pd.DataFrame(X), index=False).values
    seen = np.isin(key[test], key[fit])
    return seen, float(seen.mean()), int(seen[y[test] == 1].sum())


def lift(y, p):
    if y.sum() == 0:
        return float("nan")
    return scores(y, p, 0.5)["average_precision"] / (y.sum() / len(y))


def train_and_score(X, y, features, level, seed, shuffle=False):
    fit, test = episode_safe_split(len(y), 0.3, seed)
    fi, ti = np.flatnonzero(fit), np.flatnonzero(test)
    labels = y.copy()
    if shuffle:  # destroy the signal in training only; the test labels stay real
        labels[fi] = np.random.RandomState(seed + 99).permutation(labels[fi])
    model, _, threshold, _, _ = fit_with_threshold(X, labels, fi, features, PRECISION_FLOOR[level], seed)
    return fit, test, model.predict(xgb.DMatrix(X[ti])), threshold


class Report:
    def __init__(self):
        self.lines, self.failed, self.warned = [], 0, 0

    def check(self, status, name, observed):
        self.lines.append(f"{status:<4}  {name}: {observed}")
        self.failed += status == "FAIL"
        self.warned += status == "WARN"

    def info(self, name, observed):
        self.lines.append(f"INFO  {name}: {observed}")

    def section(self, title):
        self.lines.append(f"\n== {title}")


def audit_level(report, level, data_dir, seeds):
    frame = pd.read_csv(os.path.join(data_dir, FILES[level]))
    features = list(frame.columns[:-1])
    X, y = frame[features].astype(float).values, frame[frame.columns[-1]].astype(int).values
    report.section(f"{level} ({len(y)} rows, {int(y.sum())} failing rows)")

    fit, test, p, threshold = train_and_score(X, y, features, level, 0)
    s = split_checks(y, fit, test)
    report.check("PASS" if s["cut"] == 0 else "FAIL", "failure episodes split across train and test",
                 f"{s['cut']} of {s['episodes']}")
    report.check("PASS" if s["near"] == 0 else "FAIL", f"test failures with a training failure within {NEAR_ROWS} rows",
                 f"{s['near']} of {s['test_failures']}")

    yt = y[test]
    full = scores(yt, p, threshold)
    report.info("seed 0, the split the pipeline uses",
                f"lift {lift(yt, p):.0f}, precision {full['precision']:.2f}, recall {full['recall']:.2f} "
                f"({full['positives']} test failures, threshold {threshold:.2f})")

    _, shuffled_test, p_null, _ = train_and_score(X, y, features, level, 0, shuffle=True)
    null = lift(y[shuffled_test], p_null)
    report.check("PASS" if null < NULL_LIFT else "FAIL", "labels shuffled in training (chance is 1)", f"lift {null:.1f}")

    others = []
    for seed in range(1, seeds + 1):
        _, t_seed, p_seed, _ = train_and_score(X, y, features, level, seed)
        others.append(lift(y[t_seed], p_seed))
    below = [round(v) for v in others if v < GATE_LIFT]
    report.check("PASS" if not below else "WARN", f"other episode-safe splits (seeds 1-{seeds}) clear lift {GATE_LIFT:g}",
                 f"lift {min(others):.0f} to {max(others):.0f}, median {np.median(others):.0f}"
                 + (f"; below the gate: {below}" if below else ""))

    seen, share, failure_twins = twins(X, y, fit, test)
    novel = ~seen
    nov = scores(yt[novel], p[novel], threshold)
    report.info("test rows with an identical feature row in training",
                f"{share:.0%} of rows, {failure_twins} of {s['test_failures']} failures "
                "(coarse rows such as one past uncorrectable error with power and temperature at 1.0; they recur "
                "across parts and are mostly healthy, so a twin is a repeating pattern, not the same event)")
    report.info("test rows with no twin in training",
                f"lift {lift(yt[novel], p[novel]):.0f}, precision {nov['precision']:.2f}, recall {nov['recall']:.2f} "
                f"({nov['positives']} failures): ranks unseen patterns well, but few cross the alert threshold")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--levels", nargs="+", default=["row", "col", "bank"], choices=sorted(FILES))
    ap.add_argument("--seeds", type=int, default=5, help="other splits to try besides seed 0")
    ap.add_argument("--data", default=DATA)
    ap.add_argument("--out", help="also write the report here (evidence)")
    a = ap.parse_args(argv)
    report = Report()
    for level in a.levels:
        audit_level(report, level, a.data, a.seeds)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    text = "\n".join([f"PANIC leak audit (ml/leak_audit.py), recipe v4, xgboost {xgb.__version__}, {stamp}",
                      *report.lines,
                      f"\nResult: {'FAILED' if report.failed else 'PASSED'} ({report.failed} fail, {report.warned} warn)"])
    print(text)
    if a.out:
        out = pathlib.Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(f"Saved {out}")
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
