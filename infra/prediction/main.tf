locals {
  function_name = "panic-predict"
  endpoint_name = "panic-bank-demo"
  model_version = 4
  threshold     = 0.98
  route_arn     = "${data.aws_apigatewayv2_api.panic.execution_arn}/$default/POST/predict"

  bank_features = [
    for feature in jsondecode(file("${path.module}/../featurestore/panic-bank-features.json")).FeatureDefinitions :
    feature.FeatureName if feature.FeatureType == "Fractional"
  ]
}

data "aws_apigatewayv2_api" "panic" {
  api_id = "o4ej27ytq7"
}

# Reuse the registered model's saved serverless config under a demo-specific endpoint name.
resource "aws_sagemaker_endpoint" "bank" {
  name                 = local.endpoint_name
  endpoint_config_name = "panic-bank-v${local.model_version}"
}

resource "aws_cloudwatch_log_group" "predict" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 14
}

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "predict" {
  name               = local.function_name
  path               = "/panic-execution/"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

data "aws_iam_policy_document" "predict" {
  statement {
    sid       = "InvokeDemoEndpoint"
    actions   = ["sagemaker:InvokeEndpoint"]
    resources = [aws_sagemaker_endpoint.bank.arn]
  }

  statement {
    sid       = "WriteFunctionLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.predict.arn}:*"]
  }
}

resource "aws_iam_role_policy" "predict" {
  name   = "predict"
  role   = aws_iam_role.predict.id
  policy = data.aws_iam_policy_document.predict.json
}

data "archive_file" "predict" {
  type        = "zip"
  source_file = "${path.module}/../../lambdas/predict/app.py"
  output_path = "${path.module}/panic-predict.zip"
}

resource "aws_lambda_function" "predict" {
  function_name    = local.function_name
  role             = aws_iam_role.predict.arn
  runtime          = "python3.12"
  handler          = "app.handler"
  filename         = data.archive_file.predict.output_path
  source_code_hash = data.archive_file.predict.output_base64sha256
  memory_size      = 256
  timeout          = 27

  environment {
    variables = {
      ENDPOINT_NAME = aws_sagemaker_endpoint.bank.name
      FEATURE_NAMES = jsonencode(local.bank_features)
      MODEL_VERSION = tostring(local.model_version)
      THRESHOLD     = tostring(local.threshold)
    }
  }

  depends_on = [aws_iam_role_policy.predict]
}

resource "aws_lambda_permission" "api" {
  statement_id  = "AllowPanicPredictRoute"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.predict.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = local.route_arn
}

resource "aws_apigatewayv2_integration" "predict" {
  api_id                 = data.aws_apigatewayv2_api.panic.id
  integration_type       = "AWS_PROXY"
  integration_method     = "POST"
  integration_uri        = aws_lambda_function.predict.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 29000
}

resource "aws_apigatewayv2_route" "predict" {
  api_id             = data.aws_apigatewayv2_api.panic.id
  route_key          = "POST /predict"
  authorization_type = "AWS_IAM"
  target             = "integrations/${aws_apigatewayv2_integration.predict.id}"

  depends_on = [aws_lambda_permission.api]
}

output "prediction_url" {
  description = "IAM-authenticated bank prediction URL."
  value       = "${data.aws_apigatewayv2_api.panic.api_endpoint}/predict"
}

output "prediction_route_arn" {
  description = "Scope execute-api:Invoke for the calling app to this route."
  value       = local.route_arn
}
