# PANIC retraining triggers (XOps plan, section 3). Each one only starts the panic-training pipeline, which registers
# versions as PendingManualApproval: Caden still approves, so nothing here deploys a model.
#   panic-retrain-weekly     EventBridge Scheduler, Sundays 06:00 Mountain time (off unless weekly_enabled)
#   panic-retrain-on-drift   EventBridge rule: panic-drift or panic-live-recall enters ALARM
# Both are DISABLED while paused.

variable "paused" {
  type = bool
}

variable "weekly_enabled" {
  type = bool
}

variable "drift_enabled" {
  type = bool
}

variable "schedule" {
  type = string
}

variable "timezone" {
  type = string
}

variable "pipeline_name" {
  type = string
}

variable "pipeline_arn" {
  type = string
}

variable "role_arn" {
  type        = string
  description = "panic-retrain-trigger: may only start the training pipeline."
}

resource "aws_scheduler_schedule" "weekly" {
  name                         = "panic-retrain-weekly"
  group_name                   = "default"
  description                  = "PANIC weekly retraining run (registers versions for approval, deploys nothing)"
  schedule_expression          = var.schedule
  schedule_expression_timezone = var.timezone
  state                        = !var.paused && var.weekly_enabled ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:sagemaker:startPipelineExecution"
    role_arn = var.role_arn
    # StartPipelineExecution requires a ClientRequestToken of at least 32 characters. Scheduler fills in
    # <aws.scheduler.execution-id>; jsonencode escapes < and >, and Scheduler needs them literal.
    input = replace(replace(jsonencode({
      PipelineName       = var.pipeline_name
      ClientRequestToken = "panic-retrain-weekly-<aws.scheduler.execution-id>"
    }), "\\u003c", "<"), "\\u003e", ">")
    retry_policy {
      maximum_event_age_in_seconds = 3600
      maximum_retry_attempts       = 2
    }
  }
}

# A state change event is sent once, when the alarm moves into ALARM, not every hour it stays there.
resource "aws_cloudwatch_event_rule" "on_drift" {
  name        = "panic-retrain-on-drift"
  description = "PANIC: start a training run when panic-drift or panic-live-recall enters ALARM"
  state       = !var.paused && var.drift_enabled ? "ENABLED" : "DISABLED"

  event_pattern = jsonencode({
    source        = ["aws.cloudwatch"]
    "detail-type" = ["CloudWatch Alarm State Change"]
    detail = {
      alarmName = ["panic-drift", "panic-live-recall"]
      state     = { value = ["ALARM"] }
    }
  })
}

resource "aws_cloudwatch_event_target" "on_drift" {
  rule      = aws_cloudwatch_event_rule.on_drift.name
  target_id = "panic-training"
  arn       = var.pipeline_arn
  role_arn  = var.role_arn

  sagemaker_pipeline_target {} # the pipeline's default parameters, so the registry gate is unchanged
}
