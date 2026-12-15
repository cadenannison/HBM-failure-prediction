"""Serve the PANIC fleet simulator and its live and scripted demo scores."""

import hashlib
import hmac
import os
import re
import time
from collections import deque
from urllib.parse import urlsplit

from flask import Flask, jsonify, redirect, render_template, request

if __package__:
    from .bank_scoring import InvalidPrediction, api_transport, live_api_get, score_bank, score_model
    from .demo_action_client import build_request, signed_decision, signed_demo_action
else:
    from bank_scoring import InvalidPrediction, api_transport, live_api_get, score_bank, score_model
    from demo_action_client import build_request, signed_decision, signed_demo_action


# Not under public/: Vercel serves public/ from its CDN without calling Flask, which would skip the password.
app = Flask(__name__, static_folder="static", static_url_path="/assets")

# Each fixture is a level, a six-hour score trace, and whether the trace ends in failure.
SCENARIOS = {
    "bank": ("bank", (0.24, 0.71, 0.984, 0.989, 0.995, 0.998), True),
    "row": ("row", (0.33, 0.73, 0.971, 0.985, 0.994, 0.997), True),
    "column": ("column", (0.22, 0.68, 0.924, 0.962, 0.981, 0.995), True),
    "miss": ("bank", (0.12, 0.24, 0.53, 0.69, 0.81, 0.90), True),
    "false-alarm": ("column", (0.18, 0.64, 0.956, 0.61, 0.25, 0.07), False),
}
THRESHOLDS = {"bank": 0.98, "row": 0.96, "column": 0.95}


def bank_replay_features(hour):
    """Return synthetic bank inputs; the outcome is never sent to the model.

    A failing bank in the training data nearly always shows uncorrectable errors (404 of 427 do; healthy banks
    average 0.04 to 0.28 of them), while correctable errors alone are common on healthy banks too. So the
    rehearsal climbs both: correctable counts first, then uncorrectable ones near what failing banks show
    (median row 1, column 1, cell 4; 90th percentile row 5, column 3, cell 57), and past that at the end.
    """
    count = (0, 1, 2, 10, 100, 500)[hour]
    uer_row, uer_col, uer_cell = ((0, 0, 0), (0, 0, 0), (1, 1, 4), (3, 2, 20), (5, 3, 57), (10, 6, 120))[hour]
    return {"peak_power": 1.0, "aver_power": 1.0, "temp": 1.0,
            "ce_row": count, "ce_col": count, "ce_cell": count,
            "uer_row": uer_row, "uer_col": uer_col, "uer_cell": uer_cell,
            "ueo_row": 0, "ueo_col": 0, "ueo_cell": 0,
            "all_row": count + uer_row, "all_col": count + uer_col, "all_cell": count + uer_cell,
            "sid_0": 1, "sid_1": 0}


def replay_features(scenario, hour):
    """Build synthetic model inputs; replay outcomes remain separate from inference."""
    level = SCENARIOS[scenario][0]
    level = "col" if level == "column" else level
    # These names describe rehearsals, not guaranteed model results: the endpoint chooses every score.
    input_hour = (0, 1, 1, 1, 1, 1)[hour] if scenario == "miss" else hour
    if scenario == "false-alarm":
        input_hour = (0, 1, 3, 2, 1, 0)[hour]
    features = bank_replay_features(input_hour)
    if level != "bank":
        features["numtype"] = sum(features[f"{kind}_cell"] > 0 for kind in ("ce", "uer", "ueo"))
        for kind in ("ce", "uer", "ueo", "all"):
            features[f"{kind}_{level}_cell_number"] = features[f"{kind}_cell"]
    return features


