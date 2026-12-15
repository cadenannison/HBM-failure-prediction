"""PANIC control room: a Streamlit dashboard over the PANIC API (API Gateway, IAM-authenticated).

Run on a laptop that has the `panic` AWS profile:
    pip install streamlit requests boto3 pandas
    $env:PANIC_API_URL = "https://<api-id>.execute-api.us-east-1.amazonaws.com"
    streamlit run app/dashboard.py

Every request is signed with your AWS credentials (SigV4), so only people with IAM access to the API can
see the fleet or approve an action, and the audit log records who approved.
"""
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlencode

import pandas as pd
import requests
import streamlit as st

from demo_action_client import submit_demo_action

API = os.environ.get("PANIC_API_URL", "").rstrip("/")
PROFILE = os.environ.get("PANIC_PROFILE", "panic")
REGION = "us-east-1"
SIGN = os.environ.get("PANIC_NO_SIGN") != "1"  # unsigned only for local testing against a fake API

st.set_page_config(page_title="PANIC control room", page_icon="🧠", layout="wide")


@st.cache_resource
def credentials():
    import boto3
    return boto3.Session(profile_name=PROFILE, region_name=REGION).get_credentials()


def signing_problem():
    """Why this machine can't sign requests as PROFILE, or None if it can."""
    try:
        creds = credentials()
    except Exception as e:  # unknown profile, expired login, missing botocore[crt], ...
        return f"{type(e).__name__}: {e}"
    return None if creds else f"No credentials found for AWS profile `{PROFILE}`."


def call(method, path, params=None, body=None):
    url = f"{API}{path}" + (f"?{urlencode(params)}" if params else "")
    data = json.dumps(body) if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    if SIGN:
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        req = AWSRequest(method=method, url=url, data=data, headers=headers)
        SigV4Auth(credentials().get_frozen_credentials(), "execute-api", REGION).add_auth(req)
        headers = dict(req.headers)
    resp = requests.request(method, url, headers=headers, data=data, timeout=60)
    try:
        return resp.status_code, resp.json()
    except ValueError:
        return resp.status_code, {"error": resp.text}


@st.cache_data(ttl=30, show_spinner=False)
def get(path, **params):
    return call("GET", path, params or None)


LEVEL_NAME = {"row": "Row", "col": "Column", "bank": "Bank"}

st.title("PANIC control room")
st.caption("Predictive Anomaly Notification for Interposer Components · HBM failure risk across the fleet, scored hourly")
if not API:
    st.error("Set PANIC_API_URL to the API Gateway URL, then restart.")
    st.stop()
with st.sidebar:
    st.subheader("Connection")
    st.code(API, language=None)
    st.caption(f"Signed as AWS profile `{PROFILE}`" if SIGN else "Unsigned (local test)")
    if st.button("Refresh now", width="stretch"):
        st.cache_data.clear()
        st.rerun()

if SIGN and (problem := signing_problem()):
    st.error(f"Can't sign requests as AWS profile `{PROFILE}`. {problem}")
    if "botocore[crt]" in problem:
        st.info('Fix: run `python -m pip install "botocore[crt]"`, then stop the dashboard (Ctrl+C) and start it again.')
    else:
        st.info(f"Check that `aws sts get-caller-identity --profile {PROFILE}` works in a terminal. "
                "If your sign-in expired, sign in again, then press Refresh.")
    st.stop()

if os.environ.get("PANIC_DEMO_ACTIONS") == "1":
    with st.expander("Demo bank action (experimental)"):
        st.caption("This uses your AWS login. If configured, a high score starts an approval and can send an SNS notification.")
        st.caption("Only demo bank and server identifiers are accepted. Retrying the same bank and time will not start a second action.")
        example = {"peak_power": 1.036, "aver_power": 1.035, "temp": 0.993,
                   "ce_row": 1, "ce_col": 1, "ce_cell": 3,
                   "uer_row": 0, "uer_col": 0, "uer_cell": 0,
                   "ueo_row": 0, "ueo_col": 0, "ueo_cell": 0,
                   "all_row": 1, "all_col": 1, "all_cell": 3, "sid_0": 1, "sid_1": 0}
        with st.form("demo-bank-action"):
            bank_id = st.text_input("Demo bank", value="demo-bank-01")
            server_id = st.text_input("Demo server", value="demo-server-01")
            default_time = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            event_time = st.text_input("Observation time (UTC)", value=default_time.strftime("%Y-%m-%dT%H:%M:%SZ"))
            raw_features = st.text_area("Bank features (JSON)", value=json.dumps(example, indent=2), height=250)
            submitted = st.form_submit_button("Score and request demo action", disabled=not SIGN)
        if not SIGN:
            st.warning("Demo actions require an individually signed AWS request.")
        if submitted:
            try:
                code, result = submit_demo_action(call, signed=SIGN, entity_id=bank_id, server_id=server_id,
                                                  event_time=event_time, features=json.loads(raw_features))
                if code == 202:
                    st.success("Action started. Refresh the pending approvals list after the workflow records it.")
                    st.cache_data.clear()
                elif code == 200 and result.get("alert") is False:
                    st.info("The bank score was below the threshold; no action was started.")
                else:
                    st.error(f"Demo action failed ({code}): {result.get('error', 'unknown error')}")
            except (ValueError, requests.RequestException) as error:
                st.error(f"Demo action could not be submitted: {error}")

