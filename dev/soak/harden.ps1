<#
.SYNOPSIS
    Fixes a few Security Health Check settings in steps, so the Health Check
    score and trend panels have a change to show.

.DESCRIPTION
    Retrieves the org's Security settings into ./security (gitignored), then
    turns on a group of settings and deploys it, waiting -IntervalMinutes
    between groups:
      1. clickjack protection for customer Visualforce pages (with and
         without standard headers)
      2. HttpOnly session cookies
      3. a minimum one-day password lifetime, and identity verification on
         email changes
    sfmon's security_health_check job has to run between steps for each to
    show as its own step; the soak config runs it every 15 minutes.

    Only run this against a throwaway org: it changes org-wide security
    settings.

.EXAMPLE
    ./harden.ps1 -Org helios-soak -IntervalMinutes 30
#>
param(
    [Parameter(Mandatory)] [string] $Org,
    [int] $IntervalMinutes = 30
)

$Here = $PSScriptRoot
$Dir = Join-Path $Here 'security'
$Log = Join-Path $Here 'harden.log'
$Steps = @(
    @('enableClickjackNonsetupUser', 'enableClickjackNonsetupUserHeaderless'),
    @('requireHttpOnly'),
    @('minimumPasswordLifetime', 'identityConfirmationOnEmailChange')
)

New-Item -ItemType Directory -Force (Join-Path $Dir 'force-app') | Out-Null
Copy-Item (Join-Path $Here 'apex/good/sfdx-project.json') $Dir -Force
Push-Location $Dir
try {
    sf project retrieve start --metadata Settings:Security --target-org $Org --json 2>$null | Out-Null
    $File = Get-ChildItem -Recurse -Filter 'Security.settings-meta.xml' | Select-Object -First 1
    if (-not $File) { throw "Couldn't retrieve Settings:Security from $Org" }

    $n = 0
    foreach ($step in $Steps) {
        $n++
        $xml = Get-Content $File.FullName -Raw
        foreach ($tag in $step) { $xml = $xml -replace "<$tag>false</$tag>", "<$tag>true</$tag>" }
        Set-Content $File.FullName $xml -NoNewline
        $r = sf project deploy start --source-dir force-app --target-org $Org --wait 15 --json 2>$null | ConvertFrom-Json
        "$(Get-Date -Format 'MM-dd HH:mm:ss') step $n ($($step -join ', ')) status=$($r.result.status) $($r.message)" | Add-Content $Log
        if ($n -lt $Steps.Count) { Start-Sleep -Seconds ($IntervalMinutes * 60) }
    }
} finally {
    Pop-Location
    'done' | Add-Content $Log
}
