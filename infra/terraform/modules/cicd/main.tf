# PANIC CI/CD (Lab 4): CodePipeline + CodeBuild + manual approval, defined in the repo-root pipeline.yaml
# (CloudFormation, the class's template layout) and deployed here so one `tf.ps1 apply` builds it with the rest.
#   artifacts bucket   CodePipeline's working bucket, not the data bucket (deleted with its contents on destroy)
#   GitHub connection  created PENDING; a person authorizes it once in the console (pipeline.yaml header)
#   panic-cicd stack   CodeBuild project + role, pipeline + role, approvals topic, build-failure alarm
#   subscriptions      alert_emails also get approval requests and build failures

variable "account_id" {
  type = string
}

variable "github_repository" {
  type        = string
  description = "owner/repo"
}

variable "github_branch" {
  type    = string
  default = "main"
}

variable "template_file" {
  type        = string
  description = "path to pipeline.yaml"
}

variable "data_bucket" {
  type = string
}

variable "training_pipeline" {
  type = string
}

variable "notify_emails" {
  type    = list(string)
  default = []
}

locals {
  artifacts_bucket = "panic-dev-cicd-${var.account_id}"
}

resource "aws_s3_bucket" "artifacts" {
  bucket        = local.artifacts_bucket
  force_destroy = true # only pipeline hand-offs (source zips, test reports): nothing here is the only copy
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    id     = "expire-build-artifacts"
    status = "Enabled"
    filter {}
    expiration {
      days = 30
    }
    noncurrent_version_expiration {
      noncurrent_days = 1
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
  depends_on = [aws_s3_bucket_versioning.artifacts]
}

resource "aws_codeconnections_connection" "github" {
  name          = "panic-github"
  provider_type = "GitHub"
}

resource "aws_cloudformation_stack" "cicd" {
  name          = "panic-cicd"
  template_body = file(var.template_file)
  capabilities  = ["CAPABILITY_NAMED_IAM"]
  parameters = {
    ProjectName           = "panic"
    GitHubRepository      = var.github_repository
    GitHubBranch          = var.github_branch
    GitHubConnectionArn   = aws_codeconnections_connection.github.arn
    ArtifactsBucket       = aws_s3_bucket.artifacts.bucket
    DataBucket            = var.data_bucket
    SageMakerPipelineName = var.training_pipeline
  }

  depends_on = [aws_s3_bucket_public_access_block.artifacts, aws_s3_bucket_versioning.artifacts]
}

resource "aws_sns_topic_subscription" "approvals" {
  for_each  = toset(var.notify_emails)
  topic_arn = aws_cloudformation_stack.cicd.outputs["ModelApprovalTopicArn"]
  protocol  = "email"
  endpoint  = each.value
}

output "connection_arn" {
  value = aws_codeconnections_connection.github.arn
}

output "connection_status" {
  description = "PENDING until a person authorizes it in the console; the pipeline's Source stage fails until AVAILABLE"
  value       = aws_codeconnections_connection.github.connection_status
}

output "pipeline_name" {
  value = aws_cloudformation_stack.cicd.outputs["PipelineName"]
}

output "codebuild_project" {
  value = aws_cloudformation_stack.cicd.outputs["CodeBuildProjectName"]
}

output "approvals_topic_arn" {
  value = aws_cloudformation_stack.cicd.outputs["ModelApprovalTopicArn"]
}

output "build_failure_alarm" {
  value = aws_cloudformation_stack.cicd.outputs["BuildFailureAlarmName"]
}

output "artifacts_bucket" {
  value = aws_s3_bucket.artifacts.bucket
}
