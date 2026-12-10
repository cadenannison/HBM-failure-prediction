# PANIC monitoring (Lab 6) and cost control (Lab 1):
#   panic-alerts SNS topic   every alarm and every bank approval request emails on-call
#   six CloudWatch alarms    from infra/monitoring/alarms/*.json (muted while paused)
#   PANIC dashboard          infra/monitoring/dashboard.json
#   Evidently drift report   daily SageMaker Processing job (monitoring/evidently_report.py), started by Scheduler
#   AWS Budgets              monthly cost alarm by email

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

variable "paused" {
  type = bool
}

variable "sagemaker_role_arn" {
  type = string
}

variable "scheduler_role_arn" {
  type = string
}

variable "budget_limit_usd" {
  type = number
}

variable "budget_alert_emails" {
  type = list(string)
}

variable "alert_emails" {
  type = list(string)
}

variable "evidently" {
  type = object({
    schedule      = string
    image         = string
    version       = string
    instance_type = string
  })
}

locals {
  alarm_dir = "${var.repo_root}/infra/monitoring/alarms"
  alarms    = { for f in fileset(local.alarm_dir, "*.json") : trimsuffix(f, ".json") => jsondecode(file("${local.alarm_dir}/${f}")) }
}

# Email subscriptions are confirmed by each person from their inbox, so they are added by hand
# (aws sns subscribe ...) and not managed here; Terraform never removes them.
resource "aws_sns_topic" "alerts" {
  name = "panic-alerts"

  lifecycle {
    prevent_destroy = true
  }
}

# Who the alarms and action requests email. AWS emails each address a link to confirm first; until it is clicked
# the subscription is "pending confirmation" and gets nothing.
resource "aws_sns_topic_subscription" "alerts" {
  for_each  = toset(var.alert_emails)
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = each.value
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each            = local.alarms
  alarm_name          = each.value.AlarmName
  alarm_description   = try(each.value.AlarmDescription, null)
  actions_enabled     = !var.paused # paused: no runs on purpose, so "hourly run missed" must not page anyone
  alarm_actions       = try(each.value.AlarmActions, [])
  comparison_operator = each.value.ComparisonOperator
  evaluation_periods  = each.value.EvaluationPeriods
  datapoints_to_alarm = try(each.value.DatapointsToAlarm, null)
  threshold           = each.value.Threshold
  treat_missing_data  = try(each.value.TreatMissingData, "missing")
  namespace           = try(each.value.Namespace, null)
  metric_name         = try(each.value.MetricName, null)
  statistic           = try(each.value.Statistic, null)
  period              = try(each.value.Period, null)
  dimensions          = length(try(each.value.Dimensions, [])) > 0 ? { for d in each.value.Dimensions : d.Name => d.Value } : null
  unit                = try(each.value.Unit, null)
  depends_on          = [aws_sns_topic.alerts] # the alarm files name the topic by ARN

  dynamic "metric_query" {
    for_each = try(each.value.Metrics, [])
    content {
      id          = metric_query.value.Id
      expression  = try(metric_query.value.Expression, null)
      label       = try(metric_query.value.Label, null)
      return_data = try(metric_query.value.ReturnData, null)

      dynamic "metric" {
        for_each = can(metric_query.value.MetricStat) ? [metric_query.value.MetricStat] : []
        content {
          namespace   = metric.value.Metric.Namespace
          metric_name = metric.value.Metric.MetricName
          period      = metric.value.Period
          stat        = metric.value.Stat
          dimensions  = { for d in try(metric.value.Metric.Dimensions, []) : d.Name => d.Value }
        }
      }
    }
  }
}

resource "aws_cloudwatch_dashboard" "panic" {
  dashboard_name = "PANIC"
  dashboard_body = file("${var.repo_root}/infra/monitoring/dashboard.json")
}

# ---- Daily Evidently drift report (Lab 6). Evidently is pandas, so the cheapest processing instance is enough. ----
resource "aws_s3_object" "evidently_code" {
  bucket       = var.bucket
  key          = "artifacts/code/monitoring/evidently_report.py"
  source       = "${var.repo_root}/monitoring/evidently_report.py"
  etag         = filemd5("${var.repo_root}/monitoring/evidently_report.py")
  content_type = "text/x-python"
}

locals {
  # EventBridge Scheduler fills in <aws.scheduler.execution-id>, so every day's job gets a unique name.
  # jsonencode escapes < and >; Scheduler needs them literal to find the placeholder.
  evidently_job = replace(replace(jsonencode({
    ProcessingJobName = "panic-evidently-<aws.scheduler.execution-id>"
    RoleArn           = var.sagemaker_role_arn
    AppSpecification = {
      ImageUri = var.evidently.image
      ContainerEntrypoint = [
        "/bin/bash", "-c",
        "pip install --quiet evidently==${var.evidently.version} boto3 && python /opt/ml/processing/input/code/evidently_report.py --bucket ${var.bucket} --region ${var.region}",
      ]
    }
    ProcessingResources = {
      ClusterConfig = { InstanceCount = 1, InstanceType = var.evidently.instance_type, VolumeSizeInGB = 20 }
    }
    ProcessingInputs = [{
      InputName = "code"
      S3Input = {
        S3Uri       = "s3://${var.bucket}/artifacts/code/monitoring/"
        LocalPath   = "/opt/ml/processing/input/code"
        S3DataType  = "S3Prefix"
        S3InputMode = "File"
      }
    }]
    StoppingCondition = { MaxRuntimeInSeconds = 1800 }
  }), "\\u003c", "<"), "\\u003e", ">")
}

resource "aws_scheduler_schedule" "drift_report" {
  name                = "panic-drift-report"
  group_name          = "default"
  description         = "PANIC daily Evidently drift report over the last 24 hours of features"
  schedule_expression = var.evidently.schedule
  state               = var.paused ? "DISABLED" : "ENABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:sagemaker:createProcessingJob"
    role_arn = var.scheduler_role_arn
    input    = local.evidently_job
    retry_policy {
      maximum_event_age_in_seconds = 3600
      maximum_retry_attempts       = 2
    }
  }

  depends_on = [aws_s3_object.evidently_code]
}

# ---- Cost alarm (Lab 1). Credits are excluded so the alarm tracks real usage, not the credit-netted bill. ----
resource "aws_budgets_budget" "monthly" {
  count        = length(var.budget_alert_emails) > 0 ? 1 : 0
  name         = "panic-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_types {
    include_credit = false
    include_refund = false
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = var.budget_alert_emails
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = var.budget_alert_emails
  }
}

output "topic_arn" {
  value = aws_sns_topic.alerts.arn
}

output "alarm_names" {
  value = sort([for a in aws_cloudwatch_metric_alarm.this : a.alarm_name])
}
