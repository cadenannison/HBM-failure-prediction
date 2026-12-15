terraform {
  required_version = ">= 1.9.0, < 2.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["278634873542"]

  default_tags {
    tags = { Project = "PANIC", Environment = "dev", ManagedBy = "Terraform" }
  }
}

# Created by infra/iam. This boundary is a ceiling, not a permission grant.
data "aws_iam_policy" "app_boundary" {
  arn = "arn:aws:iam::278634873542:policy/panic-boundaries/app"
}

resource "aws_cloudwatch_log_group" "predict" {
  name = "/aws/lambda/panic-predict"
}

resource "aws_iam_role" "predict" {
  name                 = "panic-predict"
  path                 = "/panic-execution/"
  description          = "PANIC bank demo Lambda: bank shadow inference and own logs"
  permissions_boundary = data.aws_iam_policy.app_boundary.arn
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "predict" {
  name = "panic-predict-runtime"
  role = aws_iam_role.predict.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "InvokeBankShadow"
        Effect   = "Allow"
        Action   = ["sagemaker:InvokeEndpoint"]
        Resource = ["arn:aws:sagemaker:us-east-1:278634873542:endpoint/panic-bank-shadow"]
      },
      {
        Sid      = "WriteOwnLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = ["${aws_cloudwatch_log_group.predict.arn}:log-stream:*"]
      }
    ]
  })
}

output "execution_role_arn" {
  value       = aws_iam_role.predict.arn
  description = "Execution role to assign to panic-predict; delegate via infra/iam after this stack is applied."
}

output "log_group_name" {
  value = aws_cloudwatch_log_group.predict.name
}
