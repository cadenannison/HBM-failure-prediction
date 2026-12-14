# Storage and IAM, the modules everything else in environments/dev stands on, built from the same module code and
# the same policy documents (infra/iam/*.json). SageMaker, Step Functions, Scheduler, CodePipeline and the rest are
# not in LocalStack's free image; tests/ covers them with moto and text checks instead.

locals {
  repo_root = abspath("${path.root}/../../../..")

  # The component roles from environments/dev (not the GitHub OIDC role, which needs the account's identity provider)
  roles = {
    "panic-sagemaker-execution" = { trust = "sagemaker-trust.json", policy = "sagemaker-execution-policy.json" }
    "panic-glue-etl"            = { trust = "glue-trust.json", policy = "glue-etl-policy.json" }
    "panic-lambda-sim"          = { trust = "lambda-trust.json", policy = "lambda-sim-policy.json" }
    "panic-lambda-score"        = { trust = "lambda-trust.json", policy = "lambda-score-policy.json" }
    "panic-lambda-monitor"      = { trust = "lambda-trust.json", policy = "lambda-monitor-policy.json" }
    "panic-lambda-approval"     = { trust = "lambda-trust.json", policy = "lambda-approval-policy.json" }
    "panic-lambda-api"          = { trust = "lambda-trust.json", policy = "lambda-api-policy.json" }
    "panic-lambda-predict"      = { trust = "lambda-trust.json", policy = "lambda-predict-policy.json" }
    "panic-stepfunctions"       = { trust = "states-trust.json", policy = "states-policy.json" }
    "panic-hourly-states"       = { trust = "states-trust.json", policy = "hourly-states-policy.json" }
    "panic-scheduler"           = { trust = "scheduler-trust.json", policy = "scheduler-policy.json" }
    "panic-mlflow"              = { trust = "sagemaker-trust.json", policy = "mlflow-artifacts-policy.json" }
  }
}

module "storage" {
  source      = "../../modules/storage"
  bucket_name = "panic-local-data" # LocalStack only; no account number, so it never looks like a real account
}

module "iam" {
  source     = "../../modules/iam"
  policy_dir = "${local.repo_root}/infra/iam"
  roles      = local.roles
}
