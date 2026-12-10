# Adopting the stack that was first built by hand (infra/01 to 11, Dec 1-2, 2026, in Tom's account 278634873542).
# Off by default: PANIC is now hosted in RJ's account (701145280839), where Terraform builds everything from empty
# (docs/adr/2026-12-10-rj-host-account-terraform.md). Kept, with adopt_existing_stack = true, for adopting a
# hand-built copy without rebuilding it: each block brings an existing resource under Terraform's control, and is a
# no-op once that resource is in state.

locals {
  existing_api_id  = "o4ej27ytq7"
  existing_roles   = ["panic-sagemaker-execution", "panic-glue-etl", "panic-lambda-sim", "panic-lambda-score", "panic-lambda-monitor", "panic-lambda-approval", "panic-lambda-api", "panic-stepfunctions", "panic-hourly-states", "panic-scheduler"]
  existing_lambdas = ["panic-sim-tick", "panic-score-hour", "panic-monitor", "panic-request-approval", "panic-decide", "panic-api"]
  existing_alarms  = ["panic-actions-failed", "panic-alert-storm", "panic-data-quality", "panic-drift", "panic-hourly-failed", "panic-hourly-missed", "panic-hourly-slow", "panic-live-recall"]
  existing_models  = ["row-v3", "col-v3", "bank-v3", "row-v4", "col-v4", "bank-v4"]
  # a Lambda's log group exists once it has run; drop a name here if its import fails
  existing_log_groups = local.existing_lambdas
  adopt               = var.adopt_existing_stack ? toset(["adopt"]) : toset([])
}

# ---- storage ----
import {
  for_each = local.adopt
  to       = module.storage.aws_s3_bucket.data
  id       = local.bucket
}
import {
  for_each = local.adopt
  to       = module.storage.aws_s3_bucket_versioning.data
  id       = local.bucket
}
import {
  for_each = local.adopt
  to       = module.storage.aws_s3_bucket_server_side_encryption_configuration.data
  id       = local.bucket
}
import {
  for_each = local.adopt
  to       = module.storage.aws_s3_bucket_public_access_block.data
  id       = local.bucket
}
import {
  for_each = local.adopt
  to       = module.storage.aws_dynamodb_table.audit
  id       = "panic-audit"
}

# ---- iam: ten roles, each with its own policy ----
import {
  for_each = var.adopt_existing_stack ? toset(local.existing_roles) : toset([])
  to       = module.iam.aws_iam_role.this[each.key]
  id       = each.key
}
import {
  for_each = var.adopt_existing_stack ? toset(local.existing_roles) : toset([])
  to       = module.iam.aws_iam_policy.this[each.key]
  id       = "arn:aws:iam::${var.account_id}:policy/${each.key}"
}
import {
  for_each = var.adopt_existing_stack ? toset(local.existing_roles) : toset([])
  to       = module.iam.aws_iam_role_policy_attachment.this[each.key]
  id       = "${each.key}/arn:aws:iam::${var.account_id}:policy/${each.key}"
}

# ---- data ----
import {
  for_each = local.adopt
  to       = module.data.aws_glue_job.validate_ingest
  id       = "panic-validate-ingest"
}
import {
  for_each = var.adopt_existing_stack ? toset(local.levels) : toset([])
  to       = module.data.aws_sagemaker_feature_group.this[each.key]
  id       = "panic-${each.key}-features"
}

# ---- ml (the MLflow App is new; endpoints are deleted while paused and get created by Terraform) ----
import {
  for_each = var.adopt_existing_stack ? toset(["row", "col", "bank", "server"]) : toset([])
  to       = module.ml.aws_sagemaker_model_package_group.this[each.key]
  id       = "panic-${each.key}"
}
import {
  for_each = local.adopt
  to       = module.ml.aws_sagemaker_pipeline.training
  id       = "panic-training"
}
import {
  for_each = var.adopt_existing_stack ? toset(local.existing_models) : toset([])
  to       = module.ml.aws_sagemaker_model.this[each.key]
  id       = "panic-${each.key}"
}
import {
  for_each = var.adopt_existing_stack ? toset(local.existing_models) : toset([])
  to       = module.ml.aws_sagemaker_endpoint_configuration.this[each.key]
  id       = "panic-${each.key}"
}

# ---- workflows ----
import {
  for_each = var.adopt_existing_stack ? toset(local.existing_lambdas) : toset([])
  to       = module.workflows.aws_lambda_function.this[each.key]
  id       = each.key
}
import {
  for_each = var.adopt_existing_stack ? toset(local.existing_log_groups) : toset([])
  to       = module.workflows.aws_cloudwatch_log_group.lambda[each.key]
  id       = "/aws/lambda/${each.key}"
}
import {
  for_each = local.adopt
  to       = module.workflows.aws_sfn_state_machine.actions
  id       = "arn:aws:states:${var.region}:${var.account_id}:stateMachine:panic-actions"
}
import {
  for_each = local.adopt
  to       = module.workflows.aws_sfn_state_machine.hourly
  id       = "arn:aws:states:${var.region}:${var.account_id}:stateMachine:panic-hourly"
}
import {
  for_each = local.adopt
  to       = module.workflows.aws_scheduler_schedule.hourly
  id       = "default/panic-hourly"
}

# ---- api (route and integration ids come from api-ids.auto.tfvars.json, written by import-api-ids.ps1) ----
import {
  for_each = local.adopt
  to       = module.api.aws_apigatewayv2_api.this
  id       = local.existing_api_id
}
import {
  for_each = local.adopt
  to       = module.api.aws_apigatewayv2_stage.default
  id       = "${local.existing_api_id}/$default"
}
import {
  for_each = var.adopt_existing_stack ? var.api_integration_ids : {}
  to       = module.api.aws_apigatewayv2_integration.this[each.key]
  id       = "${local.existing_api_id}/${each.value}"
}
import {
  for_each = var.adopt_existing_stack ? var.api_route_ids : {}
  to       = module.api.aws_apigatewayv2_route.this[each.key]
  id       = "${local.existing_api_id}/${each.value}"
}
import {
  for_each = { for k, v in { read = "panic-api", decide = "panic-decide" } : k => v if var.adopt_existing_stack }
  to       = module.api.aws_lambda_permission.invoke[each.key]
  id       = "${each.value}/apigw-${local.existing_api_id}"
}

# ---- monitoring (the drift-report schedule and the budget are new) ----
import {
  for_each = local.adopt
  to       = module.monitoring.aws_sns_topic.alerts
  id       = "arn:aws:sns:${var.region}:${var.account_id}:panic-alerts"
}
import {
  for_each = var.adopt_existing_stack ? toset(local.existing_alarms) : toset([])
  to       = module.monitoring.aws_cloudwatch_metric_alarm.this[each.key]
  id       = each.key
}
import {
  for_each = local.adopt
  to       = module.monitoring.aws_cloudwatch_dashboard.panic
  id       = "PANIC"
}