def local_action_mode():
    """Allow the operator's profile only on an explicitly enabled loopback server."""
    return (os.environ.get("PANIC_LOCAL_DEMO_ACTIONS") == "1" and bool(os.environ.get("AWS_PROFILE"))
            and request.remote_addr in ("127.0.0.1", "::1")
            and bool(re.fullmatch(r"(?:localhost|127\.0\.0\.1)(?::[0-9]+)?", request.host))
            and not any(h in request.headers for h in ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded")))


# ---- Hosted demo: one shared password in front of everything, then real actions with a demo-only identity ----
COOKIE = "panic_demo_auth"
SESSION_SECONDS = 8 * 3600
_failures = {}  # client -> recent failed sign-ins (per process: best effort on serverless hosting)
_usage = {"calls": deque(), "starts": deque()}  # shared by every visitor, since they share one password


def demo_password():
    return os.environ.get("DEMO_PASSWORD", "")


def _signature(expires):
    key = hashlib.sha256(("panic-demo-cookie|" + demo_password()).encode()).digest()
    return hmac.new(key, str(expires).encode(), hashlib.sha256).hexdigest()


def authenticated():
    """A signed, expiring cookie. It is stateless, so it works across serverless instances; a new password voids it."""
    expires, _, signature = request.cookies.get(COOKIE, "").partition(".")
    if not (demo_password() and expires.isascii() and expires.isdigit() and signature.isascii()):
        return False
    now = time.time()
    # Never accept an expiry later than a fresh cookie would carry, so a forged far-future cookie is useless.
    return now < int(expires) <= now + SESSION_SECONDS and hmac.compare_digest(signature, _signature(expires))


def on_loopback():
    return (request.remote_addr in ("127.0.0.1", "::1")
            and not any(h in request.headers for h in ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded")))


def aws_configured():
    return bool(os.environ.get("PANIC_API_URL") or os.environ.get("PANIC_PREDICTION_URL"))


def hosted_action_mode():
    """Real actions for a signed-in visitor of a hosted copy; needs the password, the opt-in flag and the API."""
    return (os.environ.get("PANIC_HOSTED_DEMO_ACTIONS") == "1" and bool(demo_password()) and authenticated()
            and bool(os.environ.get("PANIC_API_URL")))


def demo_actions_on():
    return local_action_mode() or hosted_action_mode()


def same_origin():
    """Compare host only: behind a proxy Flask sees http while the browser sent https."""
    origin = request.headers.get("Origin", "")
    return bool(origin) and urlsplit(origin).netloc == request.host


def _recent(kind):
    window = _usage[kind]
    while window and window[0] < time.time() - 3600:
        window.popleft()
    return len(window)


def _limit(name, default):
    """A cap from the environment; a bad value falls back to the default instead of failing the request."""
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


def hosted_budget_ok(requested=1):
    """Visitors share one AWS identity: cap what they can start per hour, and so how many emails go out."""
    return (_recent("calls") + requested <= _limit("DEMO_MAX_CALLS_PER_HOUR", 120)
            and _recent("starts") + requested <= _limit("DEMO_MAX_STARTS_PER_HOUR", 6))


LOGIN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PANIC demo</title><style>body{{font:16px system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;background:#f5f5f4}}
form{{background:#fff;padding:2rem;border-radius:.5rem;box-shadow:0 1px 4px #0003;max-width:20rem;width:100%}}
input,button{{font:inherit;width:100%;box-sizing:border-box;padding:.5rem;margin-top:.75rem}}p.err{{color:#b00020}}</style></head>
<body><form method="post" action="/login"><h1>PANIC demo</h1><p>Enter the demo password to continue.</p>{error}
<input type="password" name="password" autocomplete="current-password" autofocus required><button type="submit">Continue</button></form></body></html>"""


@app.before_request
def require_password():
    """Fail closed: a copy with AWS settings and no password refuses to serve anyone but a loopback request."""
    if request.endpoint == "login":
        return None
    if demo_password():
        if authenticated():
            return None
        if request.path.startswith("/api/"):
            return jsonify(error="Sign in required."), 401
        return redirect("/login")
    if aws_configured() and not on_loopback():
        return jsonify(error="This copy has AWS settings but no DEMO_PASSWORD, so it is not serving."), 503
    return None


@app.route("/login", methods=["GET", "POST"])
def login():
    if not demo_password():
        return redirect("/")
    error = ""
    if request.method == "POST":
        # The forwarded address is client supplied on some hosts, so per-address counting alone can be dodged;
        # the overall cap below cannot.
        client = (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "")[:64]
        cutoff = time.time() - 600
        for key in [k for k, v in _failures.items() if not v or v[-1] < cutoff]:
            del _failures[key]  # forget stale clients so the table cannot grow without bound
        recent = [t for t in _failures.get(client, []) if t > cutoff]
        if len(recent) >= 10 or sum(len(v) for v in _failures.values()) >= 60:
            return LOGIN_PAGE.format(error='<p class="err">Too many attempts. Wait ten minutes.</p>'), 429
        given = hashlib.sha256(request.form.get("password", "").encode()).digest()
        if hmac.compare_digest(given, hashlib.sha256(demo_password().encode()).digest()):
            _failures.pop(client, None)
            expires = int(time.time()) + SESSION_SECONDS
            response = redirect("/")
            response.set_cookie(COOKIE, f"{expires}.{_signature(expires)}", max_age=SESSION_SECONDS, httponly=True,
                                samesite="Lax", secure=request.headers.get("X-Forwarded-Proto") == "https" or request.is_secure)
            return response
        _failures[client] = recent + [time.time()]
        error = '<p class="err">That is not the password.</p>'
    return LOGIN_PAGE.format(error=error), (401 if error else 200)


@app.get("/")
def index():
    return render_template("index.html", local_actions=demo_actions_on())


@app.get("/api/live")
def live():
    """Read current scored fleet data and audit summaries from the operator API."""
    get = app.config.get("LIVE_API_GET", live_api_get)
    try:
        summary = get("/summary", {"hours": 24})
        alerts = get("/alerts", {"status": "PENDING_APPROVAL", "limit": 20})
        levels = {level: get("/scores", {"level": level, "top": 15})
                  for level in ("row", "col", "bank")}
        return jsonify(summary=summary, pending=alerts, levels=levels)
    except (ConnectionError, TimeoutError):
        return jsonify(error="Live fleet data is unavailable. Check the API configuration and credentials."), 503


@app.get("/api/live/approvals")
def live_approvals():
    """Poll pending approvals without reloading the complete fleet summary."""
    get = app.config.get("LIVE_API_GET", live_api_get)
    try:
        response = jsonify(get("/alerts", {"status": "PENDING_APPROVAL", "limit": 20}))
        response.headers["Cache-Control"] = "no-store"
        return response
    except (ConnectionError, TimeoutError):
        return jsonify(error="Live approval updates are unavailable."), 503


@app.post("/api/live/decision")
def live_decision():
    """Approve or reject a pending DEMO bank request. Real fleet requests stay with the signed operator dashboard."""
    if not demo_actions_on():
        return jsonify(error="Live decisions are not enabled for this copy."), 403
    if not same_origin():
        return jsonify(error="Decisions require a same-origin request."), 403
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or set(body) - {"entity_id", "event_time", "decision", "note"}:
        return jsonify(error="Send entity_id, event_time and decision."), 400
    entity_id, event_time, decision = (body.get(k) for k in ("entity_id", "event_time", "decision"))
    if not (isinstance(entity_id, str) and re.fullmatch(r"demo-bank-[A-Za-z0-9_-]{1,128}", entity_id)):
        return jsonify(error="Only demo bank requests can be decided here."), 403
    if not isinstance(event_time, str) or decision not in ("approve", "reject"):
        return jsonify(error="Send entity_id, event_time and decision approve or reject."), 400
    payload = {"entity_id": entity_id, "event_time": event_time, "decision": decision,
               "approver": "demo-app", "note": "decided in the hosted demo app"}
    if not local_action_mode():
        if _recent("calls") >= _limit("DEMO_MAX_CALLS_PER_HOUR", 120):
            return jsonify(error="The hourly demo limit is used up. Try again later."), 429
        _usage["calls"].append(time.time())
    try:
        status, result = app.config.get("DEMO_DECISION_SEND", signed_decision)(payload)
    except (ConnectionError, TimeoutError):
        return jsonify(error="Decision outcome unknown. Check live approvals before retrying."), 503
    return jsonify(result), status


@app.post("/api/bank-score")
def bank_score():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send bank features as JSON."), 400
    transport = app.config.get("BANK_PREDICTOR", api_transport)
    try:
        return jsonify(score_bank(body.get("features"), transport))
    except InvalidPrediction:
        return jsonify(error="Prediction service returned an invalid response."), 502
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except (ConnectionError, TimeoutError):
        return jsonify(error="Prediction service is unavailable; retry the same snapshot."), 503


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


@app.post("/api/replay")
def replay():
    """Score every replay with its AWS model, keeping simulated outcomes and bank approvals."""
    body = request.get_json(silent=True)
    snapshots = body.get("snapshots") if isinstance(body, dict) else None
    if not isinstance(snapshots, list) or len(snapshots) > 100:
        return jsonify(error="Send up to 100 scenario snapshots."), 400
    for snapshot in snapshots:
        if not isinstance(snapshot, dict):
            return jsonify(error="Each snapshot needs a scenario and an hour."), 400
        scenario, hour = snapshot.get("scenario"), snapshot.get("hour")
        if (not isinstance(scenario, str) or scenario not in SCENARIOS
                or type(hour) is not int or not 0 <= hour < 6):
            return jsonify(error="Unknown scenario or invalid replay hour."), 400

    action_mode = demo_actions_on()
    # Older clients sent row/column score-only requests without observation identities. Keep those advisory;
    # the updated browser supplies identities for all levels. Partial identities must fail before any side effects.
    action_snapshots = [(index, snapshot) for index, snapshot in enumerate(snapshots) if action_mode and (
        SCENARIOS[snapshot["scenario"]][0] == "bank"
        or any(key in snapshot for key in ("entity_id", "server_id", "event_time")))]
    action_payloads = {}
    if action_snapshots:
        if not same_origin():
            return jsonify(error="Demo actions require a same-origin request."), 403
        if not local_action_mode() and not hosted_budget_ok(len(action_snapshots)):
            return jsonify(error="The hourly demo limit is used up. Try again later."), 429
        if sum(SCENARIOS[s["scenario"]][0] == "bank" for _, s in action_snapshots) > 1:
            return jsonify(error="Run one live bank scenario at a time."), 400
        try:
            for index, snapshot in action_snapshots:
                level = SCENARIOS[snapshot["scenario"]][0]
                model_level = "col" if level == "column" else level
                action_payloads[index] = build_request(
                    snapshot.get("entity_id"), snapshot.get("server_id"), snapshot.get("event_time"),
                    replay_features(snapshot["scenario"], snapshot["hour"]), level=model_level)
        except ValueError:
            return jsonify(error="Invalid demo observation."), 400

    readings = []
    transport = app.config.get("MODEL_PREDICTOR", app.config.get("BANK_PREDICTOR", api_transport))
    for index, snapshot in enumerate(snapshots):
        scenario, hour = snapshot["scenario"], snapshot["hour"]
        level, _, ends_in_failure = SCENARIOS[scenario]
        model_level = "col" if level == "column" else level
        try:
            features = replay_features(scenario, hour)
            if index in action_payloads:
                payload = action_payloads[index]
                _usage["calls"].append(time.time())
                status, result = app.config.get("DEMO_ACTION_SEND", signed_demo_action)(payload)
                if status == 202:
                    _usage["starts"].append(time.time())
                if status == 409:
                    return jsonify(error="Workflow already exists for this observation. Check live approvals."), 409
                if not isinstance(result, dict):
                    raise InvalidPrediction("Invalid action response")
                if status not in (200, 202) or (status == 202 and result.get("status") != "STARTED"):
                    return jsonify(error="Action status is unknown. Check live approvals before retrying."), 503
                version = result.get("model_version")
                if isinstance(version, str) and version.isdigit():
                    version = int(version)
                candidate = dict(result, model_version=version)
                candidate.setdefault("level", model_level)  # older bank action responses did not include level
                prediction = score_model(model_level, features, lambda _: candidate)
                if prediction["alert"] != (status == 202):
                    raise InvalidPrediction("Inconsistent action response")
                if (status == 202 and model_level != "bank"
                        and (not isinstance(result.get("execution_arn"), str) or not result["execution_arn"])):
                    raise InvalidPrediction("Missing workflow execution receipt")
            else:
                prediction = score_model(model_level, features, transport)
        except InvalidPrediction:
            return jsonify(error="Invalid prediction or action response. Check live approvals before retrying."), 502
        except (ConnectionError, TimeoutError):
            return jsonify(error="Prediction request unavailable or outcome unknown. Check live approvals before retrying."), 503
        finished = hour == 5
        reading = {"level": level, "score": prediction["score"], "threshold": prediction["threshold"],
                   "finished": finished, "failure": finished and ends_in_failure, "source": "aws",
                   "model_version": prediction["model_version"]}
        if index in action_payloads:
            reading["action_status"] = "STARTED" if status == 202 else "BELOW_THRESHOLD"
            if status == 202 and result.get("execution_arn"):
                reading["execution_arn"] = result["execution_arn"]
        elif scenario == "bank":
            reading["action_status"] = "SIMULATED"
        readings.append(reading)
    return jsonify(readings=readings)
