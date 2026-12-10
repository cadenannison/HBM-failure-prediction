"""Serve the PANIC fleet simulator and its deterministic demo scores."""

from flask import Flask, jsonify, render_template, request


app = Flask(__name__, static_folder="public/assets", static_url_path="/assets")

# Each fixture is a level, a six-hour score trace, and whether the trace ends in failure.
SCENARIOS = {
    "bank": ("bank", (0.24, 0.71, 0.984, 0.989, 0.995, 0.998), True),
    "row": ("row", (0.33, 0.73, 0.971, 0.985, 0.994, 0.997), True),
    "column": ("column", (0.22, 0.68, 0.924, 0.962, 0.981, 0.995), True),
    "miss": ("bank", (0.12, 0.24, 0.53, 0.69, 0.81, 0.90), True),
    "false-alarm": ("column", (0.18, 0.64, 0.956, 0.61, 0.25, 0.07), False),
}
THRESHOLDS = {"bank": 0.98, "row": 0.96, "column": 0.95}


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/score")
def score():
    body = request.get_json(silent=True)
    snapshots = body.get("snapshots") if isinstance(body, dict) else None
    if not isinstance(snapshots, list) or len(snapshots) > 100:
        return jsonify(error="Send up to 100 scenario snapshots."), 400

    readings = []
    for snapshot in snapshots:
        if not isinstance(snapshot, dict):
            return jsonify(error="Each snapshot needs a scenario and an hour."), 400
        scenario = snapshot.get("scenario")
        hour = snapshot.get("hour")
        if not isinstance(scenario, str) or scenario not in SCENARIOS or type(hour) is not int:
            return jsonify(error="Unknown scenario or invalid replay hour."), 400
        level, scores, ends_in_failure = SCENARIOS[scenario]
        if not 0 <= hour < len(scores):
            return jsonify(error="Replay hour is outside the scenario."), 400

        finished = hour == len(scores) - 1
        readings.append({
            "level": level,
            "score": scores[hour],
            "threshold": THRESHOLDS[level],
            "finished": finished,
            "failure": finished and ends_in_failure,
        })

    return jsonify(source="mock", readings=readings)
