# PANIC workflows: the six Lambdas, the two Step Functions workflows, and the hourly EventBridge schedule.
#   panic-hourly   SimulateFleet -> CheckAndLoad (Glue) -> Score -> Monitor, every hour at minute 5 (UTC)
#   panic-actions  retire a row / offline column pages automatically, or wait for a person to approve a bank
# Lambda code is zipped from lambdas/<name>/app.py on every plan, so a code change shows up as an update.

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

variable "region" {
  type = string
}

variable "account_id" {
  type = string
}

variable "bucket" {
  type = string
}

variable "audit_table" {
  type = string
}

variable "topic_arn" {
  type = string
}

variable "role_arns" {
  type = map(string)
}

variable "paused" {
  type = bool
}

variable "live_model_version" {
  type = number
}

variable "shadow_model_version" {
  type     = number
  nullable = true
}

variable "model_thresholds" {
  type = map(object({ row = number, col = number, bank = number }))
}

variable "dedup_hours" {
  type = number
}

variable "sim_drill" {
  type        = map(string)
  description = "Extra settings for the fleet simulator, for failure drills: TEMP_SHIFT, BAD_SHARE."
}

variable "log_retention_days" {
  type = number
}

locals {
  live           = var.model_thresholds[tostring(var.live_model_version)]
  shadow_version = coalesce(var.shadow_model_version, var.live_model_version) # only used when a shadow is set
  shadow         = var.model_thresholds[tostring(local.shadow_version)]

  score_env = merge(
    {
      BUCKET            = var.bucket
      STATE_MACHINE_ARN = aws_sfn_state_machine.actions.arn
      TABLE             = var.audit_table
      MODEL_VERSION     = tostring(var.live_model_version)
      ROW_THRESHOLD     = tostring(local.live.row)
      COL_THRESHOLD     = tostring(local.live.col)
      BANK_THRESHOLD    = tostring(local.live.bank)
      DEDUP_HOURS       = tostring(var.dedup_hours)
    },
    # shadow settings only when shadow_model_version is set (no shadow = the scorer skips shadow scoring)
    {
      for k, v in {
        SHADOW_VERSION        = tostring(local.shadow_version)
        SHADOW_ROW_THRESHOLD  = tostring(local.shadow.row)
        SHADOW_COL_THRESHOLD  = tostring(local.shadow.col)
        SHADOW_BANK_THRESHOLD = tostring(local.shadow.bank)
      } : k => v if var.shadow_model_version != null
    },
  )

  lambdas = {
    "panic-sim-tick"         = { src = "sim_tick", role = "panic-lambda-sim", timeout = 120, memory = 256, env = merge({ BUCKET = var.bucket }, var.sim_drill) }
    "panic-score-hour"       = { src = "score_hour", role = "panic-lambda-score", timeout = 300, memory = 512, env = local.score_env }
    "panic-monitor"          = { src = "monitor", role = "panic-lambda-monitor", timeout = 300, memory = 512, env = { BUCKET = var.bucket } }
    "panic-request-approval" = { src = "request_approval", role = "panic-lambda-approval", timeout = 30, memory = 128, env = { TABLE = var.audit_table, TOPIC_ARN = var.topic_arn } }
    "panic-decide"           = { src = "decide", role = "panic-lambda-approval", timeout = 30, memory = 128, env = { TABLE = var.audit_table } }
    "panic-api"              = { src = "api", role = "panic-lambda-api", timeout = 30, memory = 256, env = { BUCKET = var.bucket, TABLE = var.audit_table } }
  }

  hourly_target = jsondecode(file("${var.repo_root}/infra/scheduler/panic-hourly-target.json"))
}

data "archive_file" "lambda" {
  for_each    = local.lambdas
  type        = "zip"
  source_file = "${var.repo_root}/lambdas/${each.value.src}/app.py"
  output_path = "${path.root}/.build/${each.value.src}.zip"
}

resource "aws_cloudwatch_log_group" "lambda" {
  for_each          = local.lambdas
  name              = "/aws/lambda/${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "this" {
  for_each         = local.lambdas
  function_name    = each.key
  role             = var.role_arns[each.value.role]
  runtime          = "python3.12"
  handler          = "app.handler"
  timeout          = each.value.timeout
  memory_size      = each.value.memory
  filename         = data.archive_file.lambda[each.key].output_path
  source_code_hash = data.archive_file.lambda[each.key].output_base64sha256

  environment {
    variables = each.value.env
  }

  depends_on = [aws_cloudwatch_log_group.lambda]
}

resource "aws_sfn_state_machine" "actions" {
  name       = "panic-actions"
  type       = "STANDARD" # Standard: it waits up to 24 hours for a person (waitForTaskToken)
  role_arn   = var.role_arns["panic-stepfunctions"]
  definition = file("${var.repo_root}/statemachine/panic-actions.asl.json")
}

resource "aws_sfn_state_machine" "hourly" {
  name       = "panic-hourly"
  type       = "STANDARD" # Standard: it waits for the Glue job to finish (startJobRun.sync)
  role_arn   = var.role_arns["panic-hourly-states"]
  definition = file("${var.repo_root}/statemachine/panic-hourly.asl.json")

  depends_on = [aws_lambda_function.this]
}

resource "aws_scheduler_schedule" "hourly" {
  name                = "panic-hourly"
  group_name          = "default"
  description         = "PANIC hourly tick: simulate, check and load, score"
  schedule_expression = "cron(5 * * * ? *)"
  state               = var.paused ? "DISABLED" : "ENABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_sfn_state_machine.hourly.arn
    role_arn = local.hourly_target.RoleArn
    input    = local.hourly_target.Input
    retry_policy {
      maximum_event_age_in_seconds = local.hourly_target.RetryPolicy.MaximumEventAgeInSeconds
      maximum_retry_attempts       = local.hourly_target.RetryPolicy.MaximumRetryAttempts
    }
  }
}

output "function_arns" {
  value = { for name, f in aws_lambda_function.this : name => f.arn }
}

output "state_machine_arns" {
  value = { actions = aws_sfn_state_machine.actions.arn, hourly = aws_sfn_state_machine.hourly.arn }
}
