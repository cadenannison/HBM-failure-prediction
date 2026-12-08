"""PANIC evaluation step: read a trained model's held-out scores and publish them.

Runs as a SageMaker Processing job inside the pipeline. Reads model.tar.gz from the
training step, writes evaluation.json for the quality gate (lift = average precision / failure
rate on held-out failure episodes) and the Model Registry.
"""
import argparse
import json
import os
import tarfile

MODEL = "/opt/ml/processing/input/model/model.tar.gz"
OUT = "/opt/ml/processing/evaluation"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--level", required=True)
    p.add_argument("--model", default=MODEL)
    p.add_argument("--out", default=OUT)
    a = p.parse_args()

    with tarfile.open(a.model) as tar:
        member = next(m for m in tar.getmembers() if m.name.endswith("metadata.json"))
        meta = json.load(tar.extractfile(member))
    test = meta["metrics"]["test"]

    def stat(value):
        return {"value": value, "standard_deviation": "NaN"}

    report = {
        # flat keys: read by the pipeline's quality gate
        "level": a.level,
        "f1": test["f1"], "precision": test["precision"], "recall": test["recall"],
        "average_precision": test["average_precision"],
        "lift": test["lift"], "meets_precision_floor": int(test["meets_precision_floor"]),
        "precision_floor": meta["precision_floor"], "recipe": meta["recipe"],
        "alert_threshold": meta["alert_threshold"], "paper_f1": meta["metrics"]["paper_f1"],
        "test_positives": test["positives"], "true_alerts": test["true_alerts"], "false_alerts": test["false_alerts"],
        # standard layout: shown on the model version page in the Model Registry
        "binary_classification_metrics": {
            "f1": stat(test["f1"]), "precision": stat(test["precision"]), "recall": stat(test["recall"]),
            "average_precision": stat(test["average_precision"]),
        },
    }
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "evaluation.json"), "w") as f:
        json.dump(report, f, indent=2)
    print(json.dumps({k: report[k] for k in ("level", "lift", "precision", "recall", "alert_threshold")}))


if __name__ == "__main__":
    main()
