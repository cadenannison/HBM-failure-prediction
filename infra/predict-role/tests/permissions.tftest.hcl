mock_provider "aws" {
  mock_data "aws_iam_policy" {
    defaults = {
      arn = "arn:aws:iam::278634873542:policy/panic-boundaries/app"
    }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:278634873542:log-group:/aws/lambda/panic-predict"
    }
  }
}

run "predict_runtime_is_scoped" {
  command = apply

  assert {
    condition = jsondecode(aws_iam_role.predict.assume_role_policy).Statement == [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
    error_message = "Only Lambda may assume the prediction role."
  }

  assert {
    condition = (
      aws_iam_role.predict.path == "/panic-execution/" &&
      aws_iam_role.predict.permissions_boundary == "arn:aws:iam::278634873542:policy/panic-boundaries/app"
    )
    error_message = "The execution role must meet the existing app delegation contract."
  }

  assert {
    condition = jsondecode(aws_iam_role_policy.predict.policy).Statement == [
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
        Resource = ["arn:aws:logs:us-east-1:278634873542:log-group:/aws/lambda/panic-predict:log-stream:*"]
      }
    ]
    error_message = "Runtime permissions must cover only the bank shadow endpoint and the function's own log streams."
  }
}
