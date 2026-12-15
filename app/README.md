# PANIC fleet simulator

Run from the repository root with Python 3.12.

```powershell
python -m pip install -r app/requirements.txt
python -m flask --app app/app.py run --port 5050
```

Open `http://127.0.0.1:5050`. The existing Streamlit operator dashboard is in `dashboard.py`.

To approve a **real pending bank request**, use the separate operator dashboard on a computer with the operator's own AWS profile. In PowerShell, from the repository root:

```powershell
$env:PANIC_API_URL = "https://voglyl9mih.execute-api.us-east-1.amazonaws.com"
$env:PANIC_PROFILE = "panic"
python -m streamlit run app/dashboard.py
```

The dashboard also needs Streamlit, requests, boto3, pandas, and `botocore[crt]` in its Python environment. In **Waiting for you**, review the bank and choose **Approve isolation** or **Keep in service**. The request is signed as the active profile; a failed API request is shown as an error, not an empty approvals list. Its recorded actions do not control real hardware. The Flask rehearsal's approval modal remains simulated and does not send an AWS decision.

## Rehearse the demo

1. Select a server, choose **Bank**, then click **Inject failure**.
2. Use **Step +1h** to advance on cue, or choose a playback speed. Bank, row and column scores come from their respective models through the configured AWS prediction API and may or may not cross their thresholds.
3. When the bank crosses its threshold, the rehearsal pauses and an approval dialog appears. Approve isolation or keep the bank in service, then step through the sixth hour to see how the decision affects the simulated outcome. The event log distinguishes warning lead time from successful mitigation.
4. Try **Row** or **Column**. With action mode enabled, an above-threshold score starts the existing automatic AWS workflow; otherwise the action is simulated. **Surprise me** also includes low-error and temporary-spike input traces; model results determine whether these become misses or false alarms. **Reset session** clears the rehearsal.

Every replay sends synthetic feature snapshots through its AWS model; if prediction is unavailable the replay stops rather than using a fake score. The app maps the displayed **Column** type to API level `col`, includes each model's full input schema, and displays the returned score, threshold and version. In the explicitly enabled action mode below, all types use the demo-action Lambda to score the snapshot and start the existing `panic-actions` workflow above threshold. Row and column actions are recorded automatically; bank actions wait for approval. A workflow-start response stops that replay. For row/column the tile turns **Action taken** and the simulated saving is counted once, because those actions are automatic; for a bank it checks approvals. A start confirms execution start, not workflow completion or hardware repair. Without action mode, replays use the side-effect-free prediction route and simulate their actions. Playback state and the rehearsal log stay in the browser session. An estimated avoided cost uses the illustrative assumption in `docs/cost.md`. An AWS-confirmed bank approval, or a started row/column workflow, adds $65K once for its matching replay in the current session; a bank rejection or a failed decision adds nothing.

## Hosting and AWS integration

The live fleet section reads the existing IAM-signed operator API. Set `PANIC_API_URL` to the API Gateway base URL (without a path), and provide server-side AWS credentials permitted to invoke `GET /summary`, `GET /alerts` and `GET /scores`. Locally, `AWS_PROFILE=panic` selects the profile. It displays the latest model scores, action counts and pending approvals; the hourly source telemetry is simulated. If the API is unavailable, the page reports an error instead of substituting replay data.

The page polls pending live approvals every 30 seconds and opens a view-only notice when it observes a new request. Network failures or the polling interval can delay notices; real approval or rejection still requires the signed operator dashboard.

### Real action workflows from the local demo

The existing `POST /demo/actions` Lambda is enabled by `demo_actions_enabled = true` in the effective Terraform configuration. Apply the reviewed row/column extension before deploying the updated browser. Start Flask on loopback using an operator's own signed AWS profile, the `PANIC_API_URL` base URL, and `PANIC_LOCAL_DEMO_ACTIONS=1`. Each observation is re-scored with its own model; no browser-supplied score is accepted. Above threshold, the existing `panic-actions` workflow routes `row` to `RetireRow`, `col` to `OfflineColumnPages`, or `bank` to `RequestApproval`. Row/column branches write `AUTO_ACTIONED` records in `panic-audit`; the bank branch records a pending request and can email confirmed SNS recipients. These states record intended actions and do not control hardware. The app reports execution start, not completion or email delivery. A retry uses the same observation identity; if a request times out or says it already exists, inspect the workflow and audit before retrying.

Local action mode works only for same-origin requests to a loopback Flask server. A hosted copy can run the same real workflows behind one shared demo password; see **Hosted demo with a password** below. Row/column need no approval dialog. The browser labels a row/column execution start separately from a simulated hardware action. Workflow progress and final audit entries are verified in AWS.

Restrict access to the deployed app before configuring AWS credentials and the live API: visitors can see the data accessible to the server identity. On Vercel, configure runtime credentials securely for the server, not in browser assets or checked-in files. The local `panic` profile does not automatically exist in Vercel. This read-only panel does not approve or reject actions; the hosted demo's pending list can decide demo requests only, as described below.

### Hosted demo with a password

