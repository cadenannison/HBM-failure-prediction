variable "region" {
  type    = string
  default = "us-east-1"
}

variable "account_id" {
  type    = string
  default = "701145280839"
}

# ---- Operating switches (terraform.tfvars) ----

variable "paused" {
  type        = bool
  description = "true: hourly schedule and daily drift report off, endpoints deleted, alarm emails muted. Nothing that holds data is touched. infra/teardown.ps1 and infra/rebuild.ps1 flip this."
}

variable "demo_endpoint" {
  type        = bool
  default     = false
  description = "true: panic-bank-demo serves the live bank version for the demo app's POST /predict, paused or not. Serverless, so it costs nothing between requests."
}

variable "demo_actions_enabled" {
  type        = bool
  default     = false
  description = "Enable the IAM-signed demo action route and Lambda. Requires the demo bank endpoint."

  validation {
    condition     = !var.demo_actions_enabled || var.demo_endpoint
    error_message = "Demo actions require demo_endpoint = true and the live model's real thresholds."
  }
}

variable "live_model_version" {
  type        = number
  description = "Registry version the scorer acts on (an Approved version in panic-row/col/bank)."
}

variable "shadow_model_version" {
  type        = number
  nullable    = true
  default     = null
  description = "Registry version scored beside the live one but never acted on. null = no shadow."
}

variable "retained_model_versions" {
  type        = list(number)
  default     = []
  description = "Versions to keep deployable for instant rollback, besides live and shadow."
}

variable "model_thresholds" {
  type        = map(object({ row = number, col = number, bank = number }))
  description = "Alert threshold per level for each registry version (alert_threshold in its evaluation.json)."

  validation {
    # 0 marks "not known yet" (before the first training run). Nothing may serve on an unknown threshold.
    condition = (var.paused && !var.demo_endpoint) || alltrue([
      for v in values(lookup(var.model_thresholds, tostring(var.live_model_version), { row = 0, col = 0, bank = 0 })) : v > 0 && v < 1
    ])
    error_message = "The live version has no real alert thresholds in model_thresholds. infra/train.ps1 prints them from the version's evaluation.json; set them before paused = false or demo_endpoint = true."
  }
}

variable "dedup_hours" {
  type    = number
  default = 24
}

variable "sim_drill" {
  type        = map(string)
  default     = {}
  description = "Failure drills for the fleet simulator, e.g. { TEMP_SHIFT = \"1.05\" } or { BAD_SHARE = \"0.3\" }. {} = normal."
}

variable "endpoint_memory_mb" {
  type    = number
  default = 2048
}

variable "endpoint_max_concurrency" {
  type    = number
  default = 5
}

variable "log_retention_days" {
  type    = number
  default = 30
}

# ---- Cost alarm and alert emails (set them in local.auto.tfvars, which git ignores) ----

variable "budget_limit_usd" {
  type    = number
  default = 25
}

variable "budget_alert_emails" {
  type        = list(string)
  default     = []
  description = "Who gets the monthly budget emails. Empty = no budget."
}

variable "alert_emails" {
  type        = list(string)
  default     = []
  description = "Who the panic-alerts topic emails (alarms, action requests). Each address confirms once by email."
}

# ---- Retraining triggers (module retraining). Both are off while paused. ----

variable "retraining" {
  type = object({
    weekly_enabled = bool
    drift_enabled  = bool
  })
  default = {
    weekly_enabled = false
    drift_enabled  = true
  }
  description = "weekly_enabled: a training run every Sunday. drift_enabled: a run when panic-drift or panic-live-recall enters ALARM. Runs only register versions; a person approves them."
}

# ---- Daily Evidently drift report ----

variable "evidently" {
  type = object({
    schedule      = string
    image         = string
    version       = string
    instance_type = string
  })
  default = {
    schedule      = "cron(30 6 * * ? *)" # 06:30 UTC every day, after the night's hours have landed
    image         = "683313688378.dkr.ecr.us-east-1.amazonaws.com/sagemaker-scikit-learn:1.4-2-py312-cpu-py3"
    version       = "0.7.21" # Evidently's API changed at 0.7; pinned as in Lab 6
    instance_type = "ml.t3.medium"
  }
}

# ---- CI/CD (GitHub Actions deploys training code and runs the pipeline through OIDC, no stored keys) ----

variable "github_repository" {
  type        = string
  default     = "cadenannison/HBM-failure-prediction"
  description = "owner/repo the CodePipeline source stage pulls (modules/cicd)"
}

variable "create_github_oidc_provider" {
  type        = bool
  default     = true
  description = "false if the account already has the token.actions.githubusercontent.com identity provider."
}

# ---- Lineage recorded on every registered model version (infra/terraform/tf.ps1 sets these from git) ----

variable "git_commit" {
  type        = string
  default     = "unknown"
  description = "Commit this stack is applied from. tf.ps1 passes `git rev-parse HEAD` (with -dirty for local edits)."
}

variable "git_commit_time" {
  type        = string
  default     = "unknown"
  description = "Commit time (UTC, ISO 8601) of git_commit. tf.ps1 passes it."
}

# ---- Adopting a hand-built copy instead of building (imports.tf). Not used in the host account. ----

variable "adopt_existing_stack" {
  type        = bool
  default     = false
  description = "true: imports.tf adopts resources that were built by hand (infra/01 to 11) instead of creating them."
}

# ---- Adopting the hand-built API (written once by import-api-ids.ps1; only with adopt_existing_stack) ----

variable "api_route_ids" {
  type        = map(string)
  default     = {}
  description = "Route key => route id of the existing panic-api routes, for the one-time import."
}

variable "api_integration_ids" {
  type        = map(string)
  default     = {}
  description = "read / decide => integration id of the existing panic-api integrations, for the one-time import."
}
