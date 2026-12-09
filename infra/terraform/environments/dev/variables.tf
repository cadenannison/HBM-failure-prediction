variable "region" {
  type    = string
  default = "us-east-1"
}

variable "account_id" {
  type    = string
  default = "278634873542"
}

# ---- Operating switches (terraform.tfvars) ----

variable "paused" {
  type        = bool
  description = "true: hourly schedule and daily drift report off, endpoints deleted, alarm emails muted. Nothing that holds data is touched. infra/teardown.ps1 and infra/rebuild.ps1 flip this."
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

# ---- Cost alarm (set budget_alert_emails in local.auto.tfvars, which git ignores) ----

variable "budget_limit_usd" {
  type    = number
  default = 25
}

variable "budget_alert_emails" {
  type        = list(string)
  default     = []
  description = "Who gets the monthly budget emails. Empty = no budget."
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

variable "create_github_oidc_provider" {
  type        = bool
  default     = true
  description = "false if the account already has the token.actions.githubusercontent.com identity provider."
}

# ---- Adopting the hand-built API (written once by import-api-ids.ps1) ----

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
