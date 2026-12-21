<#
.SYNOPSIS
    Forces sfmon to re-authenticate over and over, and checks that it recovers.

.DESCRIPTION
    Salesforce API sessions slide with activity, and sfmon polls every minute,
    so its session never expires by itself in a soak. This script ends the
    monitoring user's sessions on purpose: every -IntervalMinutes (plus or
    minus a random -JitterMinutes) it deletes that user's AuthSession records,
    then waits -SettleMinutes and checks that:

      - sfmon logged "Re-authenticated to org" after the revocation
      - the user has a new AuthSession created after the revocation
      - every job's sfmon_job_success is back to 1

    Each cycle logs PASS or FAIL with details to reauth.log, or SKIP when the
    user had no session to end (sfmon's session already ended on its own). Between cycles it
    also notes any re-authentication it didn't cause (a natural expiry).

    Meant for a JWT bearer flow soak (README.md, "JWT soak"), but works for any
    credential type. Point it only at the soak org.

.EXAMPLE
    ./reauth.ps1 -Org helios-soak -User sfmon-jwt-123@example.com -Hours 24
#>
param(
    [Parameter(Mandatory)] [string] $Org,
    [Parameter(Mandatory)] [string] $User,
    [double] $Hours = 24,
    [int] $IntervalMinutes = 120,
    [int] $JitterMinutes = 25,
    [int] $FirstAfterMinutes = 10,
    [int] $SettleMinutes = 6,
    [string] $Prometheus = 'http://127.0.0.1:9090'
)

$ErrorActionPreference = 'Continue'
$Here = $PSScriptRoot
$Log = Join-Path $Here 'reauth.log'
$End = (Get-Date).AddHours($Hours)
$Compose = @('compose', '-f', (Join-Path $Here 'docker-compose.yml'))

function Write-Log($Message) { "$(Get-Date -Format 'MM-dd HH:mm:ss') $Message" | Add-Content $Log }

function Invoke-Soql($Soql) {
    $r = sf data query --query $Soql --target-org $Org --json 2>$null | ConvertFrom-Json
    if ($r.status -ne 0) { throw "query failed: $($r.message)" }
    return @($r.result.records)
}

function Get-SfmonLog([datetime] $SinceUtc) {
    $since = $SinceUtc.ToString('yyyy-MM-ddTHH:mm:ssZ')
    return @(docker @Compose logs sfmon --no-log-prefix --since $since 2>$null)
}

function Get-JobSuccess {
    $q = [uri]::EscapeDataString('sfmon_job_success')
    $r = Invoke-RestMethod "$Prometheus/api/v1/query?query=$q"
    return @($r.data.result | ForEach-Object { [pscustomobject]@{ job = $_.metric.job; ok = [double]$_.value[1] } })
}

$userId = (Invoke-Soql "SELECT Id FROM User WHERE Username = '$User'")[0].Id
if (-not $userId) { throw "No user $User in $Org" }
Write-Log "start: org=$Org user=$User ($userId) every ${IntervalMinutes}m +/-${JitterMinutes}m until $End"

function Invoke-Cycle($cycle) {
    # @() because PowerShell unrolls a one-record result, and in Windows
    # PowerShell 5.1 a single object has no .Count.
    $sessions = @(Invoke-Soql "SELECT Id, SessionType, LoginType, CreatedDate, LastModifiedDate FROM AuthSession WHERE UsersId = '$userId'")
    if (-not $sessions.Count) {
        # Nothing to end: sfmon's session already expired on its own (the
        # machine slept past the session timeout, say) and sfmon hasn't
        # logged in again yet. Not a failure; the natural-expiry note covers it.
        Write-Log "cycle ${cycle}: SKIP no session to revoke; sfmon's session had already ended"
        return
    }
    $revokedAt = (Get-Date).ToUniversalTime()
    $deleted = 0
    foreach ($s in $sessions) {
        $d = sf data delete record --sobject AuthSession --record-id $s.Id --target-org $Org --json 2>$null | ConvertFrom-Json
        if ($d.status -eq 0) { $deleted++ } else { Write-Log "cycle ${cycle}: could not delete $($s.Id) ($($s.SessionType)): $($d.message)" }
    }
    $kinds = ($sessions | ForEach-Object { "$($_.SessionType)/$($_.LoginType) created $($_.CreatedDate)" }) -join '; '
    Write-Log "cycle ${cycle}: revoked $deleted of $($sessions.Count) session(s): $kinds"

    Start-Sleep ($SettleMinutes * 60)

    $logs = Get-SfmonLog $revokedAt
    $reauths = @($logs | Select-String 'Re-authenticated to org').Count
    $expired = @($logs | Select-String 'session expired|INVALID_SESSION_ID|Session expired').Count
    $authFail = @($logs | Select-String 'Failed to re-authenticate|Failed to connect').Count
    $since = $revokedAt.ToString('yyyy-MM-ddTHH:mm:ssZ')
    $fresh = @(Invoke-Soql "SELECT Id FROM AuthSession WHERE UsersId = '$userId' AND CreatedDate > $since").Count
    $jobs = Get-JobSuccess
    $bad = @($jobs | Where-Object { $_.ok -ne 1 } | ForEach-Object { $_.job })

    $pass = $deleted -gt 0 -and $reauths -ge 1 -and $fresh -ge 1 -and $authFail -eq 0 -and $bad.Count -eq 0
    $verdict = if ($pass) { 'PASS' } else { 'FAIL' }
    Write-Log ("cycle ${cycle}: $verdict re-auths=$reauths expired-errors=$expired auth-failures=$authFail " +
        "new-sessions=$fresh jobs-ok=$($jobs.Count - $bad.Count)/$($jobs.Count)" +
        $(if ($bad.Count) { " failing: $($bad -join ',')" } else { '' }))
}

$cycle = 0
$watchFrom = (Get-Date).ToUniversalTime()
$next = (Get-Date).AddMinutes($FirstAfterMinutes)
while ((Get-Date) -lt $End) {
    # Wait for the next revocation, watching for re-auths we didn't cause.
    while ((Get-Date) -lt $next -and (Get-Date) -lt $End) { Start-Sleep 60 }
    if ((Get-Date) -ge $End) { break }

    $natural = @(Get-SfmonLog $watchFrom | Select-String 'Re-authenticated to org')
    if ($natural.Count) { Write-Log "note: $($natural.Count) re-auth(s) not caused by this script since $($watchFrom.ToString('HH:mm'))Z (natural expiry)" }

    $cycle++
    try {
        Invoke-Cycle $cycle
    } catch {
        Write-Log "cycle ${cycle}: ERROR $_"
    }

    $watchFrom = (Get-Date).ToUniversalTime()
    $next = (Get-Date).AddMinutes($IntervalMinutes + (Get-Random -Minimum (-$JitterMinutes) -Maximum ($JitterMinutes + 1)))
}
Write-Log "stop after $cycle cycle(s)"
