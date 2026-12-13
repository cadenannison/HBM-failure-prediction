# PANIC fleet simulator

Run from the repository root with Python 3.12.

```powershell
python -m pip install -r app/requirements.txt
python -m flask --app app/app.py run --port 5050
```

Open `http://127.0.0.1:5050`. The existing Streamlit operator dashboard is in `dashboard.py`.

## Rehearse the demo

1. Select a server, choose **Bank**, then click **Inject failure**.
2. Use **Step +1h** to advance on cue, or choose a playback speed. The bank crosses its threshold on the third replay hour.
3. Approve isolation or keep the bank in service. Step through the sixth hour to see how the decision affects the simulated outcome. The event log distinguishes warning lead time from successful mitigation.
4. Try **Row** or **Column** to show automatic actions. **Surprise me** also includes missed failures and false alarms. **Reset session** clears the rehearsal.

This build starts with mock scoring. The Flask `/api/score` route returns scripted scores and simulated outcomes. Playback state, decisions, and logs stay in the current browser session. An estimated avoided cost is shown only when a failure trace reaches its final hour after an intervention, using the illustrative assumption in `docs/cost.md`.

## Hosting and AWS integration

For a Vercel preview, set the repository project's Root Directory to `app` and use the Flask framework preset. The Python entry point is `app.py`, and browser assets are under `public/`.

The on-demand scoring route is `POST /predict` on the PANIC operator API, built by the main Terraform stack (`infra/terraform`, module `predict`) in the host account `701145280839`. It scores one bank snapshot through the `panic-bank-demo` serverless endpoint, which serves the live bank version even while the hourly fleet is paused, and creates no workflow executions or audit records. Turn it on with `demo_endpoint = true` in `infra/terraform/environments/dev/terraform.tfvars` once the live version has real thresholds, then `tf.ps1 apply`. Get the URL with `tf.ps1 output prediction_url`.

Replay truth should stay local to the simulator, and the browser should advance after the score returns. The existing AWS API serves saved scores and supports decisions on alerts the AWS workflow has created. Send demo bank approvals to it once scoring can create a corresponding pending AWS action. AWS credentials and request signing belong on the server, with operator authentication in front of action routes.

The separate **Bank snapshot scoring** panel accepts the feature object below. Set `PANIC_PREDICTION_URL` on the server to the `prediction_url` output, and give the server AWS credentials with permission to invoke that route. The backend validates the AWS API Gateway URL, obtains credentials from the SDK credential chain, and signs requests for `execute-api` in `us-east-1`; credentials are never sent to the browser. For local use, an authenticated `panic` profile may be selected using `AWS_PROFILE=panic`. A missing URL or unavailable API returns `503` so the same snapshot can be retried.

Snapshot scoring is advisory and does not create a workflow execution, notification, or audit entry. The existing replay, approval buttons and outcomes remain scripted even when the snapshot panel is connected. Restrict access to the hosted app before enabling real scoring: anyone who can use its scoring form can invoke the API with the server's credentials. Do not put credentials in browser assets or tracked files. The signed route and the model response have not yet been tested against live AWS; see `docs/adr/2026-12-12-joe-bank-demo-integration.md` for the proposed action integration.

The separate Streamlit operator dashboard has an experimental demo-action form, hidden unless `PANIC_DEMO_ACTIONS=1`. It requires request signing with the operator's own AWS profile and submits demo-only identities and bank features to the proposed `POST /demo/actions` route. That route and its Lambda are not yet provisioned, so enabling the form alone will not start an action. Once provisioned, a qualifying request may notify the configured SNS recipients; a `STARTED` response means the workflow was started, not that approval has already been recorded. Retry with the same demo bank and observation time to avoid starting a second execution. The existing **Waiting for you** section is where the signed operator approves or rejects a pending request.

### POST /predict request contract

Send an IAM SigV4-signed JSON `POST` to the `prediction_url` output. Use the `execute-api` signing service and `us-east-1` region. The caller needs `execute-api:Invoke` on the `prediction_route_arn` output. The simulator's Flask backend still needs to make and sign this request.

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

The response includes `level`, `score`, `threshold`, `alert`, and `model_version`; the threshold and version are the live ones from `terraform.tfvars`. Feature values are finite JSON numbers. Replay labels stay in the simulator. If a cold endpoint exceeds the request budget, the app can retry the same snapshot after a `503`. The route also returns `503` while `demo_endpoint = false`.
