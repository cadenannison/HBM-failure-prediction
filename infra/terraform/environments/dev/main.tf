# PANIC, dev environment: the whole system as code.
#   storage     data bucket + DynamoDB audit log                     (data: never destroyed)
#   iam         one least-privilege role per component (infra/iam/*.json)
#   data        Glue data contract + Feature Store                   (Lab 2)
#   ml          MLflow App, training pipeline, registry, endpoints   (Labs 3, 4, 5)
#   workflows   Lambdas, hourly + action workflows, schedule
#   api         IAM-signed operator API (and POST /predict for the demo app)
#   predict     the demo app's on-demand bank, row and column prediction Lambda
#   monitoring  SNS, alarms, dashboard, Evidently drift, budget      (Labs 1, 6)
#   retraining  weekly and drift triggers for the training pipeline
#   cicd        CodePipeline + CodeBuild + manual approval (pipeline.yaml, buildspec.yml)  (Lab 4)
# Hosted in RJ's account 701145280839. How to deploy it there, pause, promote and roll back: ../../README.md

locals {
  repo_root = abspath("${path.root}/../../../..")
  bucket    = "panic-dev-data-${var.account_id}"
  levels    = ["row", "col", "bank"] # levels with a deployed model; the server model never passed the gate

  roles = merge({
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
    "panic-lambda-predict"      = { trust = "lambda-trust.json", policy = "lambda-predict-policy.json" }
    "panic-retrain-trigger"     = { trust = "retrain-trigger-trust.json", policy = "retrain-trigger-policy.json" }
    # new with Terraform
    "panic-mlflow"        = { trust = "sagemaker-trust.json", policy = "mlflow-artifacts-policy.json", description = "PANIC MLflow App: read and write its artifact store", policy_description = "MLflow artifact store under artifacts/mlflow/ only" }
    "panic-github-deploy" = { trust = "github-deploy-trust.json", policy = "github-deploy-policy.json", description = "GitHub Actions on main: upload training code, run the training pipeline", policy_description = "Upload training code and run the PANIC training pipeline" }
    }, var.demo_actions_enabled ? {
    "panic-lambda-demo-action" = { trust = "lambda-demo-action-trust.json", policy = "lambda-demo-action-policy.json" }
  } : {})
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
  pool_dir  = "${local.repo_root}/build/pool"

  depends_on = [module.iam]
}

# A new IAM role takes a few seconds to work everywhere. On Dec 12 the first apply created panic-mlflow's role and,
# within 5 seconds, the MLflow App: SageMaker could not assume the role yet (CloudTrail: 4x "unable to perform
# sts:AssumeRole"), and the app ended CreateFailed. This waits once, when the roles are new; later applies skip it.
resource "time_sleep" "iam_propagation" {
  create_duration = "30s"
  triggers = {
    roles = join(",", sort(values(module.iam.role_arns)))
  }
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
  demo_endpoint            = var.demo_endpoint
  endpoint_memory_mb       = var.endpoint_memory_mb
  endpoint_max_concurrency = var.endpoint_max_concurrency
  git_commit               = var.git_commit
  git_commit_time          = var.git_commit_time

  depends_on = [module.iam, time_sleep.iam_propagation] # roles must exist, have their policies, and work everywhere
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
  alert_emails        = var.alert_emails
  evidently           = var.evidently

  depends_on = [module.iam]
}

# Retraining triggers: they only start the pipeline, and a person still approves what it registers.
module "retraining" {
  source         = "../../modules/retraining"
  paused         = var.paused
  weekly_enabled = var.retraining.weekly_enabled
  drift_enabled  = var.retraining.drift_enabled
  schedule       = "cron(0 6 ? * SUN *)"
  timezone       = "America/Denver"
  pipeline_name  = module.ml.pipeline_name
  pipeline_arn   = "arn:aws:sagemaker:${var.region}:${var.account_id}:pipeline/${module.ml.pipeline_name}"
  role_arn       = module.iam.role_arns["panic-retrain-trigger"]

  depends_on = [module.iam]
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

  depends_on = [module.iam] # a new role can't be used until its policy is attached
}

module "predict" {
  source             = "../../modules/predict"
  repo_root          = local.repo_root
  role_arn           = module.iam.role_arns["panic-lambda-predict"]
  endpoint_name      = module.ml.demo_endpoint_name
  model_version      = var.live_model_version
  threshold          = var.model_thresholds[tostring(var.live_model_version)].bank
  log_retention_days = var.log_retention_days

  additional_models = {
    for level in ["row", "col"] : level => {
      endpoint_name = "panic-${level}"
      threshold     = var.model_thresholds[tostring(var.live_model_version)][level]
    }
  }

  demo_actions_enabled     = var.demo_actions_enabled
  demo_action_role_arn     = var.demo_actions_enabled ? module.iam.role_arns["panic-lambda-demo-action"] : null
  action_state_machine_arn = module.workflows.state_machine_arns["actions"]

  depends_on = [module.iam]
}

module "api" {
  source                   = "../../modules/api"
  read_function_arn        = module.workflows.function_arns["panic-api"]
  decide_function_arn      = module.workflows.function_arns["panic-decide"]
  predict_function_arn     = module.predict.function_arn
  demo_actions_enabled     = var.demo_actions_enabled
  demo_action_function_arn = module.predict.demo_action_function_arn
}

# ---- CI/CD (Lab 4): a push that changes the model code tests, trains, gates and asks for approval ----
module "cicd" {
  source            = "../../modules/cicd"
  account_id        = var.account_id
  github_repository = var.github_repository
  template_file     = "${local.repo_root}/pipeline.yaml"
  data_bucket       = module.storage.bucket
  training_pipeline = "panic-training" # by name, not module.ml: CI/CD can be built while the ML module is still failing
  notify_emails     = var.alert_emails
}

# ---- CI/CD: GitHub Actions signs in with short-lived OIDC tokens (no AWS keys stored in GitHub) ----
resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_github_oidc_provider ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

check "api_import_ids" {
  assert {
    condition     = !var.adopt_existing_stack || (length(var.api_route_ids) == 4 && length(var.api_integration_ids) == 2)
    error_message = "api-ids.auto.tfvars.json is missing or incomplete. Before the first apply, run import-api-ids.ps1 so Terraform adopts the existing API routes instead of trying to create duplicates."
  }
}
