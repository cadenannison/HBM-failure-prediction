# PANIC operator API: an HTTP API where every route needs an IAM-signed request (SigV4). Unsigned callers get 403,
# and panic-decide records the signed caller as the approver, so a decision can't be made under someone else's name.
#   GET /summary, /alerts, /scores -> panic-api (read-only)      POST /decisions -> panic-decide
#   POST /predict -> panic-predict (one bank snapshot through the demo endpoint, for the demo app; module predict)

variable "read_function_arn" {
  type = string
}

variable "decide_function_arn" {
  type = string
}

variable "predict_function_arn" {
  type = string
}

variable "demo_actions_enabled" {
  type = bool
}

variable "demo_action_function_arn" {
  type     = string
  nullable = true
}

locals {
  functions = merge(
    { read = var.read_function_arn, decide = var.decide_function_arn, predict = var.predict_function_arn },
    var.demo_actions_enabled ? { demo_action = var.demo_action_function_arn } : {},
  )
  routes = merge(
    {
      "GET /summary"    = "read"
      "GET /alerts"     = "read"
      "GET /scores"     = "read"
      "POST /decisions" = "decide"
      "POST /predict"   = "predict"
    },
    var.demo_actions_enabled ? { "POST /demo/actions" = "demo_action" } : {},
  )
  function_names = { for k, arn in local.functions : k => element(split(":", arn), length(split(":", arn)) - 1) }
}

resource "aws_apigatewayv2_api" "this" {
  name          = "panic-api"
  protocol_type = "HTTP"
  description   = "PANIC operator API (IAM-signed)"
}

resource "aws_apigatewayv2_integration" "this" {
  for_each               = local.functions
  api_id                 = aws_apigatewayv2_api.this.id
  integration_type       = "AWS_PROXY"
  integration_method     = "POST"
  integration_uri        = each.value
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "this" {
  for_each           = local.routes
  api_id             = aws_apigatewayv2_api.this.id
  route_key          = each.key
  target             = "integrations/${aws_apigatewayv2_integration.this[each.value].id}"
  authorization_type = "AWS_IAM"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.this.id
  name        = "$default"
  auto_deploy = true
}

# Only this API may invoke its Lambdas
resource "aws_lambda_permission" "invoke" {
  for_each      = local.function_names
  function_name = each.value
  statement_id  = "apigw-${aws_apigatewayv2_api.this.id}"
  action        = "lambda:InvokeFunction"
  principal     = "apigateway.amazonaws.com"
  source_arn    = each.key == "demo_action" ? "${aws_apigatewayv2_api.this.execution_arn}/$default/POST/demo/actions" : "${aws_apigatewayv2_api.this.execution_arn}/*/*"
}

# The identity the hosted demo app (Vercel) signs its API calls with. It exists only while demo_actions_enabled is true, so
# pausing or tearing down removes it. It may invoke exactly the six routes the app uses and nothing else. Its access key
# is created by hand and pasted into Vercel, never here: a key made by Terraform would sit in the state file.
# panic-decide additionally refuses this identity for any request that is not a demo-bank-* one (lambdas/decide).
resource "aws_iam_user" "demo_app" {
  count         = var.demo_actions_enabled ? 1 : 0
  name          = "panic-demo-app" # lambdas/decide/app.py DEMO_CALLER must match
  path          = "/panic-demo/"
  force_destroy = true # teardown still works after someone made an access key by hand
}

resource "aws_iam_user_policy" "demo_app" {
  count = var.demo_actions_enabled ? 1 : 0
  name  = "invoke-demo-routes"
  user  = aws_iam_user.demo_app[0].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid    = "InvokeTheSixDemoRoutes"
      Effect = "Allow"
      Action = ["execute-api:Invoke"]
      Resource = [
        "${aws_apigatewayv2_api.this.execution_arn}/$default/GET/summary",
        "${aws_apigatewayv2_api.this.execution_arn}/$default/GET/alerts",
        "${aws_apigatewayv2_api.this.execution_arn}/$default/GET/scores",
        "${aws_apigatewayv2_api.this.execution_arn}/$default/POST/predict",
        "${aws_apigatewayv2_api.this.execution_arn}/$default/POST/demo/actions",
        "${aws_apigatewayv2_api.this.execution_arn}/$default/POST/decisions",
      ]
    }]
  })
}

output "demo_app_user_name" {
  description = "IAM user for the hosted demo app; null unless demo_actions_enabled. Make its access key by hand."
  value       = var.demo_actions_enabled ? aws_iam_user.demo_app[0].name : null
}

output "api_id" {
  value = aws_apigatewayv2_api.this.id
}

output "url" {
  value = aws_apigatewayv2_api.this.api_endpoint
}

output "predict_route_arn" {
  description = "Scope the demo app's execute-api:Invoke to this route."
  value       = "${aws_apigatewayv2_api.this.execution_arn}/$default/POST/predict"
}
