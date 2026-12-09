# PANIC desired state. Committed: the repo is the record of what should be running.
# Change a value, run `terraform plan` to see the effect, `terraform apply` to make it so, then commit.

# Paused = no hourly runs, no endpoints, alarm emails muted, data kept. infra/teardown.ps1 / infra/rebuild.ps1 flip it.
paused = true

# Registry versions (Model Registry: panic-row / panic-col / panic-bank).
# Promote v4: live_model_version = 4, shadow_model_version = null, retained_model_versions = [3] (instant rollback).
live_model_version      = 3
shadow_model_version    = 4
retained_model_versions = []

# Alert thresholds, from each version's evaluation.json (alert_threshold).
model_thresholds = {
  "3" = { row = 0.95, col = 0.97, bank = 0.97 }
  "4" = { row = 0.96, col = 0.95, bank = 0.98 }
}
