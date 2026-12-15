<#
Permanent teardown, separate from the reversible teardown.ps1 pause.
Default: read-only inventory saved to build/destroy-plan.json.
See docs/destroy.md before using -Execute. This script never installs dependencies.
#>
[CmdletBinding()]
param(
    [string]$AwsProfile = "default",
    [string]$Python = "python",
    [string]$PlanPath = "build/destroy-plan.json",
    [switch]$IncludeNorthStar,
    [string[]]$ExtraIamUser = @(),
    [switch]$Execute,
    [string]$ConfirmAccount,
    [switch]$AcknowledgeDataLoss
)
$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
Push-Location $repo
try {
    $arguments = @((Join-Path $PSScriptRoot "destroy.py"), "--profile", $AwsProfile, "--plan", $PlanPath)
    if ($IncludeNorthStar) { $arguments += "--include-northstar" }
    foreach ($name in $ExtraIamUser) { $arguments += @("--extra-iam-user", $name) }
    if ($Execute) { $arguments += "--execute" }
    if ($ConfirmAccount) { $arguments += @("--confirm-account", $ConfirmAccount) }
    if ($AcknowledgeDataLoss) { $arguments += "--acknowledge-data-loss" }
    & $Python @arguments
    $result = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $result
