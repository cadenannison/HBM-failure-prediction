<#
  PANIC failure drills: break one thing on purpose, watch the alarm fire, put it back, keep the proof.
  A person runs this by hand, one drill per call. It changes the shared live system, so say so in the team chat
  first and say when you are done (docs/testing-guide.md, Level 4; docs/runbook.md, "Run the failure drills").

  Drills     -Drill drift          TEMP_SHIFT=1.05 on panic-sim-tick   expect panic-drift in ALARM (3 drifted hours, up to 270 min)
             -Drill data-quality   BAD_SHARE=0.10 on panic-sim-tick    expect panic-data-quality in ALARM (up to 120 min)
             -Drill refused-hour   BAD_SHARE=0.30 on panic-sim-tick    expect panic-hourly-failed on the next run (up to 90 min)
             -Drill missed-hour    panic-hourly schedule disabled      expect panic-hourly-missed (up to 180 min)
             -Drill rollback-plan  changes nothing: saves the promote and rollback commands for the shadow version
  -Restore   puts the sim-tick environment (BUCKET only) and the schedule back, without running a drill.

  Every drill prints the alarm state before, checks the alarm every 5 minutes up to its limit, always restores in a
  finally block (also on Ctrl+C), and saves the alarm history to docs\evidence\drill-<name>-<yyyyMMdd-HHmm>.txt.
  The sim-tick environment is replaced as a whole, so BUCKET stays in every update.

  Run:   powershell -ExecutionPolicy Bypass -File infra\12-drills.ps1 -Drill drift
         powershell -ExecutionPolicy Bypass -File infra\12-drills.ps1 -Restore
         add -Yes to skip the question, -AwsProfile <name> if your profile is not called panic,
         -ShadowVersion <n> for rollback-plan (default: SHADOW_VERSION on panic-score-hour)
#>
param(
  [ValidateSet("drift", "data-quality", "refused-hour", "missed-hour", "rollback-plan")][string]$Drill,
  [switch]$Restore,
  [switch]$Yes,
  [string]$AwsProfile = "panic",
  [string]$ShadowVersion
)

Set-Location (Split-Path $PSScriptRoot -Parent)   # repo root, so the file:// paths below resolve
$env:AWS_PROFILE = $AwsProfile
$env:AWS_DEFAULT_REGION = "us-east-1"
$Acct = "278634873542"
$B = "panic-dev-data-$Acct"
$PollSeconds = 300

if ((-not $Drill) -and (-not $Restore)) {
  Write-Host "Say which drill: -Drill drift | data-quality | refused-hour | missed-hour | rollback-plan, or -Restore."
  exit 1
}
if ($Drill -and $Restore) { Write-Host "Use -Drill or -Restore, not both."; exit 1 }

$who = aws sts get-caller-identity --query Account --output text 2>$null
if ($LASTEXITCODE -ne 0) { Write-Host "Not signed in. Run: aws login --profile $AwsProfile"; exit 1 }
if ($who -ne $Acct) { Write-Host "Wrong account: $who (expected $Acct)"; exit 1 }

# ---- what each drill changes, which alarm it waits for, and how long it waits ----
$Drills = @{
  "drift"        = @{ What = "env";      Vars = @{ TEMP_SHIFT = "1.05" }; Alarm = "panic-drift";         LimitMin = 270; Expect = "panic-drift in ALARM after 3 drifted hours" }
  "data-quality" = @{ What = "env";      Vars = @{ BAD_SHARE = "0.10" };  Alarm = "panic-data-quality";  LimitMin = 120; Expect = "panic-data-quality in ALARM within 2 hours" }
  "refused-hour" = @{ What = "env";      Vars = @{ BAD_SHARE = "0.30" };  Alarm = "panic-hourly-failed"; LimitMin = 90;  Expect = "panic-hourly-failed on the next run" }
  "missed-hour"  = @{ What = "schedule"; Vars = @{};                      Alarm = "panic-hourly-missed"; LimitMin = 180; Expect = "panic-hourly-missed after 2 hours with no successful run" }
}

# ---- helpers ----
# The Lambda environment is replaced as a whole, so every update starts from BUCKET and adds only the drill's variables.
function Set-SimEnv($extra) {
  $vars = [ordered]@{ BUCKET = $B }
  foreach ($k in $extra.Keys) { $vars[$k] = [string]$extra[$k] }
  New-Item -ItemType Directory -Force build | Out-Null
  @{ Variables = $vars } | ConvertTo-Json -Depth 4 | Set-Content -Encoding ascii build\drill-env.json
  aws lambda update-function-configuration --function-name panic-sim-tick --environment file://build/drill-env.json --query LastUpdateStatus --output text | Out-Null
  if ($LASTEXITCODE -ne 0) { return $false }
  aws lambda wait function-updated --function-name panic-sim-tick
  return ($LASTEXITCODE -eq 0)
}

