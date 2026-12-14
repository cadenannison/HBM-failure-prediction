<#
  PANIC local validation (class Labs 1 and 2, make local-validate): apply the storage and IAM modules to LocalStack,
  check what they built, save the output as evidence, then throw it all away. No AWS account is touched.

  Needs: Docker Desktop running, terraform and the AWS CLI on PATH.
  Run from anywhere:  powershell -ExecutionPolicy Bypass -File scripts\validate-local.ps1
  Evidence:           docs\evidence\final-localstack-output.txt
#>
# Errors are caught by exit code ($LASTEXITCODE), not ErrorActionPreference = Stop: Windows PowerShell 5.1 turns
# docker's and terraform's progress lines on stderr into terminating errors under Stop (same approach as infra\train.ps1).
$Repo = Split-Path $PSScriptRoot -Parent
Set-Location $Repo
$LocalEnv = 'infra/terraform/environments/local'
$Out = Join-Path $Repo 'docs\evidence\final-localstack-output.txt'
New-Item -ItemType Directory -Force (Split-Path $Out) | Out-Null

function Invoke-Logged {
  # For docker and terraform: stdout and stderr both go to the evidence file, as plain text
  param([string]$Program, [string[]]$Arguments)
  & $Program @Arguments 2>&1 | ForEach-Object { "$_" }
  if ($LASTEXITCODE -ne 0) { throw "$Program $($Arguments -join ' ') failed with exit code $LASTEXITCODE" }
}
function Invoke-Checked {
  # For commands whose output is parsed: stdout only
  param([string]$Program, [string[]]$Arguments)
  $result = & $Program @Arguments
  if ($LASTEXITCODE -ne 0) { throw "$Program $($Arguments -join ' ') failed with exit code $LASTEXITCODE" }
  return $result
}
function Invoke-LocalAws {
  param([string[]]$Arguments)
  Invoke-Checked 'aws' (@('--endpoint-url', 'http://localhost:4566', '--region', 'us-east-1', '--output', 'json') + $Arguments)
}
function Test-Check {
  param([bool]$Ok, [string]$Name, [string]$Observed)
  $status = if ($Ok) { 'PASS' } else { 'FAIL'; $script:Failed++ }
  Write-Output ("{0}  {1}: {2}" -f $status, $Name, $Observed)
}

# Emulator credentials for this run only; the caller's profile and keys are restored at the end
$saved = @{ AWS_ACCESS_KEY_ID = $env:AWS_ACCESS_KEY_ID; AWS_SECRET_ACCESS_KEY = $env:AWS_SECRET_ACCESS_KEY;
            AWS_SESSION_TOKEN = $env:AWS_SESSION_TOKEN; AWS_PROFILE = $env:AWS_PROFILE }
