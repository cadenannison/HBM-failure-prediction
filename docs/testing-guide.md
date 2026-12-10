# Testing PANIC: a guide for the team

Four levels, from "no AWS at all" to "break it on purpose". Each says what it proves.

## Level 1: on your laptop, no AWS (about 15 minutes)

Proves: the code works, the data contract catches bad data, the models train to the registered quality, and nothing
leaks between training and the simulated fleet.

```
git clone git@github.com:cadenannison/HBM-failure-prediction.git
cd HBM-failure-prediction
python -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt        # Windows: .venv\Scripts\python
.venv/bin/python -m pytest -q
```

Expect about 88 passed. On Windows, some tests may skip with "fake AWS (moto) cannot load on this machine": a security
policy is blocking a library. They still run in GitHub Actions (repo, **Actions** tab, **CI**), which runs every test
on every push.

Then try the pieces by hand:

```
# 6 hours of simulated fleet telemetry (real component histories, about 1% corrupted on purpose)
python sim/fleet_simulator.py --start 2026-12-01T00:00:00Z --hours 6 --out build/sim

# The data contract over it: valid rows to build/sim/features, bad rows to build/sim/quarantine with the reason
python glue/validate_and_ingest.py --local-root build/sim

# Train the row model exactly as the pipeline does (prints precision, recall, lift)
python ml/train.py --level row --train-dir sources/03-dataset/calchas-data/processed_data --model-dir build/m --output-dir build/o

# The evaluation study behind docs/evaluation.md (needs scikit-learn; 2 seeds takes about a minute)
python -m pip install scikit-learn
python ml/evaluation_study.py --seeds 2 --out build/evaluation_study.json
```

Open `build/sim/quarantine/.../rejected.csv` to see what the contract caught and why.

## Is it running?

Between work sessions the system is paused so it costs nothing: the hourly schedule is off and the model endpoints are
deleted, but all data, models and the audit log stay. Levels 2 to 4 need it running.

- Check: `paused` in `infra/terraform/environments/dev/terraform.tfvars` (the repo says what should be running), or
  Step Functions, `panic-hourly`: is the newest execution less than an hour old?
- Start it (about 5 minutes, ends with one test run): `powershell -ExecutionPolicy Bypass -File infra\rebuild.ps1`
- Pause it when the team is done: `powershell -ExecutionPolicy Bypass -File infra\teardown.ps1`
- Both run Terraform (install it once: `winget install Hashicorp.Terraform`), show you the plan and wait for `yes`.
  Commit `terraform.tfvars` afterwards. They use the AWS CLI profile `panic`; set `PANIC_AWS_PROFILE` for another.
  Details, including AWS CloudShell if Windows blocks Terraform: `infra/terraform/README.md`.

Say so in the team chat before you pause it, in case someone is mid-drill.

## Level 2: look at the live system (AWS console, read-only)

Proves: the system runs by itself every hour, end to end. Sign in to account `701145280839` with your own user
(everyone on the team has admin access). Region: **US East (N. Virginia), us-east-1**.

| Where in the console | What to look for |
|---|---|
| Step Functions, `panic-hourly`, newest execution | Graph view: Simulate, CheckAndLoad, Score, Monitor all green. The output shows readings, alerts, suppressed repeats, drift, live precision and recall. One run per hour at minute 5. |
| Step Functions, `panic-actions` | One execution per acted-on alert. Bank ones sit at `RequestApproval` until someone decides (or 24 hours pass). |
| CloudWatch, Dashboards, `PANIC` | Alarms, hourly runs, rows received vs quarantined, alerts, live recall and precision, drift, early warning, live vs shadow model, endpoint latency |
| SageMaker AI, Model registry | `panic-row`, `panic-col`, `panic-bank`: versions 1 to 4, approval notes, evaluation metrics. There is no server model: the gate blocked it. |
| SageMaker AI, Inference, Endpoints | `panic-<level>` (live, v3) and `panic-<level>-shadow` (v4, scored but never acted on) |
| SageMaker AI, Feature Store | `panic-row-features`, `panic-col-features`, `panic-bank-features` |
| S3, `panic-dev-data-701145280839` | `landing/` (raw), `quarantine/` (rejected with reasons), `features/` (validated), `scores/`, `shadow/`, `monitoring/`, `simulation/truth/` (what really happened; scoring never reads it) |
| DynamoDB, `panic-audit`, Explore items | Every action: status, score, who decided, the note |
| Glue, ETL jobs, `panic-validate-ingest` | One run an hour, about 20 seconds each |
| EventBridge, Scheduler, `panic-hourly` | `cron(5 * * * ? *)`: the clock that drives it all |

