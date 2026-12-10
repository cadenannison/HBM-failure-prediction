# PANIC ML layer: MLflow experiment tracking (Lab 3), the training pipeline, the Model Registry groups (Labs 4, 5)
# and the serverless endpoints for the live and shadow models.
#
# Release flow: the pipeline registers a version as PendingManualApproval; a person approves it in the registry;
# then its number goes into terraform.tfvars (shadow_model_version first, live_model_version to promote) and
# `terraform apply` builds the model, the endpoint config and points the endpoint at it. Rollback = the old number.

variable "region" {
  type = string
}

variable "account_id" {
  type = string
}

variable "bucket" {
  type = string
}

variable "levels" {
  type        = list(string)
  description = "Levels that have a deployed model (the server model never passed the registry gate)."
}

variable "registry_levels" {
  type        = list(string)
  description = "Levels the pipeline trains and registers."
}

variable "sagemaker_role_arn" {
  type = string
}

variable "mlflow_role_arn" {
  type = string
}

variable "pipeline_definition_file" {
  type = string
}

variable "live_model_version" {
  type = number
}

variable "shadow_model_version" {
  type     = number
  nullable = true
}

variable "retained_model_versions" {
  type        = list(number)
  description = "Extra registry versions to keep deployable (instant rollback), besides live and shadow."
}

variable "demo_endpoint" {
  type        = bool
  description = "Serve the live bank version on panic-bank-demo for the demo app (POST /predict), paused or not."
}

variable "paused" {
  type = bool
}

variable "endpoint_memory_mb" {
  type = number
}

variable "endpoint_max_concurrency" {
  type = number
}

variable "git_commit" {
  type        = string
  description = "Commit the pipeline definition is deployed from (lineage on every registered version)."
}

variable "git_commit_time" {
  type = string
}

locals {
  versions = distinct(compact(concat(
    [tostring(var.live_model_version)],
    var.shadow_model_version == null ? [] : [tostring(var.shadow_model_version)],
    [for v in var.retained_model_versions : tostring(v)],
  )))
  # one model + endpoint config per level and version: "row-v4" => {level = "row", version = "4"}
  deployable = merge([
    for level in var.levels : {
      for v in local.versions : "${level}-v${v}" => { level = level, version = v }
    }
  ]...)
  package_arn = "arn:aws:sagemaker:${var.region}:${var.account_id}:model-package"
  # Models and endpoint configs exist only while serving: a paused or brand-new account has no approved
  # registry version to point them at yet, and they cost nothing to recreate from the registry.
  # Paused with the demo on: only the live bank version, for panic-bank-demo.
  demo_key = "bank-v${var.live_model_version}"
  serving  = { for k, v in local.deployable : k => v if !var.paused || (var.demo_endpoint && k == local.demo_key) }
}

# ---- Experiment tracking: the serverless MLflow App (no charge), NOT the $0.60/hour MLflow Tracking Server ----
resource "aws_sagemaker_mlflow_app" "this" {
  name                    = "panic-mlflow"
  role_arn                = var.mlflow_role_arn
  artifact_store_uri      = "s3://${var.bucket}/artifacts/mlflow/"
  model_registration_mode = "AutoModelRegistrationDisabled" # the pipeline's gate registers models, not MLflow
}

# ---- Model Registry: one group per level; the pipeline adds versions, a person approves them ----
resource "aws_sagemaker_model_package_group" "this" {
  for_each                        = toset(var.registry_levels)
  model_package_group_name        = "panic-${each.key}"
  model_package_group_description = "PANIC ${each.key}-level HBM failure predictor"

  lifecycle {
    prevent_destroy = true # holds every registered version and its approval history
  }
}

# ---- Training pipeline: train, evaluate, gate on lift >= MinLift, register (ml/make_pipeline.py) ----
resource "aws_sagemaker_pipeline" "training" {
  pipeline_name         = "panic-training"
  pipeline_display_name = "panic-training"
  pipeline_description  = "PANIC: train (recipe v4), evaluate, gate on lift >= 10 and register the HBM failure predictors"
  role_arn              = var.sagemaker_role_arn
  # The committed definition (ml/pipeline.json) carries placeholders: the MLflow App ARN, so training jobs log
  # their runs, and the lineage every registered version records (the commit this definition is deployed from).
  pipeline_definition = replace(replace(local.definition_with_mlflow, "__GIT_COMMIT__", var.git_commit), "__DEFINITION_BUILT_UTC__", var.git_commit_time)
}

locals {
  definition_with_mlflow = replace(file(var.pipeline_definition_file), "__MLFLOW_TRACKING_URI__", aws_sagemaker_mlflow_app.this.arn)
}

# ---- Serving: a model and a serverless endpoint config per approved version ----
resource "aws_sagemaker_model" "this" {
  for_each           = local.serving
  name               = "panic-${each.key}"
  execution_role_arn = var.sagemaker_role_arn

  primary_container {
    model_package_name = "${local.package_arn}/panic-${each.value.level}/${each.value.version}"
  }

  depends_on = [aws_sagemaker_model_package_group.this]
}

resource "aws_sagemaker_endpoint_configuration" "this" {
  for_each = local.serving
  name     = "panic-${each.key}"

  production_variants {
    variant_name = "AllTraffic"
    model_name   = aws_sagemaker_model.this[each.key].name
    serverless_config {
      memory_size_in_mb = var.endpoint_memory_mb
      max_concurrency   = var.endpoint_max_concurrency
    }
  }
}

# Live endpoints: the scorer acts on these. Paused = deleted with their configs and models (rebuilt from the registry).
resource "aws_sagemaker_endpoint" "live" {
  for_each             = var.paused ? toset([]) : toset(var.levels)
  name                 = "panic-${each.key}"
  endpoint_config_name = aws_sagemaker_endpoint_configuration.this["${each.key}-v${var.live_model_version}"].name
}

# Shadow endpoints: scored and graded beside the live model, never acted on.
resource "aws_sagemaker_endpoint" "shadow" {
  for_each             = var.paused || var.shadow_model_version == null ? toset([]) : toset(var.levels)
  name                 = "panic-${each.key}-shadow"
  endpoint_config_name = aws_sagemaker_endpoint_configuration.this["${each.key}-v${var.shadow_model_version}"].name
}

# Demo endpoint for the app's POST /predict (module predict): the live bank version under its own name, so the demo
# works while the hourly fleet is paused. Serverless, so it costs nothing between requests.
resource "aws_sagemaker_endpoint" "demo" {
  for_each             = var.demo_endpoint ? toset(["bank"]) : toset([])
  name                 = "panic-bank-demo"
  endpoint_config_name = aws_sagemaker_endpoint_configuration.this[local.demo_key].name
}

output "demo_endpoint_name" {
  value = "panic-bank-demo" # fixed, so the predict Lambda and its IAM policy can name it before it exists
}

output "mlflow_app_arn" {
  value = aws_sagemaker_mlflow_app.this.arn
}

output "pipeline_name" {
  value = aws_sagemaker_pipeline.training.pipeline_name
}

output "endpoints" {
  value = merge(
    { for level, e in aws_sagemaker_endpoint.live : e.name => e.endpoint_config_name },
    { for level, e in aws_sagemaker_endpoint.shadow : e.name => e.endpoint_config_name },
    { for level, e in aws_sagemaker_endpoint.demo : e.name => e.endpoint_config_name },
  )
}
