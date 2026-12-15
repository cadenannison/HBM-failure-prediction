"""Test the read-only live approval polling boundary."""
from app.app import app


def test_live_approval_poll_reads_only_pending_alerts():
    calls = []

    def get(path, params):
        calls.append((path, params))
        return {"items": [], "count": 0}

    app.config["LIVE_API_GET"] = get
    try:
        response = app.test_client().get("/api/live/approvals")
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert calls == [("/alerts", {"status": "PENDING_APPROVAL", "limit": 20})]
    finally:
        app.config.pop("LIVE_API_GET", None)


def test_live_approval_poll_reports_unavailable():
    def fail(path, params):
        raise ConnectionError("unavailable")

    app.config["LIVE_API_GET"] = fail
    try:
        response = app.test_client().get("/api/live/approvals")
        assert response.status_code == 503
        assert "unavailable" in response.get_json()["error"]
    finally:
        app.config.pop("LIVE_API_GET", None)


def test_every_live_approval_element_the_script_uses_exists_in_the_page():
    """The decision dialog is driven by fleet.js; a renamed id would silently break the demo's approval step."""
    import re
    from conftest import ROOT
    script = (ROOT / "app/static/fleet.js").read_text(encoding="utf-8")
    page = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    used = set(re.findall(r"byId\('(live-approval-[a-z-]+)'\)", script)) | set(
        re.findall(r"'(live-approval-[a-z-]+)'", script))
    assert {"live-approval-approve", "live-approval-reject", "live-approval-close", "live-approval-status"} <= used
    missing = sorted(i for i in used if f'id="{i}"' not in page)
    assert not missing, f"fleet.js uses ids the page does not define: {missing}"
    # Real fleet requests stay view-only: the decide buttons start hidden and only demo requests reveal them.
    assert re.search(r'id="live-approval-approve"[^>]*\bhidden\b', page)
    assert re.search(r'id="live-approval-reject"[^>]*\bhidden\b', page)
    assert "startsWith('demo-bank-')" in script


def test_a_recorded_decision_updates_only_the_replay_tile_that_started_it():
    from conftest import ROOT
    script = (ROOT / "app/static/fleet.js").read_text(encoding="utf-8")
    body = script[script.index("function applyLiveDecision"):script.index("async function decideLive")]
    assert "run.observationId" in body and "startsWith(`demo-bank-${run.observationId}-`)" in body
    assert "recorded in AWS" in body and "simulated" in body  # the log says what is real and what is simulated
    assert "if (recorded) applyLiveDecision(item, decision);" in script  # only after AWS accepted the decision
