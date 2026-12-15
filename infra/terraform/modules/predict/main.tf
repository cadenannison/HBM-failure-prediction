# PANIC on-demand prediction for the demo app (Joe): POST /predict scores a bank, row or column snapshot.
# Bank uses panic-bank-demo (also available while paused); row and col use the existing live endpoints.
# Scoring writes no workflow executions or audit records. Request shapes are documented in app/README.md.

terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
    archive = {
      source = "hashicorp/archive"
    }
  }
}

variable "repo_root" {
  type = string
}

variable "role_arn" {
  type = string
}

variable "endpoint_name" {
  type = string
}

variable "model_version" {
  type = number
}

variable "threshold" {
  type        = number
  description = "The live version's bank alert threshold (model_thresholds in terraform.tfvars)."
}

variable "additional_models" {
  type = map(object({
    endpoint_name = string
    threshold     = number
  }))
  description = "Row and col live endpoints and their version's trained alert thresholds."
  default     = {}
}

variable "log_retention_days" {
  type = number
}

variable "demo_actions_enabled" {
  type = bool
}

variable "demo_action_role_arn" {
  type     = string
  nullable = true
}

variable "action_state_machine_arn" {
  type = string
}

locals {
  function_name = "panic-predict"
  # The bank model's inputs, in training order: the Fractional features of the bank feature group
  bank_features = [
    for f in jsondecode(file("${var.repo_root}/infra/featurestore/panic-bank-features.json")).FeatureDefinitions :
    f.FeatureName if f.FeatureType == "Fractional"
  ]
  additional_models = {
    for level, model in var.additional_models : level => {
      endpoint_name = model.endpoint_name
      threshold     = model.threshold
      feature_names = [
        for f in jsondecode(file("${var.repo_root}/infra/featurestore/panic-${level}-features.json")).FeatureDefinitions :
        f.FeatureName if f.FeatureType == "Fractional"
      ]
    }
  }
}

data "archive_file" "predict" {
  type        = "zip"
  source_file = "${var.repo_root}/lambdas/predict/app.py"
  output_path = "${path.root}/.build/predict.zip"
}

resource "aws_cloudwatch_log_group" "predict" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "predict" {
  function_name    = local.function_name
  role             = var.role_arn
  runtime          = "python3.12"
  handler          = "app.handler"
  timeout          = 27 # under the API's 30-second limit, so a cold endpoint returns 503 instead of a gateway timeout
  memory_size      = 256
  filename         = data.archive_file.predict.output_path
  source_code_hash = data.archive_file.predict.output_base64sha256

  environment {
    variables = {
      ENDPOINT_NAME     = var.endpoint_name
      FEATURE_NAMES     = jsonencode(local.bank_features)
      MODEL_VERSION     = tostring(var.model_version)
      THRESHOLD         = tostring(var.threshold)
      ADDITIONAL_MODELS = jsonencode(local.additional_models)
    }
  }

  depends_on = [aws_cloudwatch_log_group.predict]
}

# The optional demo action is a separate Lambda: scoring through /predict remains side-effect free.
data "archive_file" "demo_action" {
  count       = var.demo_actions_enabled ? 1 : 0
  type        = "zip"
  source_file = "${var.repo_root}/lambdas/demo_action/app.py"
  output_path = "${path.root}/.build/demo-action.zip"
}

resource "aws_cloudwatch_log_group" "demo_action" {
  name              = "/aws/lambda/panic-demo-action"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "demo_action" {
  count            = var.demo_actions_enabled ? 1 : 0
  function_name    = "panic-demo-action"
  role             = var.demo_action_role_arn
  runtime          = "python3.12"
  handler          = "app.handler"
  timeout          = 27
  memory_size      = 256
  filename         = data.archive_file.demo_action[0].output_path
  source_code_hash = data.archive_file.demo_action[0].output_base64sha256

  environment {
    variables = {
      ENDPOINT_NAME     = var.endpoint_name
      STATE_MACHINE_ARN = var.action_state_machine_arn
      MODEL_VERSION     = tostring(var.model_version)
      BANK_THRESHOLD    = tostring(var.threshold)
      ADDITIONAL_MODELS = jsonencode(local.additional_models)
    }
  }

  depends_on = [aws_cloudwatch_log_group.demo_action]
}

output "function_arn" {
  value = aws_lambda_function.predict.arn
}

output "demo_action_function_arn" {
  value = var.demo_actions_enabled ? aws_lambda_function.demo_action[0].arn : null
}