## Level 3: be the operator (your own identity)

Proves: the human-in-the-loop path works, and the audit log records **who** decided, taken from your signed AWS
identity rather than from anything typed in.

Needs: AWS CLI v2 and Python 3.10 or newer. Your admin access already lets you call the operator API.

```
aws configure set region us-east-1 --profile panic
aws login --profile panic                       # opens the browser; sign in as yourself
aws sts get-caller-identity --profile panic     # must show account 701145280839 and your username

python -m pip install streamlit requests boto3 "botocore[crt]"
# The API URL is new in the host account; get it from Terraform:
# PowerShell:  $env:PANIC_API_URL = (powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 output -raw api_url)
# bash/zsh:    export PANIC_API_URL=$(terraform -chdir=infra/terraform/environments/dev output -raw api_url)
python -m streamlit run app/dashboard.py
```

At http://localhost:8501: pick a bank under "Waiting for you", write a short note, approve or reject. It leaves the
list, and the audit log at the bottom shows your username as `decided_by`.

Also worth seeing: the API refuses anyone who is not signed in.

```
curl -s "$PANIC_API_URL/summary"    # {"message":"Forbidden"}
```

## Level 4: break it on purpose (coordinate first)

Proves: monitoring catches real problems and tells us. **These change the shared live system:** one person at a
time, say so in the team chat, and undo it afterwards.

| Drill | Turn it on | What should happen | Turn it off |
|---|---|---|---|
| Hot data hall (drift) | `TEMP_SHIFT=1.05` | Drift scores jump on the next hourly run; the `panic-drift` alarm emails after 3 drifted hours | Remove `TEMP_SHIFT` |
| Broken telemetry (data quality) | `BAD_SHARE=0.10` | About 10% of rows quarantined; `panic-data-quality` (above 5%) emails within the hour | Remove `BAD_SHARE` |
| Telemetry falls apart | `BAD_SHARE=0.30` | The data contract refuses the hour (over 20% bad), the run fails, `panic-hourly-failed` emails | Remove `BAD_SHARE` |

Drills go through Terraform, so the repo always shows when one is running. In
`infra/terraform/environments/dev/terraform.tfvars`:

```
sim_drill = { TEMP_SHIFT = "1.05" }     # turn on, then: powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 apply
sim_drill = {}                          # turn off, then apply again
```

The evidence also shows up in the next morning's Evidently drift report (`monitoring/evidently/` in S3).

## Please do not

Admin access means AWS will let you change or delete anything, and the system is live and shared.

- Delete or rename anything in AWS, or change endpoints, model approvals, schedules or IAM by hand. Ask RJ first.
  Pausing and starting with the two scripts in "Is it running?" is fine.
- Put passwords, keys or MFA codes in chat, issues, screenshots or the repo.
- Leave a drill running after you are done.

## If something looks wrong

No runs for hours, or endpoint errors? It is probably paused: see "Is it running?". Otherwise, paste the error and
what you ran into the team chat. `infra/terraform` defines every piece (its README is the operating manual), and
the runbooks in `infra/01-...ps1` to `infra/11-...ps1` record how each was first built by hand, in order.
