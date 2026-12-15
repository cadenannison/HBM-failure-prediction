"""PANIC training: one XGBoost failure predictor per level (row, col, bank, server). Recipe v4.

Trains on the Calchas feature tables (temperature, power, and spatial error counts).
Runs inside the SageMaker XGBoost 1.7-1 container in script mode, or locally:
    python ml/train.py --level row --train-dir <folder with the CSVs> --model-dir out/model --output-dir out/eval

What changed in v4 (see ml/evaluation_study.py for the evidence):
  - Episode-safe split. Neighbouring rows in these files are the same component an hour apart, and a failure spans
    several rows. v3's random split put other hours of 89% of test failures into training. v4 holds out whole
    stretches of the file, so a failure episode is never on both sides.
  - Shallower, more regularized trees, and monotone constraints: more errors can never lower the risk score.
  - The alert threshold follows the action policy instead of maximizing F1: catch as many failures as possible
    while at least PRECISION_FLOOR of alerts are real (1 in 10 for rows and columns, whose actions are cheap and
    automatic; 1 in 5 for banks and servers, which a person approves). It is picked on 4-fold cross-validated
    predictions over all the training stretches, aiming at MARGIN times the floor, because precision on failure
    episodes the model has never seen comes out lower than on the ones it was tuned on. The final model then trains
    on all the training stretches.
  - Registry gate metric: lift = average precision / failure rate on the held-out stretches (how much better than
    chance the model ranks real failures). Threshold-free, so it is stable with few failure episodes.
  - All scores are at the real ratio of healthy to failing parts; nothing is thinned.

Experiment tracking: when MLFLOW_TRACKING_URI is set (the SageMaker MLflow App ARN, or sqlite:///build/mlflow.db
locally), each run's parameters, metrics and metadata.json are logged to MLflow by ml/tracking.py. Tracking never
fails training.
"""
import argparse
import io
import json
import os
import sys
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
PRECISION_FLOOR = {"row": 0.10, "col": 0.10, "bank": 0.20, "server": 0.20}
MARGIN = 2.0  # aim the threshold at MARGIN x the floor on cross-validated predictions
COUNT_PREFIXES = ("CE_", "UER_", "UEO_", "All_")  # error counts: more of them can never mean less risk
RECIPE = "v4"


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--level", choices=sorted(FILES), required=True)
    p.add_argument("--max-depth", type=int, default=3)
    p.add_argument("--eta", type=float, default=0.05)
    p.add_argument("--num-round", type=int, default=300)
    p.add_argument("--min-child-weight", type=float, default=10)
    p.add_argument("--reg-lambda", type=float, default=5)
    p.add_argument("--subsample", type=float, default=0.7)
    p.add_argument("--colsample", type=float, default=0.7)
    p.add_argument("--monotone", type=int, default=1, help="1 = error counts may only raise the risk score")
    p.add_argument("--precision-floor", type=float, default=None, help="default: PRECISION_FLOOR for the level")
    p.add_argument("--margin", type=float, default=MARGIN)
    p.add_argument("--cv-folds", type=int, default=4)
    p.add_argument("--test-size", type=float, default=0.3)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--train-dir", default=os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    p.add_argument("--prep-report", default=None, help="Prep validation.json; reject data changed after Prep")
    p.add_argument("--cleaning-report", default=None, help="Clean cleaning.json; reproduce audited row exclusions")
    p.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    p.add_argument("--output-dir", default=os.environ.get("SM_OUTPUT_DATA_DIR", "/opt/ml/output/data"))
    return p.parse_args()


def episode_safe_split(n, holdout, seed, blocks=50):
    """Hold out whole stretches of the file (the v4 split).

    Rows in the Calchas tables are ordered by component and hour, so a failure shows up as a run of neighbouring
    rows. The file is cut into `blocks` contiguous stretches and a random `holdout` share of them is held out.
    Returns (keep, held) boolean masks over row positions 0..n-1.
    """
    chunks = np.array_split(np.arange(n), blocks)
    rng = np.random.RandomState(seed)
    held = np.zeros(n, dtype=bool)
    for i in rng.choice(blocks, size=int(round(blocks * holdout)), replace=False):
        held[chunks[i]] = True
    return ~held, held