$script:Failed = 0
try {
  $env:AWS_ACCESS_KEY_ID = 'test'
  $env:AWS_SECRET_ACCESS_KEY = 'test'
  $env:AWS_SESSION_TOKEN = $null
  $env:AWS_PROFILE = $null
  & {
    Write-Output "PANIC - LocalStack validation, $((Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm')) UTC"
    Write-Output ''
    Write-Output '== docker compose up'
    Invoke-Logged 'docker' @('compose', 'up', '-d', '--wait')
    Remove-Item -Force -ErrorAction SilentlyContinue "$LocalEnv/terraform.tfstate", "$LocalEnv/terraform.tfstate.backup"
    Write-Output '== terraform init'
    Invoke-Logged 'terraform' @("-chdir=$LocalEnv", 'init', '-input=false', '-no-color')
    Write-Output '== terraform apply'
    Invoke-Logged 'terraform' @("-chdir=$LocalEnv", 'apply', '-auto-approve', '-input=false', '-no-color')

    Write-Output ''
    Write-Output '== checks'
    $bucket = Invoke-Checked 'terraform' @("-chdir=$LocalEnv", 'output', '-raw', 'bucket')
    $table = Invoke-Checked 'terraform' @("-chdir=$LocalEnv", 'output', '-raw', 'audit_table')
    $who = (Invoke-LocalAws @('sts', 'get-caller-identity')) | Out-String | ConvertFrom-Json
    Test-Check ($who.Account -eq '000000000000') 'LocalStack account (not AWS)' $who.Account

    $versioning = (Invoke-LocalAws @('s3api', 'get-bucket-versioning', '--bucket', $bucket)) | Out-String | ConvertFrom-Json
    Test-Check ($versioning.Status -eq 'Enabled') "$bucket versioning" $versioning.Status
    $block = ((Invoke-LocalAws @('s3api', 'get-public-access-block', '--bucket', $bucket)) | Out-String | ConvertFrom-Json).PublicAccessBlockConfiguration
    $on = @($block.BlockPublicAcls, $block.IgnorePublicAcls, $block.BlockPublicPolicy, $block.RestrictPublicBuckets) | Where-Object { $_ }
    Test-Check ($on.Count -eq 4) "$bucket public access blocked" "$($on.Count)/4 settings on"
    $sse = ((Invoke-LocalAws @('s3api', 'get-bucket-encryption', '--bucket', $bucket)) | Out-String | ConvertFrom-Json).ServerSideEncryptionConfiguration.Rules[0].ApplyServerSideEncryptionByDefault.SSEAlgorithm
    Test-Check ($sse -eq 'AES256') "$bucket encryption" $sse

    $desc = ((Invoke-LocalAws @('dynamodb', 'describe-table', '--table-name', $table)) | Out-String | ConvertFrom-Json).Table
    Test-Check ($desc.TableStatus -eq 'ACTIVE') "DynamoDB $table" $desc.TableStatus
    $gsi = @($desc.GlobalSecondaryIndexes | ForEach-Object { $_.IndexName })
    Test-Check ($gsi -contains 'status-index') "$table status-index (pending approvals)" ($gsi -join ', ')

    # (...) | ForEach-Object unrolls the array: Windows PowerShell 5.1's ConvertFrom-Json emits a JSON array as one object
    $expected = @((Invoke-Checked 'terraform' @("-chdir=$LocalEnv", 'output', '-json', 'roles') | Out-String | ConvertFrom-Json) | ForEach-Object { $_ })
    $roles = @(((Invoke-LocalAws @('iam', 'list-roles')) | Out-String | ConvertFrom-Json).Roles | ForEach-Object { $_.RoleName })
    $missing = @($expected | Where-Object { $roles -notcontains $_ })
    Test-Check ($missing.Count -eq 0) 'IAM roles' "$($expected.Count - $missing.Count) of $($expected.Count) exist $($missing -join ' ')"
    foreach ($role in $expected) {
      $attached = @(((Invoke-LocalAws @('iam', 'list-attached-role-policies', '--role-name', $role)) | Out-String | ConvertFrom-Json).AttachedPolicies | ForEach-Object { $_.PolicyName })
      Test-Check ($attached -contains $role) "$role has its own policy" ($attached -join ', ')
    }
    Write-Output ''
    if ($script:Failed -eq 0) { Write-Output 'Result: PASSED (LocalStack validation complete)' } else { Write-Output "Result: FAILED ($script:Failed checks)" }
  } | Tee-Object -FilePath $Out
}
catch {
  Write-Output "FAIL  $($_.Exception.Message)" | Tee-Object -FilePath $Out -Append
  $script:Failed++
}
finally {
  foreach ($k in @($saved.Keys)) {
    if ($null -eq $saved[$k]) { Remove-Item "env:$k" -ErrorAction SilentlyContinue }
    else { Set-Item -Path "env:$k" -Value $saved[$k] }
  }
  # The data stores are prevent_destroy (on purpose, for the real account), so cleanup is: stop the emulator
  # (nothing persists) and forget the local state.
  & docker compose down 2>&1 | Out-Null
  Remove-Item -Force -ErrorAction SilentlyContinue "$LocalEnv/terraform.tfstate", "$LocalEnv/terraform.tfstate.backup"
}
Write-Output "Saved $Out"
if ($script:Failed -ne 0) { exit 1 }
