# PANIC Terraform bootstrap: the S3 bucket that stores the state of environments/dev (the Lab 1 "remote state" step).
# A backend cannot create the bucket it lives in, so this tiny root module runs once, with local state, before
# anything else:
#   terraform -chdir=infra/terraform/bootstrap init
#   terraform -chdir=infra/terraform/bootstrap apply
# State locking uses S3's own lock file (use_lockfile in environments/dev), so no DynamoDB lock table is needed.

terraform {
  required_version = ">= 1.10.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.40"
    }
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["701145280839"]
  default_tags {
    tags = { project = "panic", course = "cs401r", managed_by = "terraform" }
  }
}

resource "aws_s3_bucket" "state" {
  bucket = "panic-tfstate-701145280839"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled" # every state change is kept, so a bad apply can be rolled back
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

output "state_bucket" {
  value = aws_s3_bucket.state.bucket
}
