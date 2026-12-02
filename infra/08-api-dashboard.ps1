<#
  PANIC step 08: operator API (API Gateway HTTP API, IAM-signed) and the Streamlit control room.
  panic-api (Lambda, read-only) serves GET /summary, /alerts, /scores; panic-decide serves POST /decisions.
  Every route uses AWS_IAM authorization: an unsigned request gets 403 Forbidden, and the audit log records
  the signed caller as decided_by.
  Run Dec 1, 2026 (done): API o4ej27ytq7 created, unsigned curl returned {"message":"Forbidden"}.
  Run from the repo root.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }

# Role for the read-only API Lambda
aws iam create-role --role-name panic-lambda-api --assume-role-policy-document file://infra/iam/lambda-trust.json --tags Key=project,Value=panic Key=course,Value=cs401r --query Role.Arn --output text
aws iam create-policy --policy-name panic-lambda-api --policy-document file://infra/iam/lambda-api-policy.json --tags Key=project,Value=panic Key=course,Value=cs401r --query Policy.Arn --output text
aws iam attach-role-policy --role-name panic-lambda-api --policy-arn arn:aws:iam::278634873542:policy/panic-lambda-api
Start-Sleep 15

# API Lambda, and panic-decide updated to take the approver from the signed caller
foreach ($f in "api","decide") { Compress-Archive -Path "lambdas\$f\app.py" -DestinationPath "build\$f.zip" -Force }
aws lambda create-function --function-name panic-api --runtime python3.12 --handler app.handler --role arn:aws:iam::278634873542:role/panic-lambda-api --zip-file fileb://build/api.zip --timeout 30 --memory-size 256 --environment "Variables={BUCKET=panic-dev-data-278634873542,TABLE=panic-audit}" --tags project=panic,course=cs401r --query FunctionArn --output text
aws lambda update-function-code --function-name panic-decide --zip-file fileb://build/decide.zip --query LastModified --output text

# HTTP API: two Lambda integrations, four IAM-protected routes, auto-deployed default stage
$Api = aws apigatewayv2 create-api --name panic-api --protocol-type HTTP --description "PANIC operator API (IAM-signed)" --tags project=panic,course=cs401r --query ApiId --output text; $Api
$IntRead = aws apigatewayv2 create-integration --api-id $Api --integration-type AWS_PROXY --integration-uri arn:aws:lambda:us-east-1:278634873542:function:panic-api --payload-format-version 2.0 --query IntegrationId --output text
$IntDecide = aws apigatewayv2 create-integration --api-id $Api --integration-type AWS_PROXY --integration-uri arn:aws:lambda:us-east-1:278634873542:function:panic-decide --payload-format-version 2.0 --query IntegrationId --output text
foreach ($r in "GET /summary","GET /alerts","GET /scores") { aws apigatewayv2 create-route --api-id $Api --route-key $r --target "integrations/$IntRead" --authorization-type AWS_IAM --query RouteKey --output text }
aws apigatewayv2 create-route --api-id $Api --route-key "POST /decisions" --target "integrations/$IntDecide" --authorization-type AWS_IAM --query RouteKey --output text
aws apigatewayv2 create-stage --api-id $Api --stage-name '$default' --auto-deploy --query StageName --output text

# Only this API may invoke the two Lambdas
foreach ($fn in "panic-api","panic-decide") { aws lambda add-permission --function-name $fn --statement-id "apigw-$Api" --action lambda:InvokeFunction --principal apigateway.amazonaws.com --source-arn "arn:aws:execute-api:us-east-1:278634873542:$Api/*/*" --query Statement --output text | Out-Null }
$Url = "https://$Api.execute-api.us-east-1.amazonaws.com"; $Url

# Unsigned request must be refused: expect {"message":"Forbidden"}
curl.exe -s "$Url/summary"

# Control room. botocore[crt] is needed when the profile signs in with `aws login`.
python -m pip install streamlit requests boto3 "botocore[crt]"
$env:PANIC_API_URL = $Url; python -m streamlit run app\dashboard.py
