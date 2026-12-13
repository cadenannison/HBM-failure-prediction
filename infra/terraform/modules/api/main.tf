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
