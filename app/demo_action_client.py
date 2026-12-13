"""Prepare demo-only requests for the signed operator dashboard."""

import re
from datetime import datetime

if __package__:
    from .bank_scoring import bank_payload
else:
    from bank_scoring import bank_payload


def build_request(entity_id, server_id, event_time, features):
    for value, prefix in ((entity_id, "demo-bank-"), (server_id, "demo-server-")):
        if not isinstance(value, str) or not re.fullmatch(re.escape(prefix) + r"[A-Za-z0-9_-]{1,128}", value):
            raise ValueError(f"Use a {prefix} identifier followed by letters, numbers, _ or -.")
    try:
        parsed = datetime.strptime(event_time, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError) as error:
        raise ValueError("Use a UTC observation time such as 2026-12-12T12:00:00Z.") from error
    if parsed.strftime("%Y-%m-%dT%H:%M:%SZ") != event_time:
        raise ValueError("Use a UTC observation time such as 2026-12-12T12:00:00Z.")
    return {"entity_id": entity_id, "server_id": server_id, "event_time": event_time,
            "features": bank_payload(features)["features"]}


def submit_demo_action(call, *, signed, entity_id, server_id, event_time, features):
    """Only submit through the signed operator client, never from unsigned testing mode."""
    if not signed:
        raise ValueError("An individually signed AWS request is required.")
    body = build_request(entity_id, server_id, event_time, features)
    return call("POST", "/demo/actions", body=body)
