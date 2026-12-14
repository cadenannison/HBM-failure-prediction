output "paused" {
  value = var.paused
}

output "api_url" {
  description = "Set PANIC_API_URL to this for the Streamlit control room (app/dashboard.py)."
  value       = module.api.url
}

output "prediction_url" {
  description = "The demo app's IAM-signed POST /predict (request contract: app/README.md)."
  value       = "${module.api.url}/predict"
}

output "prediction_route_arn" {
  description = "Scope the demo app's execute-api:Invoke to this route."
  value       = module.api.predict_route_arn
}

output "mlflow_app_arn" {
  description = "MLFLOW_TRACKING_URI for laptop runs (pip install -r requirements-mlflow.txt)."
  value       = module.ml.mlflow_app_arn
}

output "training_pipeline" {
  value = module.ml.pipeline_name
}

output "endpoints" {
  description = "Endpoint => endpoint config (panic-<level>-v<registry version>). Empty while paused."
  value       = module.ml.endpoints
}

output "live_model" {
  value = "v${var.live_model_version}${var.shadow_model_version == null ? "" : ", shadow v${var.shadow_model_version}"}"
}

output "github_deploy_role_arn" {
  description = "role-to-assume for .github/workflows/train.yml"
  value       = module.iam.role_arns["panic-github-deploy"]
}

output "alarms" {
  value = module.monitoring.alarm_names
}

output "cicd" {
  description = "CodePipeline (Lab 4). The GitHub connection is PENDING until authorized once in the console."
  value = {
    pipeline            = module.cicd.pipeline_name
    codebuild_project   = module.cicd.codebuild_project
    github_connection   = module.cicd.connection_arn
    connection_status   = module.cicd.connection_status
    approvals_topic     = module.cicd.approvals_topic_arn
    build_failure_alarm = module.cicd.build_failure_alarm
  }
}
