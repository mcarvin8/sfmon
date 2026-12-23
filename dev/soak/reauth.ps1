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

    Fleet mode: give -Target once per org, as 'cli-alias|username|sfmon-org'
    (sfmon-org is the org's name in config.json's "orgs"). Cycles take the
    targets in turn. Each check then counts only that org's log lines and
    jobs, and the cycle also fails unless every other org stayed healthy: no
    re-authentication of its own and all of its jobs still succeeding. That
    shows one org's expired session doesn't touch the others.

    Meant for a JWT bearer flow soak (README.md, "JWT soak"), but works for any
    credential type. Don't target a user the Salesforce CLI itself is logged in
    as: ending its sessions ends the script's own. Point it only at soak orgs.

.EXAMPLE
    ./reauth.ps1 -Org helios-soak -User sfmon-jwt-123@example.com -Hours 24

.EXAMPLE
    ./reauth.ps1 -Target 'devhub|sfmon-int-1@example.com|devhub','fleet-soak|sfmon-late-1@example.com|late' -Hours 24
#>
param(
    [string] $Org,
    [string] $User,
    [string[]] $Target,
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

function Invoke-Soql($Alias, $Soql) {
    $r = sf data query --query $Soql --target-org $Alias --json 2>$null | ConvertFrom-Json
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
    return @($r.data.result | ForEach-Object {
            [pscustomobject]@{ org = [string]$_.metric.org; job = $_.metric.job; ok = [double]$_.value[1] }
        })
}

# Log patterns for one org, or for any org when the run isn't fleet mode.
function Get-Pattern($SfmonOrg, $Kind) {
    $name = if ($SfmonOrg) { "'" + [regex]::Escape($SfmonOrg) + "'" } else { '' }
    switch ($Kind) {
        'reauth' { return "Re-authenticated to org $name" }
        'fail' { return "Failed to re-authenticate to org $name|Failed to connect to org $name|Still can't connect to org $name" }
    }
}

if ($Target) {
    # powershell -File passes 'a,b' as one string, not two, so split on commas too.
    $targets = @($Target | ForEach-Object { $_ -split ',' } | Where-Object { $_ } | ForEach-Object {
            $parts = $_ -split '\|'
            if ($parts.Count -ne 3) { throw "-Target '$_' must be 'cli-alias|username|sfmon-org'" }
            [pscustomobject]@{ alias = $parts[0]; user = $parts[1]; sfmon = $parts[2]; id = $null }
        })
} elseif ($Org -and $User) {
    $targets = @([pscustomobject]@{ alias = $Org; user = $User; sfmon = ''; id = $null })
} else {
    throw 'Give -Org and -User, or -Target once per org'
}
foreach ($t in $targets) {
    $t.id = (Invoke-Soql $t.alias "SELECT Id FROM User WHERE Username = '$($t.user)'")[0].Id
    if (-not $t.id) { throw "No user $($t.user) in $($t.alias)" }
    Write-Log "start: target alias=$($t.alias) user=$($t.user) ($($t.id))$(if ($t.sfmon) { " sfmon-org=$($t.sfmon)" })"
}
Write-Log "start: $($targets.Count) target(s), every ${IntervalMinutes}m +/-${JitterMinutes}m until $End"

function Invoke-Cycle($cycle, $t) {
    $tag = if ($t.sfmon) { "cycle ${cycle} [$($t.sfmon)]" } else { "cycle ${cycle}" }
    # @() because PowerShell unrolls a one-record result, and in Windows
    # PowerShell 5.1 a single object has no .Count.
    $sessions = @(Invoke-Soql $t.alias "SELECT Id, SessionType, LoginType, CreatedDate, LastModifiedDate FROM AuthSession WHERE UsersId = '$($t.id)'")
    if (-not $sessions.Count) {
        # Nothing to end: sfmon's session already expired on its own (the
        # machine slept past the session timeout, say) and sfmon hasn't
        # logged in again yet. Not a failure; the natural-expiry note covers it.
        Write-Log "${tag}: SKIP no session to revoke; sfmon's session had already ended"
        return
    }
    $revokedAt = (Get-Date).ToUniversalTime()
    $deleted = 0
    foreach ($s in $sessions) {
        $d = sf data delete record --sobject AuthSession --record-id $s.Id --target-org $t.alias --json 2>$null | ConvertFrom-Json
        if ($d.status -eq 0) { $deleted++ } else { Write-Log "${tag}: could not delete $($s.Id) ($($s.SessionType)): $($d.message)" }
    }
    $kinds = ($sessions | ForEach-Object { "$($_.SessionType)/$($_.LoginType) created $($_.CreatedDate)" }) -join '; '
    Write-Log "${tag}: revoked $deleted of $($sessions.Count) session(s): $kinds"

    Start-Sleep ($SettleMinutes * 60)

    $logs = Get-SfmonLog $revokedAt
    $reauths = @($logs | Select-String (Get-Pattern $t.sfmon 'reauth')).Count
    $expired = @($logs | Select-String 'session expired|INVALID_SESSION_ID|Session expired').Count
    $authFail = @($logs | Select-String (Get-Pattern $t.sfmon 'fail')).Count
    $since = $revokedAt.ToString('yyyy-MM-ddTHH:mm:ssZ')
    $fresh = @(Invoke-Soql $t.alias "SELECT Id FROM AuthSession WHERE UsersId = '$($t.id)' AND CreatedDate > $since").Count
    $all = Get-JobSuccess
    $jobs = @($all | Where-Object { -not $t.sfmon -or $_.org -eq $t.sfmon })
    $bad = @($jobs | Where-Object { $_.ok -ne 1 } | ForEach-Object { $_.job })

    $pass = $deleted -gt 0 -and $reauths -ge 1 -and $fresh -ge 1 -and $authFail -eq 0 -and $bad.Count -eq 0
    $line = "re-auths=$reauths expired-errors=$expired auth-failures=$authFail " +
        "new-sessions=$fresh jobs-ok=$($jobs.Count - $bad.Count)/$($jobs.Count)" +
        $(if ($bad.Count) { " failing: $($bad -join ',')" } else { '' })

    if ($t.sfmon) {
        # Every other org that has jobs: it must not have re-authenticated or
        # started failing because this org's session ended.
        $others = @($all | Where-Object { $_.org -ne $t.sfmon } | ForEach-Object { $_.org } | Sort-Object -Unique)
        $otherReauths = 0
        $otherBad = @()
        foreach ($o in $others) {
            $otherReauths += @($logs | Select-String (Get-Pattern $o 'reauth')).Count
            $otherBad += @($all | Where-Object { $_.org -eq $o -and $_.ok -ne 1 } | ForEach-Object { "$o/$($_.job)" })
        }
        $otherJobs = @($all | Where-Object { $_.org -ne $t.sfmon }).Count
        $pass = $pass -and $otherReauths -eq 0 -and $otherBad.Count -eq 0
        $line += " | other orgs ($($others -join ',')): re-auths=$otherReauths jobs-ok=$($otherJobs - $otherBad.Count)/$otherJobs" +
            $(if ($otherBad.Count) { " failing: $($otherBad -join ',')" } else { '' })
    }
    $verdict = if ($pass) { 'PASS' } else { 'FAIL' }
    Write-Log "${tag}: $verdict $line"
}

$cycle = 0
$watchFrom = (Get-Date).ToUniversalTime()
$next = (Get-Date).AddMinutes($FirstAfterMinutes)
while ((Get-Date) -lt $End) {
    # Wait for the next revocation, watching for re-auths we didn't cause.
    while ((Get-Date) -lt $next -and (Get-Date) -lt $End) { Start-Sleep 60 }
    if ((Get-Date) -ge $End) { break }

    $natural = @(Get-SfmonLog $watchFrom | Select-String 'Re-authenticated to org')
    if ($natural.Count) {
        $which = ($natural | ForEach-Object { if ($_ -match "org '([^']+)'") { $Matches[1] } } | Sort-Object -Unique) -join ','
        Write-Log "note: $($natural.Count) re-auth(s) not caused by this script since $($watchFrom.ToString('HH:mm'))Z (natural expiry)$(if ($which) { ": $which" })"
    }

    $cycle++
    $t = $targets[($cycle - 1) % $targets.Count]
    try {
        Invoke-Cycle $cycle $t
    } catch {
        Write-Log "cycle ${cycle}: ERROR $_"
    }

    $watchFrom = (Get-Date).ToUniversalTime()
    $next = (Get-Date).AddMinutes($IntervalMinutes + (Get-Random -Minimum (-$JitterMinutes) -Maximum ($JitterMinutes + 1)))
}
Write-Log "stop after $cycle cycle(s)"
