"""PANIC evaluation study: the Calchas paper, our v3 and our v4 models, on equal terms.

Two things can make a failure predictor look better than it will be in production:
  1. Thinning the test set. The paper's code (Calchas/Experiments/Prediction_performance.py, down_sample=20) keeps
     only 20 healthy rows per failing row before it splits, so its test sets have 1 failure per 20 healthy parts.
     A real fleet has 1 per 100 to 700, and precision falls as failures get rarer.
  2. Leaking failure episodes. Rows in these files are ordered by component and hour, so one failure is a run of
     neighbouring rows. A random split (our v3) puts other hours of the same failure into training.

This script trains each model under each split and scores the same test rows both thinned (1:20) and at the
real ratio. For every split it also reports how many test failures have a failing neighbour row in training.

  models  paper RF  random forest exactly as in the paper's code (1:20 thinning for training, fixed threshold)
          v3 XGB    our first recipe (depth 5, threshold = best F1 on a validation slice)
          v4 XGB    ml/train.py today (shallow, monotone, threshold from cross-validation at 2x the precision floor)
  splits  file order      the paper's: first 70% of the file trains, last 30% tests
          duplicate-safe  v3's: random, identical rows kept on one side
          episode-safe    v4's: whole stretches of the file held out

Needs scikit-learn in addition to the training requirements. Run from the repo root (a few minutes):
    python ml/evaluation_study.py --seeds 5 --out build/evaluation_study.json
Add --mlflow-uri <MLflow App ARN> (or set MLFLOW_TRACKING_URI) to log every result to the panic-evaluation-study
experiment, one run per level x model x split x test ratio (needs: pip install -r requirements-mlflow.txt).
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import RandomForestClassifier

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tracking  # noqa: E402
from train import (FILES, PAPER_F1, PRECISION_FLOOR, dup_safe_split, episode_safe_split,  # noqa: E402
                   fit_with_threshold, scores)

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sources", "03-dataset", "calchas-data",
                    "processed_data")
RF_EXTRA = {"row": {}, "col": {}, "bank": {"min_samples_split": 10},
            "server": {"min_samples_leaf": 100, "min_samples_split": 100}}
RF_THRESHOLD = {"row": 0.55, "col": 0.55, "bank": 0.55, "server": 0.6}
RATIO = 20  # healthy rows kept per failing row, as in the paper's code
SPLITS = ("file order", "duplicate-safe", "episode-safe")


def thin(idx, y, rng):
    """Keep every failing row and RATIO healthy rows per failing row (the paper's down_sample)."""
    pos, neg = idx[y[idx] == 1], idx[y[idx] == 0]
    keep = rng.choice(neg, size=min(len(neg), len(pos) * RATIO), replace=False)
    return np.sort(np.r_[keep, pos])


def split_rows(X_df, y, split, seed):
    """(fitting rows, test rows, validation-slice rows for v3) for one split."""
    n = len(y)
    if split == "file order":
        thinned = thin(np.arange(n), y, np.random.RandomState(seed))  # the paper thins, then splits in file order
        cut = thinned[int(len(thinned) * 0.7)]
        fit, test = np.arange(cut), np.arange(cut, n)
        return fit, test, fit[int(len(fit) * 0.75):]
    if split == "duplicate-safe":
        keep, held = dup_safe_split(X_df, 0.3, seed)
        fit = np.where(keep)[0]
        return fit, np.where(held)[0], fit[dup_safe_split(X_df.iloc[fit], 0.25, seed + 1)[1]]
    keep, held = episode_safe_split(n, 0.3, seed)
    fit = np.where(keep)[0]
    return fit, np.where(held)[0], fit[episode_safe_split(len(fit), 0.25, seed + 1)[1]]


def leaked_share(y, fit, test):
    """Share of test failures with a failing row within 2 positions in the fitting rows (same failure episode)."""
    in_fit = np.zeros(len(y), dtype=bool)
    in_fit[fit] = True
    failing_test = test[y[test] == 1]
    hits = [any(0 <= i + d < len(y) and in_fit[i + d] and y[i + d] == 1 for d in (-2, -1, 1, 2)) for i in failing_test]
    return float(np.mean(hits)) if hits else 0.0


def paper_rf(X, y, fit, level, seed):
    rf = RandomForestClassifier(n_estimators=200, max_depth=50, class_weight="balanced", criterion="entropy",
                                random_state=seed, n_jobs=-1, **RF_EXTRA[level])
    rows = thin(fit, y, np.random.RandomState(seed))
    rf.fit(X[rows], y[rows])
    return (lambda r: rf.predict_proba(X[r])[:, 1]), RF_THRESHOLD[level]


def v3_xgb(X, y, fit, val, seed):
    train_rows = np.setdiff1d(fit, val)
    params = {"objective": "binary:logistic", "eval_metric": "aucpr", "tree_method": "hist", "max_depth": 5,
              "eta": 0.05, "subsample": 0.8, "colsample_bytree": 0.8, "seed": seed,
              "scale_pos_weight": float((y[train_rows] == 0).sum() / max((y[train_rows] == 1).sum(), 1))}
    model = xgb.train(params, xgb.DMatrix(X[train_rows], label=y[train_rows]), num_boost_round=400)
    p_val = model.predict(xgb.DMatrix(X[val]))
    threshold = float(max(np.linspace(0.05, 0.99, 95), key=lambda t: scores(y[val], p_val, t)["f1"]))
    return (lambda r: model.predict(xgb.DMatrix(X[r]))), threshold


def v4_xgb(X, y, fit, features, level, seed):
    model, _, threshold, _, _ = fit_with_threshold(X, y, fit, features, PRECISION_FLOOR[level], seed)
    return (lambda r: model.predict(xgb.DMatrix(X[r]))), threshold


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--seeds", type=int, default=5)
    a.add_argument("--levels", default="row,col,bank,server")
    a.add_argument("--out", default=os.path.join("build", "evaluation_study.json"))
    a.add_argument("--mlflow-uri", default=None,
                   help="log every result to MLflow (the MLflow App ARN, or sqlite:///build/mlflow.db); default MLFLOW_TRACKING_URI")
    args = a.parse_args()

    report = {}
    for level in args.levels.split(","):
        data = pd.read_csv(os.path.join(DATA, FILES[level]))
        features = list(data.columns[:-1])
        X_df = data[features].astype(float)
        X, y = X_df.values, data[data.columns[-1]].astype(int).values
        results, leaks = {}, {}
        for split in SPLITS:
            for seed in range(args.seeds):
                fit, test, val = split_rows(X_df, y, split, seed)
                leaks.setdefault(split, []).append(leaked_share(y, fit, test))
                models = {"paper RF": paper_rf(X, y, fit, level, seed), "v3 XGB": v3_xgb(X, y, fit, val, seed),
                          "v4 XGB": v4_xgb(X, y, fit, features, level, seed)}
                rows_by_ratio = {"1:20": thin(test, y, np.random.RandomState(1000 + seed)), "real": test}
                for name, (predict, threshold) in models.items():
                    for ratio, rows in rows_by_ratio.items():
                        results.setdefault((name, split, ratio), []).append(scores(y[rows], predict(rows), threshold))
        report[level] = {"paper_f1": PAPER_F1[level], "precision_floor": PRECISION_FLOOR[level],
                         "leaked_test_failures": {s: round(float(np.mean(v)), 3) for s, v in leaks.items()},
                         "results": []}
        print(f"{level}: paper reports F1 {PAPER_F1[level]:.2f}; test failures with a sibling hour in training: "
              + ", ".join(f"{s} {np.mean(v):.0%}" for s, v in leaks.items()), flush=True)
        for (name, split, ratio), runs in results.items():
            summary = {k: round(float(np.mean([r[k] for r in runs])), 3) for k in ("f1", "precision", "recall")}
            summary["f1_std"] = round(float(np.std([r["f1"] for r in runs])), 3)
            summary["healthy_per_failure"] = round(float(np.mean(
                [(r["examples"] - r["positives"]) / max(r["positives"], 1) for r in runs])), 1)
            report[level]["results"].append({"model": name, "split": split, "test_ratio": ratio, **summary})
            print(f"  {name:8s} {split:14s} test {ratio:4s} (1 failure per {summary['healthy_per_failure']:5.0f} healthy)"
                  f"  F1 {summary['f1']:.2f}±{summary['f1_std']:.2f}  precision {summary['precision']:.2f}"
                  f"  recall {summary['recall']:.2f}", flush=True)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(report, f, indent=2)
    print(f"Wrote {args.out}")
    tracking.log_study(report, args.mlflow_uri, seeds=args.seeds)


if __name__ == "__main__":
    main()