For the class demo, a hosted copy puts one shared password in front of everything and then performs real actions with a demo-only AWS identity. This is a convenience, not operator authentication: everyone who knows the password acts as the same identity, and the audit log records that identity as the approver.

Set these on the host (Vercel project settings, never in a tracked file):

| Variable | Purpose |
| --- | --- |
| `DEMO_PASSWORD` | Required. A long passphrase. A copy with AWS settings and no password refuses every non-loopback request instead of serving open. Changing it signs everyone out. |
| `PANIC_HOSTED_DEMO_ACTIONS=1` | Turns on real workflows for all three types and bank demo decisions for signed-in visitors. Without it a hosted copy only scores. |
| `PANIC_API_URL`, `PANIC_PREDICTION_URL` | The operator API base URL and the `/predict` URL (`tf.ps1 output`). |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | An access key for `panic-demo-app`, the IAM user Terraform creates when `demo_actions_enabled = true`. Never a person's profile. See below to make the key; the pause/teardown switch deletes the user. |
| `DEMO_MAX_STARTS_PER_HOUR` (default 6), `DEMO_MAX_CALLS_PER_HOUR` (default 120) | Shared caps across all workflow types. A batch reserves capacity for every possible workflow before sending any action requests. Bank workflows can email subscribers; row/column workflows do not send those approval emails. |

What the hosted copy can do: show live data, start real workflows for bank, row and column replays, and approve or reject a pending bank request **whose ID starts with `demo-bank-`**. Row and column workflows run automatically. A new pending bank request opens a decision dialog by itself (Approve isolation, Keep in service, or Decide later); a request you postpone stays in the pending list with a **Review and decide** button until it is decided, and the next waiting request opens after each decision. Real fleet requests appear as view-only cards. It refuses decisions for real fleet banks (the signed operator dashboard still handles those) and ignores any approver the browser sends. The caps and sign-in throttle count per server process, so on serverless hosting they are best effort, not exact.

Before it works: a person applies the reviewed Terraform with `demo_actions_enabled = true` and `demo_endpoint = true`, and `alert_emails` is set with each address having confirmed its AWS email. Then make the demo user's key by hand (the secret appears once; paste it into Vercel, not a file or chat):

```powershell
aws iam create-access-key --user-name panic-demo-app --profile panic
```

Afterwards, deactivate or delete the key (`aws iam delete-access-key`) or run the teardown with `demo_actions_enabled = false`. Use the app as a visitor to check: the login page appears, a wrong password is refused, a bank replay shows `STARTED`, an email arrives, and Approve in the pending list records the decision.

For a Vercel preview, set the repository project's Root Directory to `app` and use the Flask framework preset. The Python entry point is `app.py`, and browser assets are under `static/` (served by Flask at `/assets/`). Do not move them into `public/`: Vercel serves that folder from its CDN without the password.

The on-demand scoring route is `POST /predict` on the PANIC operator API, built by the main Terraform stack (`infra/terraform`, module `predict`) in the host account `701145280839`. It selects the endpoint, feature order and trained alert threshold for the requested level and creates no workflow executions or audit records:

| API level | Endpoint | Availability |
| --- | --- | --- |
| `bank` | `panic-bank-demo` | `demo_endpoint = true`, including while paused |
| `row` | `panic-row` | Fleet unpaused (`paused = false`) |
| `col` | `panic-col` | Fleet unpaused (`paused = false`) |

The live version and thresholds come from `terraform.tfvars`; feature orders come from the existing Feature Store schemas. Terraform retains the bank Lambda settings and supplies row/column configurations in `ADDITIONAL_MODELS`. The Lambda role can invoke exactly these three endpoints. No new endpoints are created for this change.

After review, a person applies the Terraform changes using the existing `infra/terraform/tf.ps1 apply` workflow, keeping `paused = false` for row and column scoring and `demo_endpoint = true` for bank scoring. Then redeploy the Vercel project with Root Directory `app`, keeping `PANIC_PREDICTION_URL` set to the `prediction_url` output and its existing server-side credentials and password. Deploy AWS first so the updated app can send all three levels. The URL and caller's API permission are unchanged. Verify all three scenarios as described below; no live deployment or inference was performed while implementing this change.

Replay truth should stay local to the simulator, and the browser should advance after the score returns. The existing AWS API serves saved scores and supports decisions on alerts the AWS workflow has created. Send demo bank approvals to it once scoring can create a corresponding pending AWS action. AWS credentials and request signing belong on the server, with operator authentication in front of action routes.

The separate **Bank snapshot scoring** panel accepts the feature object below. Set `PANIC_PREDICTION_URL` on the server to the `prediction_url` output, and give the server AWS credentials with permission to invoke that route. The backend validates the AWS API Gateway URL, obtains credentials from the SDK credential chain, and signs requests for `execute-api` in `us-east-1`; credentials are never sent to the browser. For local use, an authenticated `panic` profile may be selected using `AWS_PROFILE=panic`. A missing URL or unavailable API returns `503` so the same snapshot can be retried.

