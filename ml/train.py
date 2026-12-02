"""PANIC training: one XGBoost failure predictor per level (row, col, bank, server).

Trains on the Calchas feature tables (temperature, power, and spatial error counts).
Runs inside the SageMaker XGBoost 1.7-1 container in script mode, or locally:
    python ml/train.py --level row --train-dir <folder with the CSVs> --model-dir out/model --output-dir out/eval
"""
import argparse
import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import xgboost as xgb

FILES = {
    "row": "data_for_row-level_prediction.csv",
    "col": "data_for_col-level_prediction.csv",
    "bank": "data_for_bank-level_prediction.csv",
    "server": "data_for_server-level_prediction.csv",
}
PAPER_F1 = {"row": 0.78, "col": 0.79, "bank": 0.70, "server": 0.42}


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--level", choices=sorted(FILES), required=True)
    p.add_argument("--max-depth", type=int, default=5)
    p.add_argument("--eta", type=float, default=0.05)
    p.add_argument("--num-round", type=int, default=400)
    p.add_argument("--test-size", type=float, default=0.3)
    p.add_argument("--val-size", type=float, default=0.25)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--train-dir", default=os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    p.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    p.add_argument("--output-dir", default=os.environ.get("SM_OUTPUT_DATA_DIR", "/opt/ml/output/data"))
    return p.parse_args()


def dup_safe_split(X, holdout, seed):
    """Random split where identical feature rows always land on the same side.

    About 30% of rows in these tables are exact copies, so a plain random split
    would test the model on rows it already saw in training.
    """
    groups = pd.util.hash_pandas_object(X, index=False).values
    unique = np.unique(groups)
    rng = np.random.RandomState(seed)
    picked = rng.choice(unique, size=int(round(len(unique) * holdout)), replace=False)
    held = np.isin(groups, picked)
    return ~held, held


def scores(y, p, threshold):
    alert = p >= threshold
    tp = int((alert & (y == 1)).sum())
    fp = int((alert & (y == 0)).sum())
    fn = int((~alert & (y == 1)).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    order = np.argsort(-p)
    hits = (y[order] == 1).astype(float)
    ap = float((np.cumsum(hits) / np.arange(1, len(hits) + 1))[hits == 1].mean()) if hits.sum() else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "average_precision": ap,
            "true_alerts": tp, "false_alerts": fp, "missed": fn,
            "examples": int(len(y)), "positives": int((y == 1).sum())}


def main():
    a = parse_args()
    data = pd.read_csv(os.path.join(a.train_dir, FILES[a.level]))
    label = data.columns[-1]
    features = list(data.columns[:-1])
    X = data[features].astype(float)
    y = data[label].astype(int).values

    fit_mask, test_mask = dup_safe_split(X, a.test_size, a.seed)
    X_fit, y_fit = X[fit_mask], y[fit_mask]
    train_mask, val_mask = dup_safe_split(X_fit, a.val_size, a.seed + 1)

    params = {
        "objective": "binary:logistic", "eval_metric": "aucpr", "tree_method": "hist",
        "max_depth": a.max_depth, "eta": a.eta, "subsample": 0.8, "colsample_bytree": 0.8,
        "scale_pos_weight": float((y_fit[train_mask] == 0).sum() / max((y_fit[train_mask] == 1).sum(), 1)),
        "seed": a.seed,
    }
    # No feature names on the DMatrix: the endpoint receives plain CSV rows in the order saved in metadata.json
    dtrain = xgb.DMatrix(X_fit[train_mask].values, label=y_fit[train_mask])
    dval = xgb.DMatrix(X_fit[val_mask].values, label=y_fit[val_mask])
    model = xgb.train(params, dtrain, num_boost_round=a.num_round)

    # Alert threshold: best F1 on the validation slice (never on test)
    p_val = model.predict(dval)
    grid = np.linspace(0.05, 0.99, 95)
    threshold = float(max(grid, key=lambda t: scores(y_fit[val_mask], p_val, t)["f1"]))

    p_test = model.predict(xgb.DMatrix(X[test_mask].values))
    test = scores(y[test_mask], p_test, threshold)
    val = scores(y_fit[val_mask], p_val, threshold)

    for key in ("precision", "recall", "f1", "average_precision"):
        print(f"test_{key}={test[key]:.4f};")
    print(f"threshold={threshold:.2f}; paper_f1={PAPER_F1[a.level]:.2f}; "
          f"test_alerts={test['true_alerts']}/{test['true_alerts'] + test['false_alerts']}; "
          f"test_positives={test['positives']}")

    metadata = {
        "project": "PANIC", "level": a.level, "label": label, "features": features,
        "alert_threshold": threshold, "split": "duplicate-safe random split, test 30%, validation 25% of the rest",
        "params": params, "num_round": a.num_round, "xgboost_version": xgb.__version__,
        "metrics": {"test": test, "validation": val, "paper_f1": PAPER_F1[a.level]},
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    # The XGBoost serving container loads every file at the top of the model bundle as a model,
    # so the top level holds only xgboost-model; metadata.json goes in a subfolder.
    meta_dir = os.path.join(a.model_dir, "panic")
    for folder in (meta_dir, a.output_dir):
        os.makedirs(folder, exist_ok=True)
    model.save_model(os.path.join(a.model_dir, "xgboost-model"))
    for folder in (meta_dir, a.output_dir):
        with open(os.path.join(folder, "metadata.json"), "w") as f:
            json.dump(metadata, f, indent=2)


if __name__ == "__main__":
    main()