code, summary = get("/summary", hours=24)
if code != 200:
    st.error(f"API error {code}: {summary}")
    st.stop()
counts = summary.get("status_counts", {})
timeline = pd.DataFrame(summary.get("timeline", []))

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Waiting for approval", counts.get("PENDING_APPROVAL", 0))
k2.metric("Auto-actioned (rows, columns)", counts.get("AUTO_ACTIONED", 0))
k3.metric("Banks isolated (approved)", counts.get("APPROVED_ACTIONED", 0))
k4.metric("Kept in service", counts.get("REJECTED", 0) + counts.get("EXPIRED", 0))
k5.metric("Alerts, last 24 scored hours", int(timeline["alerts"].sum()) if not timeline.empty else 0)

st.subheader("Waiting for you")
code, pending = get("/alerts", status="PENDING_APPROVAL")
items = pending.get("items", []) if code == 200 else None
if items is None:
    st.error(f"Could not load pending approvals (HTTP {code}): {pending.get('error', 'API unavailable')}")
elif not items:
    st.success("Nothing is waiting for a decision.")
for it in items or []:
    with st.container(border=True):
        left, mid, right = st.columns([5, 3, 3])
        left.markdown(f"**Bank** `{it['entity_id']}`  \nServer `{it.get('server_id', '')}` · telemetry {it['event_time']}")
        mid.metric("Risk score", f"{float(it['score']):.3f}", f"threshold {it.get('threshold', '')}", delta_color="off")
        note = right.text_input("Note for the audit log", key=f"note-{it['entity_id']}-{it['event_time']}",
                                placeholder="why you decided")
        b1, b2 = right.columns(2)
        for col, decision, label in ((b1, "approve", "Approve isolation"), (b2, "reject", "Keep in service")):
            if col.button(label, key=f"{decision}-{it['entity_id']}-{it['event_time']}", width="stretch",
                          type="primary" if decision == "approve" else "secondary"):
                rc, res = call("POST", "/decisions", body={"entity_id": it["entity_id"], "event_time": it["event_time"],
                                                          "decision": decision, "approver": "dashboard", "note": note})
                if rc == 200:
                    st.toast(f"{decision.title()}d by {res.get('approver')}")
                    st.cache_data.clear()
                    st.rerun()
                else:
                    st.error(f"{rc}: {res}")

left, right = st.columns([3, 2])
with left:
    st.subheader("Alerts per scored hour")
    if timeline.empty:
        st.info("No scored hours yet.")
    else:
        chart = timeline.pivot_table(index="hour", columns="level", values="alerts", aggfunc="sum").fillna(0)
        chart = chart.rename(columns=LEVEL_NAME)
        st.bar_chart(chart, stack=True)
with right:
    st.subheader("Servers with the most actions")
    servers = pd.DataFrame(summary.get("servers_with_actions", []), columns=["server", "actions"])
    if servers.empty:
        st.info("No actions yet.")
    else:
        st.bar_chart(servers.set_index("server"), horizontal=True)

st.subheader("Riskiest parts in the latest hour")
level = st.radio("Level", ["row", "col", "bank"], format_func=LEVEL_NAME.get, horizontal=True)
code, top = get("/scores", level=level, top=15)
if code == 200 and top.get("items"):
    df = pd.DataFrame(top["items"])
    df["score"] = df["score"].astype(float)
    st.caption(f"Telemetry hour {top['hour']}; an alert fires at {df['threshold'].iloc[0]} or above")
    st.dataframe(df[["entity_id", "server_id", "score", "alert"]], hide_index=True, width="stretch",
                 column_config={"score": st.column_config.ProgressColumn("Risk score", min_value=0.0, max_value=1.0, format="%.3f"),
                                "alert": st.column_config.CheckboxColumn("Alert")})

st.subheader("Audit log")
code, log = get("/alerts", status="ALL", limit=200)
if code == 200 and log.get("items"):
    df = pd.DataFrame(log["items"])
    cols = [c for c in ["event_time", "level", "status", "score", "entity_id", "action", "decided_by", "note", "model_version"] if c in df]
    st.dataframe(df[cols], hide_index=True, width="stretch")
