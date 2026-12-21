<#
.SYNOPSIS
    Keeps Windows from going to sleep while idle until a given time, then exits.

.DESCRIPTION
    A soak needs the machine awake for the whole run. "Never sleep" in Power
    settings only covers AC power. Unplug a laptop and it goes into Modern
    Standby on battery, which freezes Docker, the load scripts and the
    graphs until it wakes. This asks Windows to stay awake
    (SetThreadExecutionState with ES_SYSTEM_REQUIRED) every minute until
    -Until, then clears the request. It changes no power settings, and the
    request ends with the process.

    It doesn't stop sleep from closing the lid or pressing the power button.
    On battery it drains the charge.

.EXAMPLE
    # Start-Process joins arguments with spaces, so write the time with a T.
    Start-Process powershell -WindowStyle Hidden -ArgumentList '-File', "$PWD/keepawake.ps1", '-Until', '2026-12-21T09:55:00'
#>
param(
    [Parameter(Mandatory)] [datetime] $Until,
    [string] $Log
)
# Windows PowerShell 5.1 leaves $PSScriptRoot empty inside param() defaults,
# so the default log path is set here instead.
if (-not $Log) { $Log = Join-Path $PSScriptRoot 'keepawake.log' }

Add-Type -Namespace Win32 -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
$ES_CONTINUOUS = [uint32]'0x80000000'
$ES_SYSTEM_REQUIRED = [uint32]'0x00000001'

"$(Get-Date -Format 'MM-dd HH:mm:ss') keep-awake on until $Until (pid $PID)" | Add-Content $Log
try {
    while ((Get-Date) -lt $Until) {
        [void][Win32.Power]::SetThreadExecutionState($ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED)
        Start-Sleep 60
    }
} finally {
    [void][Win32.Power]::SetThreadExecutionState($ES_CONTINUOUS)
    "$(Get-Date -Format 'MM-dd HH:mm:ss') keep-awake off" | Add-Content $Log
}
