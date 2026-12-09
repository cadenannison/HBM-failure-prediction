# PANIC, dev environment: the whole system as code.
#   storage     data bucket + DynamoDB audit log                     (data: never destroyed)
#   iam         one least-privilege role per component (infra/iam/*.json)
#   data        Glue data contract + Feature Store                   (Lab 2)
#   ml          MLflow App, training pipeline, registry, endpoints   (Labs 3, 4, 5)
#   workflows   Lambdas, hourly + action workflows, schedule
#   api         IAM-signed operator API
#   monitoring  SNS, alarms, dashboard, Evidently drift, budget      (Labs 1, 6)
# How to run it, adopt the hand-built resources, pause, promote and roll back: ../../README.md

locals {
  repo_root = abspath("${path.root}/../../../..")
  bucket    = "panic-dev-data-${var.account_id}"
  levels    = ["row", "col", "bank"] # levels with a deployed model; the server model never passed the gate

  roles = {
    "panic-sagemaker-execution" = { trust = "sagemaker-trust.json", policy = "sagemaker-execution-policy.json", description = "PANIC SageMaker jobs: read the PANIC bucket, write outputs", policy_description = "Least-privilege access for PANIC SageMaker jobs" }
    "panic-glue-etl"            = { trust = "glue-trust.json", policy = "glue-etl-policy.json", description = "PANIC Glue job: check incoming telemetry, load Feature Store", policy_description = "Least-privilege access for the PANIC Glue job" }
    "panic-lambda-sim"          = { trust = "lambda-trust.json", policy = "lambda-sim-policy.json" }
    "panic-lambda-score"        = { trust = "lambda-trust.json", policy = "lambda-score-policy.json" }
    "panic-lambda-monitor"      = { trust = "lambda-trust.json", policy = "lambda-monitor-policy.json" }
    "panic-lambda-approval"     = { trust = "lambda-trust.json", policy = "lambda-approval-policy.json" }
    "panic-lambda-api"          = { trust = "lambda-trust.json", policy = "lambda-api-policy.json" }
    "panic-stepfunctions"       = { trust = "states-trust.json", policy = "states-policy.json" }
    "panic-hourly-states"       = { trust = "states-trust.json", policy = "hourly-states-policy.json" }
    "panic-scheduler"           = { trust = "scheduler-trust.json", policy = "scheduler-policy.json" }
    # new with Terraform
    "panic-mlflow"        = { trust = "sagemaker-trust.json", policy = "mlflow-artifacts-policy.json", description = "PANIC MLflow App: read and write its artifact store", policy_description = "MLflow artifact store under artifacts/mlflow/ only" }
    "panic-github-deploy" = { trust = "github-deploy-trust.json", policy = "github-deploy-policy.json", description = "GitHub Actions on main: upload training code, run the training pipeline", policy_description = "Upload training code and run the PANIC training pipeline" }
  }
}

module "storage" {
  source      = "../../modules/storage"
  bucket_name = local.bucket
}

module "iam" {
  source     = "../../modules/iam"
  policy_dir = "${local.repo_root}/infra/iam"
  roles      = local.roles

  depends_on = [aws_iam_openid_connect_provider.github]
}

module "data" {
  source    = "../../modules/data"
  repo_root = local.repo_root
  bucket    = module.storage.bucket
  levels    = local.levels

  depends_on = [module.iam]
}

module "ml" {
  source                   = "../../modules/ml"
  region                   = var.region
  account_id               = var.account_id
  bucket                   = module.storage.bucket
  levels                   = local.levels
  registry_levels          = ["row", "col", "bank", "server"]
  sagemaker_role_arn       = module.iam.role_arns["panic-sagemaker-execution"]
  mlflow_role_arn          = module.iam.role_arns["panic-mlflow"]
  pipeline_definition_file = "${local.repo_root}/ml/pipeline.json"
  live_model_version       = var.live_model_version
  shadow_model_version     = var.shadow_model_version
  retained_model_versions  = var.retained_model_versions
  paused                   = var.paused
  endpoint_memory_mb       = var.endpoint_memory_mb
  endpoint_max_concurrency = var.endpoint_max_concurrency

  depends_on = [module.iam] # roles must have their policies before SageMaker uses them
}

module "monitoring" {
  source              = "../../modules/monitoring"
  repo_root           = local.repo_root
  region              = var.region
  account_id          = var.account_id
  bucket              = module.storage.bucket
  paused              = var.paused
  sagemaker_role_arn  = module.iam.role_arns["panic-sagemaker-execution"]
  scheduler_role_arn  = module.iam.role_arns["panic-scheduler"]
  budget_limit_usd    = var.budget_limit_usd
  budget_alert_emails = var.budget_alert_emails
  evidently           = var.evidently
}

module "workflows" {
  source               = "../../modules/workflows"
  repo_root            = local.repo_root
  region               = var.region
  account_id           = var.account_id
  bucket               = module.storage.bucket
  audit_table          = module.storage.audit_table
  topic_arn            = module.monitoring.topic_arn
  role_arns            = module.iam.role_arns
  paused               = var.paused
  live_model_version   = var.live_model_version
  shadow_model_version = var.shadow_model_version
  model_thresholds     = var.model_thresholds
  dedup_hours          = var.dedup_hours
  sim_drill            = var.sim_drill
  log_retention_days   = var.log_retention_days
}

module "api" {
  source              = "../../modules/api"
  read_function_arn   = module.workflows.function_arns["panic-api"]
  decide_function_arn = module.workflows.function_arns["panic-decide"]
}

# ---- CI/CD: GitHub Actions signs in with short-lived OIDC tokens (no AWS keys stored in GitHub) ----
resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_github_oidc_provider ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

check "api_import_ids" {
  assert {
    condition     = length(var.api_route_ids) == 4 && length(var.api_integration_ids) == 2
    error_message = "api-ids.auto.tfvars.json is missing or incomplete. Before the first apply, run import-api-ids.ps1 so Terraform adopts the existing API routes instead of trying to create duplicates."
  }
}
