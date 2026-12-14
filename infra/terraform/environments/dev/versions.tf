terraform {
  required_version = ">= 1.10.0" # S3 native state locking (use_lockfile); import blocks with for_each

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.40" # aws_sagemaker_mlflow_app (6.35) and DynamoDB GSI key_schema (6.29)
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
    time = {
      source  = "hashicorp/time"
      version = "~> 0.12" # time_sleep: give new IAM roles time to work before SageMaker uses them
    }
  }

  # State lives in S3 (created once by ../../bootstrap), so the whole team shares one view of what exists.
  backend "s3" {
    bucket       = "panic-tfstate-701145280839"
    key          = "dev/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id] # refuse to run against any other account

  default_tags {
    tags = { project = "panic", course = "cs401r", managed_by = "terraform" }
  }
}
