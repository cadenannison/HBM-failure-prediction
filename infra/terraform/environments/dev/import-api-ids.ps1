<#
  One time, before the first terraform apply: look up the ids of the hand-built API's routes and integrations
  and write them to api-ids.auto.tfvars.json, so imports.tf adopts them instead of creating duplicates.
    powershell -ExecutionPolicy Bypass -File infra\terraform\environments\dev\import-api-ids.ps1
  Commit the file it writes. CloudShell / Linux: import-api-ids.sh does the same.
#>
param([string]$AwsProfile = "panic")
$env:AWS_PROFILE = $AwsProfile
$Api = "o4ej27ytq7"

$routes = (aws apigatewayv2 get-routes --api-id $Api --region us-east-1 --output json | Out-String) | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { Write-Host "Could not read the API. Run: aws login --profile $AwsProfile"; exit 1 }
$integrations = (aws apigatewayv2 get-integrations --api-id $Api --region us-east-1 --output json | Out-String) | ConvertFrom-Json

$r = @{}
foreach ($x in $routes.Items) { $r[$x.RouteKey] = $x.RouteId }
$i = @{}
foreach ($x in $integrations.Items) {
  if ($x.IntegrationUri -like "*:function:panic-api") { $i["read"] = $x.IntegrationId }
  if ($x.IntegrationUri -like "*:function:panic-decide") { $i["decide"] = $x.IntegrationId }
}
if ($r.Count -ne 4 -or $i.Count -ne 2) { Write-Host "Expected 4 routes and 2 integrations, found $($r.Count) and $($i.Count)."; exit 1 }

$out = @{ api_route_ids = $r; api_integration_ids = $i } | ConvertTo-Json -Depth 3
Set-Content -Path (Join-Path $PSScriptRoot "api-ids.auto.tfvars.json") -Value $out -Encoding ascii
Write-Host "Wrote api-ids.auto.tfvars.json:"
Write-Host $out
