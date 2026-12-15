"""Validate model snapshots and the prediction API's responses for all three levels."""

import math
import json
import logging
import os
import re
from urllib.parse import urlsplit
from urllib.parse import urlencode

from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import BotoCoreError
from botocore.httpsession import URLLib3Session
from botocore.session import get_session


BANK_FEATURES = (
    "peak_power", "aver_power", "temp", "ce_row", "ce_col", "ce_cell",
    "uer_row", "uer_col", "uer_cell", "ueo_row", "ueo_col", "ueo_cell",
    "all_row", "all_col", "all_cell", "sid_0", "sid_1",
)
MODEL_FEATURES = {"bank": BANK_FEATURES}
for _level in ("row", "col"):
    MODEL_FEATURES[_level] = BANK_FEATURES + ("numtype",) + tuple(
        f"{kind}_{_level}_cell_number" for kind in ("ce", "uer", "ueo", "all")
    )


class InvalidPrediction(ValueError):
    """The prediction service returned a response that cannot be used."""


def live_api_get(path, params, *, url=None, session=None, http=None):
    """Read a fixed operator API route using server-side AWS credentials."""
    url = url or os.environ.get("PANIC_API_URL", "")
    try:
        parts = urlsplit(url)
        host = re.fullmatch(r"[a-z0-9]+\.execute-api\.us-east-1\.amazonaws\.com", parts.hostname or "")
        if (parts.scheme != "https" or not host or parts.port not in (None, 443)
                or parts.username or parts.password or parts.query or parts.fragment
                or parts.path not in ("", "/") or path not in ("/scores", "/summary", "/alerts")):
            raise ValueError("invalid API URL")
    except ValueError as error:
        raise ConnectionError("Operator API is not configured.") from error
    try:
        session = session or get_session()
        credentials = session.get_credentials()
        if credentials is None:
            raise ConnectionError("Operator API credentials are unavailable.")
        request = AWSRequest(method="GET", url=f"{url.rstrip('/')}{path}?{urlencode(params)}")
        SigV4Auth(credentials.get_frozen_credentials(), "execute-api", "us-east-1").add_auth(request)
        response = (http or URLLib3Session(timeout=30)).send(request.prepare())
        if response.status_code != 200:
            raise ConnectionError("Operator API is unavailable.")
        result = json.loads(response.content)
        if not isinstance(result, dict):
            raise ConnectionError("Operator API returned invalid data.")
        return result
    except (BotoCoreError, OSError, ValueError, UnicodeError) as error:
        raise ConnectionError("Operator API is unavailable.") from error


def bank_payload(features):
    """Build the existing prediction API payload without replay labels."""
    return model_payload("bank", features)


def model_payload(level, features):
    """Build a level-specific payload with exactly the trained model inputs."""
    if level not in MODEL_FEATURES:
        raise ValueError("Choose bank, row or col.")
    names = MODEL_FEATURES[level]
    if not isinstance(features, dict) or set(features) != set(names):
        raise ValueError(f"Provide exactly the {level} model's feature fields.")
    for name, value in features.items():
        try:
            valid = type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError(f"{name} must be a finite number.")
        if name in {"peak_power", "aver_power", "temp"}:
            if not 0 <= value <= 20:
                raise ValueError(f"{name} must be between 0 and 20.")
        elif value < 0 or value != int(value):
            raise ValueError(f"{name} must be a whole number >= 0.")
    return {"level": level, "features": {name: features[name] for name in names}}


def score_bank(features, transport):
    """Call an injected transport and validate its prediction before returning it."""
    return score_model("bank", features, transport)


def score_model(level, features, transport):
    """Reject mismatched levels or invalid scores before the replay can advance."""
    result = transport(model_payload(level, features))
    message = f"Invalid {level} prediction response."
    if not isinstance(result, dict) or result.get("level") != level:
        raise InvalidPrediction(message)
    score, threshold, alert, version = (result.get(key) for key in ("score", "threshold", "alert", "model_version"))
    for value in (score, threshold):
        try:
            valid = type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1
        except OverflowError:
            valid = False
        if not valid:
            raise InvalidPrediction(message)
    if type(alert) is not bool or alert != (score >= threshold) or type(version) is not int or version < 1:
        raise InvalidPrediction(message)
    return {"level": level, "score": score, "threshold": threshold, "alert": alert, "model_version": version}


def api_transport(payload, *, url=None, session=None, http=None):
    """Sign and send an on-demand request without exposing credentials to the browser."""
    url = url or os.environ.get("PANIC_PREDICTION_URL", "")
    try:
        parts = urlsplit(url)
        allowed_host = re.fullmatch(r"[a-z0-9]+\.execute-api\.us-east-1\.amazonaws\.com", parts.hostname or "")
        if (parts.scheme != "https" or not allowed_host or parts.port not in (None, 443)
                or parts.username or parts.password or parts.query or parts.fragment
                or not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)?predict", parts.path)):
            raise ValueError("invalid prediction URL")
    except ValueError as error:
        raise ConnectionError("Prediction endpoint is not configured.") from error

    try:
        session = session or get_session()
        credentials = session.get_credentials()
        if credentials is None:
            raise ConnectionError("Prediction credentials are unavailable.")
        body = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode("utf-8")
        request = AWSRequest(method="POST", url=url, data=body, headers={"Content-Type": "application/json"})
        SigV4Auth(credentials.get_frozen_credentials(), "execute-api", "us-east-1").add_auth(request)
        response = (http or URLLib3Session(timeout=30)).send(request.prepare())
        if response.status_code != 200:
            logging.getLogger(__name__).warning("Prediction route returned HTTP %s: %.200s", response.status_code,
                                                response.content)
            raise ConnectionError("Prediction endpoint is unavailable.")
        try:
            return json.loads(response.content)
        except (ValueError, UnicodeError) as error:
            raise InvalidPrediction("Invalid prediction response.") from error
    except (BotoCoreError, OSError) as error:
        logging.getLogger(__name__).warning("Prediction request failed before a response: %r", error)
        raise ConnectionError("Prediction endpoint is unavailable.") from error
