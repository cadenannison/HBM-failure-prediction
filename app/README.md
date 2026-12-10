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

The AWS integration still needs an on-demand scoring route that accepts actual model features and returns an observed score with its threshold and model version. Replay truth should stay local to the simulator, and the browser should advance after the score returns. The existing AWS API serves saved scores and supports decisions on alerts the AWS workflow has created. Send demo bank approvals to it once scoring can create a corresponding pending AWS action. AWS credentials and request signing belong on the server, with operator authentication in front of action routes.
