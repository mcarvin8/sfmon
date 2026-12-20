<#
.SYNOPSIS
    Puts hourly load on a soak org so sfmon's panels have something to show.

.DESCRIPTION
    Every hour for -Hours hours:
      - queues batch jobs (a flood every 6th hour fills the Apex flex queue;
        odd hours also queue CrewSyncBatch, which fails)
      - deploys apex/good 1-3 times, each with a unique comment, because a
        source-tracked scratch org skips a deploy of unchanged source
      - deploys apex/bad (a compile error) some hours
      - runs a validation every 3rd hour; every 3rd validation runs
        LoadDemoTest, which fails on CrewSyncBatch, so some validations fail

    Needs apex/good and apex/demo deployed first (see README.md). Logs to
    load.log next to this script. Run it in the background and keep the
    machine awake for the whole run.

.EXAMPLE
    ./load.ps1 -Org helios-soak -Hours 24
#>
param(
    [Parameter(Mandatory)] [string] $Org,
    [double] $Hours = 24
)

$ErrorActionPreference = 'Continue'
$Here = $PSScriptRoot
$Good = Join-Path $Here 'apex/good'
$Bad = Join-Path $Here 'apex/bad'
$Cls = Join-Path $Good 'force-app/main/default/classes/QuoteRounding.cls'
$Log = Join-Path $Here 'load.log'
$Apex = Join-Path $Here 'enqueue.apex'
$Base = (Get-Content $Cls -Raw) -replace '(?m)^// run .*\r?\n?', ''
$End = (Get-Date).AddHours($Hours)
$script:run = 0
$script:validation = 0

function Write-Log($Message) { "$(Get-Date -Format 'MM-dd HH:mm:ss') $Message" | Add-Content $Log }

function Invoke-Sf {
    # The sf shim mangles arguments with spaces under Git Bash; PowerShell is fine.
    $out = & sf @args --json 2>$null
    try { $out | ConvertFrom-Json } catch { [pscustomobject]@{ status = 1; message = "$out" } }
}

function Add-Batches($Count, $Fail) {
    $lines = @(1..$Count | ForEach-Object { 'Database.executeBatch(new PanelWarrantyRecalc(), 1);' })
    if ($Fail) { $lines += 'Database.executeBatch(new CrewSyncBatch());' }
    $lines | Set-Content $Apex
    $r = Invoke-Sf apex run --target-org $Org --file $Apex
    Write-Log "enqueue $Count fail=$Fail success=$($r.result.success)"
}

function Deploy($Kind) {
    # sf only deploys paths inside the current project, so deploy from each one.
    if ($Kind -eq 'bad') {
        Push-Location $Bad
        try { $r = Invoke-Sf project deploy start --source-dir force-app --target-org $Org --wait 15 } finally { Pop-Location }
        Write-Log "deploy bad status=$($r.result.status)"
        return
    }
    $script:run++
    Set-Content $Cls ($Base.TrimEnd() + "`n// run $($script:run) $(Get-Date -Format o)`n") -NoNewline
    Push-Location $Good
    try {
        if ($Kind -eq 'validate') {
            $script:validation++
            if ($script:validation % 3 -eq 0) {
                $r = Invoke-Sf project deploy validate --source-dir force-app --target-org $Org --test-level RunLocalTests --wait 20
            } else {
                $r = Invoke-Sf project deploy validate --source-dir force-app --target-org $Org --test-level RunSpecifiedTests --tests QuoteRoundingTest --wait 20
            }
        } else {
            $r = Invoke-Sf project deploy start --source-dir force-app --target-org $Org --wait 15
        }
    } finally { Pop-Location }
    Write-Log "deploy $Kind status=$($r.result.status) $($r.message)"
}

Push-Location $Good  # apex run also wants an sfdx project as the working directory
try {
    $hour = 0
    while ((Get-Date) -lt $End) {
        $started = Get-Date
        if ($hour % 6 -eq 0) { Add-Batches 30 $true } else { Add-Batches (2 + ($hour * 7) % 6) ($hour % 2 -eq 1) }
        1..(1 + $hour % 3) | ForEach-Object { Deploy 'good' }
        if ($hour % 4 -eq 1 -or $hour % 5 -eq 3) { Deploy 'bad' }
        if ($hour % 3 -eq 2) { Deploy 'validate' }
        $hour++
        $wait = 3600 - ((Get-Date) - $started).TotalSeconds
        if ($wait -gt 0 -and (Get-Date).AddSeconds($wait) -lt $End) { Start-Sleep -Seconds ([int]$wait) } elseif ($wait -gt 0) { break }
    }
} finally {
    Set-Content $Cls $Base -NoNewline
    Remove-Item $Apex -ErrorAction SilentlyContinue
    Pop-Location
    Write-Log 'done'
}
