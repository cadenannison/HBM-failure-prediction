<#
  Run Terraform for PANIC with your AWS CLI sign-in (Windows PowerShell 5.1 or later). From the repo root:
    powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 plan
    powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 apply
    powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 output
  Everything after the script name goes to terraform, which runs in infra/terraform/environments/dev
  (or in infra/terraform/bootstrap when the first word is bootstrap: tf.ps1 bootstrap apply,
  or in infra/iam, the team's users, when the first word is iam: tf.ps1 iam plan).
  Credentials: short-lived keys from `aws configure export-credentials`, which works with `aws login` profiles.
  Profile: panic, or set PANIC_AWS_PROFILE to use another.
#>
$TfDir = Join-Path $PSScriptRoot "environments\dev"
$TfArgs = $args
if ($args.Count -gt 0 -and $args[0] -eq "bootstrap") {
  # tf.ps1 bootstrap apply: the one-time state bucket (infra/terraform/bootstrap)
  $TfDir = Join-Path $PSScriptRoot "bootstrap"
  $TfArgs = @($args | Select-Object -Skip 1)
} elseif ($args.Count -gt 0 -and $args[0] -eq "iam") {
  # tf.ps1 iam plan: the team's IAM users and admin group (infra/iam, local state, infra/iam/README.md)
  $TfDir = Join-Path (Split-Path $PSScriptRoot -Parent) "iam"
  $TfArgs = @($args | Select-Object -Skip 1)
}
$AwsProfile = if ($env:PANIC_AWS_PROFILE) { $env:PANIC_AWS_PROFILE } else { "panic" }

if (-not (Get-Command terraform -ErrorAction SilentlyContinue)) {
  Write-Host "Terraform is not installed. Install it with:  winget install Hashicorp.Terraform"
  Write-Host "(then open a new window), or run from AWS CloudShell: see infra/terraform/README.md."
  exit 1
}

# Hand Terraform the profile's current credentials as environment variables
$lines = aws configure export-credentials --profile $AwsProfile --format env-no-export 2>$null
if ($LASTEXITCODE -ne 0 -or -not $lines) { Write-Host "Not signed in. Run: aws login --profile $AwsProfile"; exit 1 }
foreach ($line in $lines) {
  $i = $line.IndexOf("=")
  if ($i -gt 0) { Set-Item -Path ("Env:" + $line.Substring(0, $i)) -Value $line.Substring($i + 1) }
}
Remove-Item Env:AWS_PROFILE -ErrorAction SilentlyContinue
$env:AWS_DEFAULT_REGION = "us-east-1"

# Lineage for the training pipeline: the commit this is applied from (-dirty if ml/ has uncommitted edits)
$RepoRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$sha = git -C $RepoRoot rev-parse HEAD 2>$null
if ($LASTEXITCODE -eq 0 -and $sha) {
  if (git -C $RepoRoot status --porcelain -- ml) { $sha = "$sha-dirty" }
  $env:TF_VAR_git_commit = $sha
  # Commit time in UTC (yyyy-MM-ddTHH:mm:ssZ): stable between runs, so the pipeline only changes on a new commit
  $env:TF_VAR_git_commit_time = ([DateTimeOffset]::FromUnixTimeSeconds([int64](git -C $RepoRoot show -s --format=%ct HEAD))).UtcDateTime.ToString("yyyy-MM-ddTHH:mm:ssZ")
}

if (-not (Test-Path (Join-Path $TfDir ".terraform"))) {
  terraform "-chdir=$TfDir" init -input=false
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
terraform "-chdir=$TfDir" @TfArgs
exit $LASTEXITCODE
