"""Prepare demo-only requests for the signed operator dashboard."""

import re
import json
import logging
import os
from datetime import datetime
from urllib.parse import urlsplit

from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import BotoCoreError
from botocore.httpsession import URLLib3Session
from botocore.session import get_session

if __package__:
    from .bank_scoring import MODEL_FEATURES, model_payload
else:
    from bank_scoring import MODEL_FEATURES, model_payload


def build_request(entity_id, server_id, event_time, features, *, level="bank"):
    if level not in MODEL_FEATURES:
        raise ValueError("Choose bank, row or col.")
    for value, prefix in ((entity_id, f"demo-{level}-"), (server_id, "demo-server-")):
        if not isinstance(value, str) or not re.fullmatch(re.escape(prefix) + r"[A-Za-z0-9_-]{1,128}", value):
            raise ValueError(f"Use a {prefix} identifier followed by letters, numbers, _ or -.")
    try:
        parsed = datetime.strptime(event_time, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError) as error:
        raise ValueError("Use a UTC observation time such as 2026-12-12T12:00:00Z.") from error
    if parsed.strftime("%Y-%m-%dT%H:%M:%SZ") != event_time:
        raise ValueError("Use a UTC observation time such as 2026-12-12T12:00:00Z.")
    return {"entity_id": entity_id, "server_id": server_id, "event_time": event_time,
            "features": model_payload(level, features)["features"]}


def submit_demo_action(call, *, signed, entity_id, server_id, event_time, features):
    """Only submit through the signed operator client, never from unsigned testing mode."""
    if not signed:
        raise ValueError("An individually signed AWS request is required.")
    body = build_request(entity_id, server_id, event_time, features)
    return call("POST", "/demo/actions", body=body)


def _signed_post(route, body, *, label, conflict, url=None, session=None, http=None):
    """Sign and send one JSON POST to a fixed route of the operator API; returns (status, dict)."""
    url = url or os.environ.get("PANIC_API_URL", "")
    try:
        parts = urlsplit(url)
        valid_host = re.fullmatch(r"[a-z0-9]+\.execute-api\.us-east-1\.amazonaws\.com", parts.hostname or "")
        if (parts.scheme != "https" or not valid_host or parts.port not in (None, 443)
                or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/")):
            raise ValueError("invalid API URL")
    except ValueError as error:
        raise ConnectionError(f"{label} API is not configured.") from error
    try:
        credentials = (session or get_session()).get_credentials()
        if credentials is None:
            raise ConnectionError(f"{label} credentials are unavailable.")
        payload = json.dumps(body, allow_nan=False, separators=(",", ":")).encode("utf-8")
        request = AWSRequest(method="POST", url=f"{url.rstrip('/')}{route}", data=payload,
                             headers={"Content-Type": "application/json"})
        SigV4Auth(credentials.get_frozen_credentials(), "execute-api", "us-east-1").add_auth(request)
        response = (http or URLLib3Session(timeout=30)).send(request.prepare())
        if response.status_code == 409:
            return 409, {"error": conflict}
        if response.status_code not in (200, 202):
            # The browser only sees a generic 503; keep the real upstream status and its short error text in the server log.
            logging.getLogger(__name__).warning("%s %s returned HTTP %s: %.200s", label, route, response.status_code,
                                                response.content)
            raise ConnectionError(f"{label} request unavailable or outcome unknown.")
        result = json.loads(response.content)
        if not isinstance(result, dict):
            raise ConnectionError(f"Invalid {label.lower()} response.")
        return response.status_code, result
    except (BotoCoreError, OSError, ValueError, UnicodeError) as error:
        logging.getLogger(__name__).warning("%s %s failed before a response: %r", label, route, error)
        raise ConnectionError(f"{label} request unavailable or outcome unknown.") from error


def signed_demo_action(body, *, url=None, session=None, http=None):
    """Submit one validated observation to the IAM-signed demo-action route."""
    return _signed_post("/demo/actions", body, label="Demo action", url=url, session=session, http=http,
                        conflict="This observation already has a workflow. Check live approvals before retrying.")


def signed_decision(body, *, url=None, session=None, http=None):
    """Record an approve or reject decision on one pending request, signed as the server's AWS identity."""
    return _signed_post("/decisions", body, label="Decision", url=url, session=session, http=http,
                        conflict="This request expired or was already decided. Refresh live approvals.")