Snapshot scoring is advisory and does not create a workflow execution, notification, or audit entry. In default mode all replay types use the same prediction route; the opt-in action mode is separate. Restrict access to the hosted app before enabling real scoring: anyone who can use its scoring form can invoke the API with the server's credentials. Do not put credentials in browser assets or tracked files. The row/column action extension has been tested offline; it still needs AWS apply, Vercel deployment and live verification. See `docs/adr/2026-12-14-joe-multilevel-actions.md` for the workflow integration.

The separate Streamlit operator dashboard retains its bank demo-action form, hidden unless `PANIC_DEMO_ACTIONS=1`. It signs requests with the operator's own AWS profile and submits demo-only bank identities and features to `POST /demo/actions`. The existing **Waiting for you** section is where the signed operator approves or rejects a pending request.

### POST /demo/actions for all three levels

Send `entity_id`, `server_id`, `event_time` and `features`, signed for the existing route. The Lambda derives the level from the component ID: `demo-bank-<id>`, `demo-row-<id>` or `demo-col-<id>`. Server IDs must start with `demo-server-`; timestamps are UTC, and features must exactly match that level's `/predict` schema below. Extra fields, including a caller-supplied score, are rejected. Existing bank request shapes remain compatible.

Below threshold the response is HTTP 200 with `level`, `score`, `threshold`, `alert: false` and `model_version`. Above threshold it is HTTP 202 with those fields, `alert: true`, `status: "STARTED"` and `execution_arn`. Repeating an existing execution identity returns HTTP 409. Failure never falls back to a fake score or simulated workflow start.

Deploy AWS before Vercel. The demo-action Lambda now needs `ADDITIONAL_MODELS` and invocation permission for the existing row/column endpoints; Terraform supplies both. No new Vercel environment variable, workflow, endpoint or IAM role is required. Keep the existing action-mode flag enabled to run workflows. Old row/column clients without observation identity fields retain advisory prediction-only behavior during deployment; the updated browser supplies IDs for all types, and partial identities are rejected before any action is sent.

### POST /predict request contract

Send an IAM SigV4-signed JSON `POST` to the `prediction_url` output. Use the `execute-api` signing service and `us-east-1` region. The caller needs `execute-api:Invoke` on the `prediction_route_arn` output. The Flask backend signs this request using its server-side AWS credential chain.

```json
{
  "level": "bank",
  "features": {
    "peak_power": 1.036,
    "aver_power": 1.035,
    "temp": 0.993,
    "ce_row": 1,
    "ce_col": 1,
    "ce_cell": 3,
    "uer_row": 0,
    "uer_col": 0,
    "uer_cell": 0,
    "ueo_row": 0,
    "ueo_col": 0,
    "ueo_cell": 0,
    "all_row": 1,
    "all_col": 1,
    "all_cell": 3,
    "sid_0": 1,
    "sid_1": 0
  }
}
```

Use `level: "row"` or `level: "col"` to score the other models. They require the same 17 base fields above plus these five fields, in accordance with `infra/featurestore/panic-{level}-features.json`:

| Level | Extra required fields |
| --- | --- |
| `row` | `numtype`, `ce_row_cell_number`, `uer_row_cell_number`, `ueo_row_cell_number`, `all_row_cell_number` |
| `col` | `numtype`, `ce_col_cell_number`, `uer_col_cell_number`, `ueo_col_cell_number`, `all_col_cell_number` |

All fields must be present, with no extra fields. The response includes `level`, `score`, `threshold`, `alert`, and `model_version`; the level matches the request, and the threshold and version are the live ones from `terraform.tfvars`. Feature values are finite JSON numbers. For all three levels, power and temperature must be between 0 and 20; all other features, including `numtype` and the level-specific cell counts, must be whole numbers greater than or equal to zero. These rules match hourly inference and training cleaning and apply to both `/predict` and `/demo/actions`. Invalid snapshots are rejected rather than clipped or partially scored. Replay labels stay in the simulator. If a cold endpoint exceeds the request budget, the app can retry the same snapshot after a `503`. An absent endpoint also returns `503`: this includes row/col while paused and bank while `demo_endpoint = false`.

### Verify after deployment

1. Sign into the app, select **Row**, inject a failure and step one hour. The selected-server details show an AWS model version, score and threshold for the row model.
2. Repeat with **Column**. It shows a column score from the `col` model and its trained threshold.
3. Repeat with **Bank**. It shows a bank score and retains the existing simulated approval dialog or opt-in real approval workflow when above threshold.
4. With action mode enabled, advance **Row** and **Column** until alerted. Each turns **Action taken** (and adds to the avoided-cost total) without a bank approval dialog; its execution finishes in `RetireRow` or `OfflineColumnPages` and writes an `AUTO_ACTIONED` audit item with the matching demo identity. Physical hardware actions and failure outcomes remain simulated.
5. In prediction-only mode on a local test copy, point `PANIC_PREDICTION_URL` at an unavailable API and retry a replay step. It reports prediction unavailability without advancing or substituting a scripted score. In action mode, an unavailable action API similarly stops playback and reports the unknown outcome.

The legacy `/api/score` endpoint remains an explicit mock fixture for offline checks. The browser uses `/api/replay` for every interactive scenario and never falls back to `/api/score`.
