terraform {
  required_version = ">= 1.5.0"

  required_providers {
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.23"
    }
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["278634873542"]

  default_tags {
    tags = {
      project = "panic"
      course  = "cs401r"
    }
  }
}
