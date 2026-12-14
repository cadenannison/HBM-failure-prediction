# environments/local: the same modules as environments/dev, pointed at LocalStack (docker-compose.yml) instead of
# AWS. Class pattern (Labs 1 and 2, `make local-validate`): prove the modules apply cleanly before they touch the
# account. Nothing here costs money. No backend block: local state, thrown away after each run.

terraform {
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.40" # same as environments/dev
    }
  }
}

provider "aws" {
  region = "us-east-1"

  # LocalStack accepts any credentials; these keep the provider away from your real profile
  access_key = "test"
  secret_key = "test"

  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  skip_region_validation      = true
  s3_use_path_style           = true

  endpoints {
    dynamodb = "http://localhost:4566"
    iam      = "http://localhost:4566"
    s3       = "http://localhost:4566"
    sts      = "http://localhost:4566"
  }

  default_tags {
    tags = { project = "panic", environment = "local", managed_by = "terraform" }
  }
}
