# PANIC desired state, hosted in RJ's account 701145280839. Committed: the repo is the record of what should run.
# Change a value, run `terraform plan` to see the effect, `terraform apply` to make it so, then commit.

# Paused = no hourly runs, no endpoints, alarm emails muted, data kept. infra/teardown.ps1 / infra/rebuild.ps1 flip it.
# Stays true until the first training run is approved (infra/train.ps1 prints what to set below).
paused = true

# The demo app's POST /predict endpoint (panic-bank-demo): the live bank version, on even while paused. Turn it on
# once the live version has real thresholds below.
demo_endpoint = false

# The optional signed demo action route is off until explicitly enabled; pausing turns it off again.
demo_actions_enabled = false

# Registry versions (Model Registry: panic-row / panic-col / panic-bank). In a new account the first pipeline run
# registers version 1. Later: shadow a new version with shadow_model_version = N; promote with live_model_version = N,
# shadow_model_version = null, retained_model_versions = [old] (instant rollback).
live_model_version      = 1
shadow_model_version    = null
retained_model_versions = []

# Alert thresholds, from each version's evaluation.json (alert_threshold). 0 = not trained yet: Terraform refuses to
# unpause until the live version has real values. infra/train.ps1 prints this block after training.
model_thresholds = {
  "1" = { row = 0.96, col = 0.95, bank = 0.98 } # v1, trained Dec 13 (execution mh14t1hpsks5, commit 55e5cd2)
}

# Serverless endpoint size. A new account may cap concurrency at 10 in total across all serverless endpoints, so
# 3 live levels + the demo endpoint at 2 each = 8 fits. Shadowing a version adds 3 more endpoints: first raise
# "Maximum total concurrency that can be allocated across all serverless endpoints" in Service Quotas (SageMaker),
# or set this to 1 while shadowing. The scorer and the demo call one request at a time, so 1 or 2 is plenty.
endpoint_max_concurrency = 2