function Restore-Environment {
  if (Set-SimEnv @{}) { Write-Host "     panic-sim-tick environment: BUCKET only"; return $true }
  Write-Host "     COULD NOT RESTORE panic-sim-tick. Run: powershell -ExecutionPolicy Bypass -File infra\12-drills.ps1 -Restore"
  return $false
}

function Disable-Schedule {
  aws scheduler update-schedule --name panic-hourly --schedule-expression "cron(5 * * * ? *)" --flexible-time-window Mode=OFF --target file://infra/scheduler/panic-hourly-target.json --description "PANIC hourly tick: simulate, check and load, score" --state DISABLED --query ScheduleArn --output text | Out-Null
  return ($LASTEXITCODE -eq 0)
}

function Enable-Schedule {
  aws scheduler update-schedule --name panic-hourly --schedule-expression "cron(5 * * * ? *)" --flexible-time-window Mode=OFF --target file://infra/scheduler/panic-hourly-target.json --description "PANIC hourly tick: simulate, check and load, score" --state ENABLED --query ScheduleArn --output text | Out-Null
  if ($LASTEXITCODE -eq 0) { Write-Host "     panic-hourly schedule: ENABLED"; return $true }
  Write-Host "     COULD NOT RE-ENABLE the schedule. Run: powershell -ExecutionPolicy Bypass -File infra\12-drills.ps1 -Restore"
  return $false
}

function Get-AlarmState($name) {
  $s = aws cloudwatch describe-alarms --alarm-names $name --query "MetricAlarms[0].StateValue" --output text 2>$null
  if ($LASTEXITCODE -ne 0 -or -not $s -or $s -eq "None") { return "UNKNOWN" }
  return $s
}

function Get-SystemRunning {
  $s = aws sagemaker describe-endpoint --endpoint-name panic-row --query EndpointStatus --output text 2>$null
  return ($LASTEXITCODE -eq 0 -and $s -eq "InService")
}

function Save-Evidence($path, $lines) {
  New-Item -ItemType Directory -Force docs\evidence | Out-Null
  $lines | Set-Content -Encoding ascii $path
  Write-Host "     evidence saved to $path"
}

$stamp = Get-Date -Format "yyyyMMdd-HHmm"

# ---- -Restore: put everything back, no drill ----
if ($Restore) {
  Write-Host "Restoring PANIC after a drill"
  $envOk = Restore-Environment
  if (Get-SystemRunning) {
    $schedOk = Enable-Schedule
  } else {
    $schedOk = $true
    Write-Host "     panic-row is not InService: the system is paused, so the schedule stays off. infra\rebuild.ps1 turns it on."
  }
  if ($envOk -and $schedOk) { Write-Host "Restored. Tell the team the drill is over."; exit 0 }
  exit 1
}

# ---- rollback-plan: changes nothing in AWS ----
if ($Drill -eq "rollback-plan") {
  $v = $ShadowVersion
  if (-not $v) { $v = aws lambda get-function-configuration --function-name panic-score-hour --query Environment.Variables.SHADOW_VERSION --output text 2>$null }
  if (-not $v -or $v -eq "None") { Write-Host "No shadow version found on panic-score-hour. Pass -ShadowVersion <n>."; exit 1 }
  Write-Host "Rollback plan for shadow version $v (reads AWS, changes nothing; writes build\rollout-v$v.json locally)"
  $out = python reliability/promote.py plan --version $v --force-plan --profile $AwsProfile --out "build/rollout-v$v.json" 2>&1
  $code = $LASTEXITCODE
  $out | ForEach-Object { Write-Host "     $_" }
  $path = "docs\evidence\rollback-plan-$stamp.txt"
  $head = @(
    "PANIC rollback plan, shadow version $v",
    "Saved (UTC): $((Get-Date).ToUniversalTime().ToString('s'))Z",
    "Command: python reliability/promote.py plan --version $v --force-plan",
    "Exit code: $code  (1 means the promotion gate has not passed yet; the plan is printed anyway as a rehearsal)",
    "Nothing was promoted and nothing in AWS was changed.",
    ""
  )
  Save-Evidence $path ($head + @($out | ForEach-Object { "$_" }))
  if (-not ($out -match "Rollback")) { Write-Host "No rollback commands in the output. See the lines above."; exit 1 }
  Write-Host "One-step rollback is ready: the rollback commands are in $path"
  exit 0
}

# ---- a live drill ----
$d = $Drills[$Drill]
$alarm = $d.Alarm
Write-Host "Drill: $Drill. Expect: $($d.Expect). Waits up to $($d.LimitMin) minutes."

