# PANIC data layer (Lab 2): the Glue data-contract job and the SageMaker Feature Store groups.
# Definitions come from the same JSON files the hand-built version used (infra/glue, infra/featurestore).

variable "repo_root" {
  type = string
}

variable "bucket" {
  type = string
}

variable "levels" {
  type = list(string)
}

variable "pool_dir" {
  type        = string
  description = "Replay pool written by `python sim/fleet_simulator.py --export-pool build/pool`."
}

locals {
  glue_job = jsondecode(file("${var.repo_root}/infra/glue/panic-validate-ingest.json"))
  feature_groups = {
    for level in var.levels :
    level => jsondecode(file("${var.repo_root}/infra/featurestore/panic-${level}-features.json"))
  }
}

# ---- Data the system starts from (Lab 1: the dataset in S3) ----
# Training tables for the pipeline (s3://<bucket>/processed/calchas/), straight from the repo's copy of Calchas.
locals {
  training_dir   = "${var.repo_root}/sources/03-dataset/calchas-data/processed_data"
  training_files = fileset(local.training_dir, "*.csv")
  pool_files     = fileset(var.pool_dir, "*/*.csv")
}

resource "aws_s3_object" "training_data" {
  for_each     = local.training_files
  bucket       = var.bucket
  key          = "processed/calchas/${each.key}"
  source       = "${local.training_dir}/${each.key}"
  etag         = filemd5("${local.training_dir}/${each.key}")
  content_type = "text/csv"
}

# Replay pool for the simulated fleet (s3://<bucket>/simulation/pool/<level>/): the held-out stretches the models
# never trained on, generated from the same tables. Without it the hourly tick has nothing to replay.
resource "aws_s3_object" "replay_pool" {
  for_each     = local.pool_files
  bucket       = var.bucket
  key          = "simulation/pool/${each.key}"
  source       = "${var.pool_dir}/${each.key}"
  etag         = filemd5("${var.pool_dir}/${each.key}")
  content_type = "text/csv"
}

check "replay_pool_present" {
  assert {
    condition     = length(local.pool_files) == 2 * length(var.levels)
    error_message = "build/pool is missing or incomplete, so the fleet simulator would have nothing to replay. Run: python sim/fleet_simulator.py --export-pool build/pool, then plan again."
  }
}

# The data contract code, uploaded where the Glue job runs it from. A change to the file is a change in the plan.
resource "aws_s3_object" "glue_script" {
  bucket       = var.bucket
  key          = "artifacts/code/glue/validate_and_ingest.py"
  source       = "${var.repo_root}/glue/validate_and_ingest.py"
  etag         = filemd5("${var.repo_root}/glue/validate_and_ingest.py")
  content_type = "text/x-python"
}

resource "aws_glue_job" "validate_ingest" {
  name              = local.glue_job.Name
  description       = local.glue_job.Description
  role_arn          = local.glue_job.Role
  glue_version      = local.glue_job.GlueVersion
  max_capacity      = local.glue_job.MaxCapacity
  timeout           = local.glue_job.Timeout
  default_arguments = local.glue_job.DefaultArguments

  command {
    name            = local.glue_job.Command.Name
    script_location = "s3://${var.bucket}/${aws_s3_object.glue_script.key}"
    python_version  = local.glue_job.Command.PythonVersion
  }
}

# Features for training (offline store, S3 + Glue table) and for live scoring (online store).
resource "aws_sagemaker_feature_group" "this" {
  for_each                       = local.feature_groups
  feature_group_name             = each.value.FeatureGroupName
  record_identifier_feature_name = each.value.RecordIdentifierFeatureName
  event_time_feature_name        = each.value.EventTimeFeatureName
  description                    = each.value.Description
  role_arn                       = each.value.RoleArn

  dynamic "feature_definition" {
    for_each = each.value.FeatureDefinitions
    content {
      feature_name = feature_definition.value.FeatureName
      feature_type = feature_definition.value.FeatureType
    }
  }

  online_store_config {
    enable_online_store = each.value.OnlineStoreConfig.EnableOnlineStore
  }

  offline_store_config {
    disable_glue_table_creation = each.value.OfflineStoreConfig.DisableGlueTableCreation
    s3_storage_config {
      s3_uri = each.value.OfflineStoreConfig.S3StorageConfig.S3Uri
    }
  }

  lifecycle {
    prevent_destroy = true
    # Almost every feature group setting forces a replacement, which would drop the stored features.
    # Schema changes are a deliberate migration (new group), never a side effect of an apply.
    ignore_changes = [feature_definition, online_store_config, offline_store_config, description, role_arn]
  }
}

output "glue_job_name" {
  value = aws_glue_job.validate_ingest.name
}