def dup_safe_split(X, holdout, seed):
    """The v3 split, kept for ml/evaluation_study.py: random, but identical feature rows stay on one side.

    It does not stop other hours of the same failure episode from landing in training, which is why v4 replaced it.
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


def pick_threshold(y, p, floor):
    """Lowest threshold (so the most failures caught) whose alerts are at least `floor` real on validation.

    Falls back to the best-F1 threshold when no threshold reaches the floor.
    """
    grid = np.round(np.linspace(0.01, 0.99, 99), 2)
    meeting = [t for t in grid if scores(y, p, t)["true_alerts"] and scores(y, p, t)["precision"] >= floor]
    if meeting:
        return float(min(meeting)), "most failures caught with precision >= aim (cross-validated)"
    return float(max(grid, key=lambda t: scores(y, p, t)["f1"])), "best F1 (no threshold met the aim in cross-validation)"


def blocked_folds(n, k, seed, blocks=40):
    """Assign contiguous stretches of n rows to k cross-validation folds (episode-safe, like the test split)."""
    fold = np.zeros(n, dtype=int)
    for b, chunk in zip(np.random.RandomState(seed).permutation(blocks), np.array_split(np.arange(n), blocks)):
        fold[chunk] = b % k
    return fold


def monotone_constraints(features):
    return "(" + ",".join("1" if f.startswith(COUNT_PREFIXES) else "0" for f in features) + ")"


DEFAULTS = {"max_depth": 3, "eta": 0.05, "num_round": 300, "min_child_weight": 10, "reg_lambda": 5,
            "subsample": 0.7, "colsample": 0.7, "monotone": 1, "margin": MARGIN, "cv_folds": 4}


def fit_predictor(X, y, rows, features, seed, cfg=DEFAULTS):
    """Train one v4 XGBoost model on the given rows. Returns (booster, params)."""
    params = {
        "objective": "binary:logistic", "eval_metric": "aucpr", "tree_method": "hist",
        "max_depth": cfg["max_depth"], "eta": cfg["eta"], "subsample": cfg["subsample"],
        "colsample_bytree": cfg["colsample"], "min_child_weight": cfg["min_child_weight"],
        "reg_lambda": cfg["reg_lambda"], "seed": seed,
        "scale_pos_weight": float((y[rows] == 0).sum() / max((y[rows] == 1).sum(), 1)),
    }
    if cfg["monotone"]:
        params["monotone_constraints"] = monotone_constraints(features)
    # No feature names on the DMatrix: the endpoint receives plain CSV rows in the order saved in metadata.json
    return xgb.train(params, xgb.DMatrix(X[rows], label=y[rows]), num_boost_round=cfg["num_round"]), params


def fit_with_threshold(X, y, fit_idx, features, floor, seed, cfg=DEFAULTS, fold=None):
    """The v4 recipe: threshold from blocked cross-validation over fit_idx, then a final model on all of fit_idx.

    Returns (booster, params, threshold, rule, cross-validated scores for fit_idx).
    """
    if fold is None:
        fold = blocked_folds(len(fit_idx), cfg["cv_folds"], seed + 1)
    p_cv = np.zeros(len(fit_idx))
    for k in range(cfg["cv_folds"]):
        fold_model, _ = fit_predictor(X, y, fit_idx[fold != k], features, seed, cfg)
        p_cv[fold == k] = fold_model.predict(xgb.DMatrix(X[fit_idx[fold == k]]))
    threshold, rule = pick_threshold(y[fit_idx], p_cv, min(floor * cfg["margin"], 0.9))
    model, params = fit_predictor(X, y, fit_idx, features, seed, cfg)
    return model, params, threshold, rule, p_cv


def source_partitions(source_count, positions, holdout, seed, folds):
    """Apply original split/CV assignments before dropping rows, preserving replay exclusions."""
    positions = np.asarray(positions, dtype=int)
    fit, test = episode_safe_split(source_count, holdout, seed)
    original_fit = np.flatnonzero(fit)
    fit_idx, test_idx = np.flatnonzero(fit[positions]), np.flatnonzero(test[positions])
    cv = blocked_folds(len(original_fit), folds, seed + 1)
    return fit_idx, test_idx, cv[np.searchsorted(original_fit, positions[fit_idx])]


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from prep import cleaned_training_input, training_input

    a = parse_args()
    floor = a.precision_floor if a.precision_floor is not None else PRECISION_FLOOR[a.level]
    cleaning = None
    if getattr(a, "cleaning_report", None):
        content, cleaning = cleaned_training_input(a.train_dir, a.level, a.cleaning_report, a.prep_report)
        data_validation = cleaning["cleaned"]
    else:
        content, data_validation = training_input(a.train_dir, a.level, a.prep_report)
    data = pd.read_csv(io.BytesIO(content))
    label = data.columns[-1]
    features = list(data.columns[:-1])
    X = data[features].astype(float).values
    y = data[label].astype(int).values

    cfg = {k: getattr(a, k) for k in DEFAULTS}
    source_count = cleaning["source_row_count"] if cleaning else len(y)
    rejected = {item["source_row"] for item in cleaning["rejected_rows"]} if cleaning else set()
    positions = [i for i in range(source_count) if i not in rejected]
    fit_idx, test_idx, fold = source_partitions(source_count, positions, a.test_size, a.seed, a.cv_folds)
    model, params, threshold, rule, p_cv = fit_with_threshold(X, y, fit_idx, features, floor, a.seed, cfg, fold)

    p_test = model.predict(xgb.DMatrix(X[test_idx]))
    test = scores(y[test_idx], p_test, threshold)
    val = scores(y[fit_idx], p_cv, threshold)
    for m in (test, val):
        m["meets_precision_floor"] = bool(m["true_alerts"] and m["precision"] >= floor)
        m["lift"] = m["average_precision"] / max(m["positives"] / m["examples"], 1e-9)

    for key in ("precision", "recall", "f1", "average_precision", "lift"):
        print(f"test_{key}={test[key]:.4f};")
    print(f"threshold={threshold:.2f}; precision_floor={floor:.2f}; meets_floor={test['meets_precision_floor']}; paper_f1={PAPER_F1[a.level]:.2f}; "
          f"test_alerts={test['true_alerts']}/{test['true_alerts'] + test['false_alerts']}; "
          f"test_positives={test['positives']}; healthy_per_failure={(test['examples'] - test['positives']) / max(test['positives'], 1):.0f}")

    metadata = {
        "project": "PANIC", "recipe": RECIPE, "level": a.level, "label": label, "features": features,
        "data_validation": data_validation,
        "data_cleaning": cleaning,
        "alert_threshold": threshold, "threshold_rule": rule, "precision_floor": floor, "margin": a.margin,
        "split": "episode-safe: 50 contiguous stretches of the file, 30% held out for test; threshold from "
                 f"{a.cv_folds}-fold blocked cross-validation over the rest; final model trained on all of the rest",
        "params": params, "num_round": a.num_round, "xgboost_version": xgb.__version__,
        "metrics": {"test": test, "cross_validated": val, "paper_f1": PAPER_F1[a.level],
                    "note": "scored at the real ratio of healthy to failing parts (no thinning)"},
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
    track(metadata, cfg, a.seed)


def track(metadata, cfg, seed):
    """Log the run to MLflow when MLFLOW_TRACKING_URI is set (ml/tracking.py). Never fails the training job."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import tracking
    except ImportError:  # an older code bundle without tracking.py
        return
    tracking.log_training_run(metadata, cfg, seed)


if __name__ == "__main__":
    main()
