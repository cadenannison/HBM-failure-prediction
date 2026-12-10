# PANIC on-demand prediction for the demo app (Joe): POST /predict on the operator API scores one bank feature
# snapshot through the panic-bank-demo endpoint (module ml, demo_endpoint = true). It writes no workflow executions
# or audit records, and works while the hourly fleet is paused. Moved here from infra/prediction on Dec 10 so one
# apply builds it in any account; the request contract (app/README.md) is unchanged.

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

variable "log_retention_days" {
  type = number
}

locals {
  function_name = "panic-predict"
  # The bank model's inputs, in training order: the Fractional features of the bank feature group
  bank_features = [
    for f in jsondecode(file("${var.repo_root}/infra/featurestore/panic-bank-features.json")).FeatureDefinitions :
    f.FeatureName if f.FeatureType == "Fractional"
  ]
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
      ENDPOINT_NAME = var.endpoint_name
      FEATURE_NAMES = jsonencode(local.bank_features)
      MODEL_VERSION = tostring(var.model_version)
      THRESHOLD     = tostring(var.threshold)
    }
  }

  depends_on = [aws_cloudwatch_log_group.predict]
}

output "function_arn" {
  value = aws_lambda_function.predict.arn
}
