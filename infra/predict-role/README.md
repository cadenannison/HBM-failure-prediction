# Bank demo execution role

This separate foundation stack creates `/panic-execution/panic-predict` and
`/aws/lambda/panic-predict` in account `278634873542`, Region `us-east-1`.
The role trusts only `lambda.amazonaws.com`. Its inline policy permits only
`sagemaker:InvokeEndpoint` on `panic-bank-shadow` and log stream creation/writes
inside that function's log group. Terraform creates the group, so the role has
no `logs:CreateLogGroup` grant. The existing platform-owned app boundary is
attached to satisfy the delegation contract in `infra/iam`.

Deploy with a platform identity, after the IAM foundation exists:

```powershell
terraform -chdir=infra/predict-role init
terraform -chdir=infra/predict-role plan -out=predict-role.tfplan
terraform -chdir=infra/predict-role apply predict-role.tfplan
```

After creating the role, merge the following into the existing local
`infra/iam/terraform.tfvars`. Preserve any other API IDs and execution-role
assignments. Review a fresh IAM plan before applying it.

```hcl
api_gateway_api_ids = ["o4ej27ytq7"]
execution_roles = {
  predict = {
    owner                    = "app"
    arn                      = "arn:aws:iam::278634873542:role/panic-execution/panic-predict"
    service                  = "lambda.amazonaws.com"
    permissions_boundary_arn = "arn:aws:iam::278634873542:policy/panic-boundaries/app"
  }
}
```

This enables the existing scoped `panic-app` policies to pass this role to
Lambda, manage its inline policies, and manage integrations/routes under the
existing PANIC API. Those API grants cover the assigned API, rather than only
`POST /predict`. Joe's direct MFA-authenticated IAM user already has
`AdministratorAccess`; these assignments support his optional scoped role.

The application component owns the Lambda code, integration, route, and Lambda
resource policy. Set the route authorization to `AWS_IAM`, omit integration
credentials (no API Gateway execution role), and grant API Gateway invocation
using `aws_lambda_permission` with:

```hcl
action         = "lambda:InvokeFunction"
function_name  = "panic-predict"
principal      = "apigateway.amazonaws.com"
source_account = "278634873542"
source_arn     = "arn:aws:execute-api:us-east-1:278634873542:o4ej27ytq7/*/POST/predict"
```

The application Terraform should reference the execution-role ARN above and
deploy after this stack. Do not also manage this role or log group in the
application's Terraform state. Inline policy ownership can be handed to the
application by moving/importing that resource between states; avoid having two
states manage the same inline policy.

The Flask request-signing identity needs `execute-api:Invoke` on
`arn:aws:execute-api:us-east-1:278634873542:o4ej27ytq7/*/POST/predict`.
Use a separate application identity for hosted Flask requests. These execution
role changes do not grant a Vercel identity or a local profile that permission.