# Checks first: a drill on a paused or already-broken system proves nothing and can confuse the team.
if (-not (Get-SystemRunning)) { Write-Host "panic-row is not InService: the system is paused. Run infra\rebuild.ps1 first."; exit 1 }
$sched = aws scheduler get-schedule --name panic-hourly --query State --output text
if ($sched -ne "ENABLED") { Write-Host "The hourly schedule is $sched. Run infra\rebuild.ps1 (or -Restore) first."; exit 1 }
$actions = aws cloudwatch describe-alarms --alarm-names $alarm --query "MetricAlarms[0].ActionsEnabled" --output text
if ($actions -ne "True") { Write-Host "$alarm has its email muted (or is missing), so this drill would send no email. Run infra\rebuild.ps1."; exit 1 }
$extraVars = aws lambda get-function-configuration --function-name panic-sim-tick --query Environment.Variables --output json | ConvertFrom-Json
$others = @($extraVars.PSObject.Properties.Name | Where-Object { $_ -ne "BUCKET" })
if ($others.Count -gt 0) { Write-Host "panic-sim-tick already has $($others -join ', ') set: another drill is on. Run -Restore first."; exit 1 }
$before = Get-AlarmState $alarm
Write-Host "     $alarm is $before before the drill"
if ($before -eq "ALARM") { Write-Host "     It is already in ALARM, so the drill could not show anything. Fix that first."; exit 1 }

if (-not $Yes) {
  Write-Host "     Check docs\slo.md: a spent freeze budget means no drills. Say in the team chat that the drill starts now."
  $a = Read-Host "Start the $Drill drill? It restores itself at the end, or press Ctrl+C to stop and restore now. (y/n)"
  if ($a -ne "y") { Write-Host "Nothing changed."; exit 0 }
}

$start = (Get-Date).ToUniversalTime()
$startIso = $start.ToString("yyyy-MM-ddTHH:mm:ssZ")
$minToAlarm = $null
$outcome = "not started"
$applied = $false
$restored = $false
try {
  if ($d.What -eq "env") { $applied = Set-SimEnv $d.Vars } else { $applied = Disable-Schedule }
  if (-not $applied) {
    $outcome = "could not apply the drill"
    Write-Host "     $outcome"
  } else {
    $what = if ($d.What -eq "env") { ($d.Vars.Keys | ForEach-Object { "$_=$($d.Vars[$_])" }) -join "," } else { "panic-hourly schedule DISABLED" }
    Write-Host "     drill is on ($what) since $startIso"
    $outcome = "alarm did not fire within $($d.LimitMin) minutes"
    while (((Get-Date).ToUniversalTime() - $start).TotalMinutes -lt $d.LimitMin) {
      Start-Sleep $PollSeconds
      $mins = [math]::Round(((Get-Date).ToUniversalTime() - $start).TotalMinutes, 1)
      $state = Get-AlarmState $alarm
      Write-Host "     +$mins min: $alarm is $state"
      if ($state -eq "ALARM") {
        $minToAlarm = $mins
        $outcome = "alarm fired after about $mins minutes"
        break
      }
    }
  }
} finally {
  # Always put it back, even on Ctrl+C or an error above.
  Write-Host "Restoring"
  if ($d.What -eq "env") { $restored = Restore-Environment } else { $restored = Enable-Schedule }
  $endIso = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
  $history = aws cloudwatch describe-alarm-history --alarm-name $alarm --history-item-type StateUpdate --start-date $startIso --output json 2>&1
  $head = @(
    "PANIC drill: $Drill",
    "Alarm: $alarm  (state before: $before)",
    "Expected: $($d.Expect)",
    "Started (UTC): $startIso",
    "Restored (UTC): $endIso   restored cleanly: $restored",
    "Outcome: $outcome",
    "Minutes to alarm: $minToAlarm",
    "Minutes to recover: fill in docs/evidence/README.md once $alarm is back to OK",
    "",
    "describe-alarm-history (StateUpdate) since the start:"
  )
  Save-Evidence "docs\evidence\drill-$Drill-$stamp.txt" ($head + @($history | ForEach-Object { "$_" }))
}

Write-Host ""
Write-Host "Drill $Drill finished: $outcome."
if ($restored) { Write-Host "  Restored. Tell the team the drill is over." } else { Write-Host "  NOT restored. Run -Restore now." }
Write-Host "  $alarm returns to OK on its own after the next clean hourly run. Note the minutes to recover and the"
Write-Host "  alarm email in docs\evidence\README.md, and add the runbook section you followed."
if ($restored) { exit 0 } else { exit 1 }
