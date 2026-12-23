# Run by `ccu isolate` as administrator. Data, passwords included, arrives as JSON on stdin.
param([Parameter(Mandatory)][ValidateSet('accounts', 'services', 'signin', 'signed', 'undo')][string]$Step)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$d = [Console]::In.ReadToEnd() | ConvertFrom-Json
$mark = 'Made by ccu isolate. Runs with few rights.'
$names = @($d.passwords.PSObject.Properties.Name)
$hidden = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList'

function Get-Ours([string]$name) {
    $u = Get-LocalUser -Name $name -ErrorAction SilentlyContinue
    if ($u -and $u.Description -ne $mark) { throw "There is already an account named $name that ccu did not make" }
    $u
}
function Stop-Ours([string]$name) {
    Get-ScheduledTask -TaskPath '\ccu\' -TaskName $name -ErrorAction SilentlyContinue | Stop-ScheduledTask
}
# Ends everything that runs as this account, and keeps it from starting more. Until that has worked,
# an administrator must not touch its folders: it could swap one for a link at the right moment.
function Close-Ours([string]$name) {
    Disable-LocalUser -Name $name
    Stop-Ours $name
    for ($i = 0; $i -lt 40; $i++) {
        $left = @(Get-Process -IncludeUserName | Where-Object UserName -EQ "$env:COMPUTERNAME\$name")
        if (-not $left) { return }
        $left | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 250
    }
    throw "Something that runs as $name is still running and could not be ended. Restart the computer and try again"
}
# After an account ran a task, Windows' own profile service keeps its settings loaded, also long after the last
# program ended, and then its folder can't go. A restart of that service lets go of them. It doesn't unload
# what a program still has open, and the profiles of everyone who is signed in stay as they are.
function Close-Settings {
    $ErrorActionPreference = 'Continue' # what can't be let go must not end this script
    try { Restart-Service ProfSvc -Force -ErrorAction Stop } catch { return }
    foreach ($n in $names) {
        $u = Get-LocalUser -Name $n -ErrorAction SilentlyContinue
        if ($u) { foreach ($key in "HKU\$($u.SID.Value)_Classes", "HKU\$($u.SID.Value)") { reg.exe unload $key 2>&1 | Out-Null } }
    }
}
$closed = $false
function Remove-Profile([string]$name, [string]$sid) {
    for ($i = 0; $i -lt 60; $i++) {
        try { Get-CimInstance Win32_UserProfile -Filter "SID='$sid'" | Remove-CimInstance -ErrorAction Stop; return }
        catch { $why = $_.Exception.Message; Start-Sleep -Milliseconds 500 }
        if ($i -ge 6 -and -not $script:closed) { $script:closed = $true; Close-Settings }
    }
    throw "Windows still uses the files of ${name}: $why Restart the computer and try again"
}
function Get-Secret([string]$name) { ConvertTo-SecureString $d.passwords.$name -AsPlainText -Force }

try {
    switch ($Step) {
        'accounts' {
            foreach ($n in $names) { $null = Get-Ours $n }
            foreach ($n in $names) {
                if (Get-Ours $n) {
                    Close-Ours $n
                    Set-LocalUser -Name $n -Password (Get-Secret $n)
                    Enable-LocalUser -Name $n
                }
                else {
                    $null = New-LocalUser -Name $n -Password (Get-Secret $n) -Description $mark `
                        -PasswordNeverExpires -UserMayNotChangePassword -AccountNeverExpires
                }
                if (-not (Get-LocalGroupMember -SID S-1-5-32-545 -Member $n -ErrorAction SilentlyContinue)) {
                    Add-LocalGroupMember -SID S-1-5-32-545 -Member $n
                }
                if (Get-LocalGroupMember -SID S-1-5-32-544 -Member $n -ErrorAction SilentlyContinue) {
                    throw "$n is an administrator, which it must not be"
                }
                if (-not (Test-Path $hidden)) { $null = New-Item -Path $hidden -Force }
                $null = New-ItemProperty -Path $hidden -Name $n -Value 0 -PropertyType DWord -Force
            }
        }
        'services' {
            $modules = @{ 'ccu-hub' = @('public_main', 'hub'); 'ccu-agents' = @('runner', 'agents') }
            Get-NetFirewallRule -Group 'ccu' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
            foreach ($n in $names) {
                $sid = (Get-LocalUser -Name $n).SID.Value
                # Loopback is never filtered, so both can still reach core.
                $to = if ($n -eq 'ccu-hub') { 'Any' }
                      else { @('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16', '100.64.0.0/10',
                               'fc00::/7', 'fe80::/10', 'ff00::/8') }
                $null = New-NetFirewallRule -DisplayName "$n outbound" -Group 'ccu' -Direction Outbound -Action Block `
                    -RemoteAddress $to -LocalUser "D:(A;;CC;;;$sid)"
                $module, $state = $modules[$n]
                $action = New-ScheduledTaskAction -Execute $d.python -WorkingDirectory "$($d.root)\state\$state" `
                    -Argument "-I -m claude_computer_use.hub.$module --settings `"$($d.root)\settings\$state.json`""
                $settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
                    -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
                    -MultipleInstances IgnoreNew -StartWhenAvailable
                $null = Register-ScheduledTask -TaskPath '\ccu\' -TaskName $n -Action $action -Settings $settings `
                    -Trigger (New-ScheduledTaskTrigger -AtStartup) -User $n -Password $d.passwords.$n `
                    -RunLevel Limited -Force
                Start-ScheduledTask -TaskPath '\ccu\' -TaskName $n
            }
            Start-Sleep -Seconds 4
            foreach ($n in $names) {
                $t = Get-ScheduledTask -TaskPath '\ccu\' -TaskName $n
                if ($t.State -ne 'Running') {
                    throw "$n did not stay running (code $(($t | Get-ScheduledTaskInfo).LastTaskResult))"
                }
            }
        }
        'signin' {
            # A task has no window and no desktop: what runs in it can't see or touch the owner's screen.
            $action = New-ScheduledTaskAction -Execute $d.python -Argument $d.args -WorkingDirectory $d.root
            $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 20) `
                -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
            $null = Register-ScheduledTask -TaskPath '\ccu\' -TaskName 'ccu-signin' -Action $action -Settings $settings `
                -User 'ccu-agents' -Password $d.passwords.'ccu-agents' -RunLevel Limited -Force
            Start-ScheduledTask -TaskPath '\ccu\' -TaskName 'ccu-signin'
        }
        'signed' {
            $t = Get-ScheduledTask -TaskPath '\ccu\' -TaskName 'ccu-signin' -ErrorAction SilentlyContinue
            if ($t) {
                $t | Stop-ScheduledTask
                $t | Unregister-ScheduledTask -Confirm:$false
            }
        }
        'undo' {
            Get-NetFirewallRule -Group 'ccu' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
            foreach ($n in $names) { if (Get-Ours $n) { Close-Ours $n } }
            Get-ScheduledTask -TaskPath '\ccu\' -ErrorAction SilentlyContinue | Unregister-ScheduledTask -Confirm:$false
            foreach ($n in $names) {
                $u = Get-Ours $n
                if ($u) {
                    Remove-Profile $n $u.SID.Value
                    Remove-LocalUser -Name $n
                }
                Remove-ItemProperty -Path $hidden -Name $n -ErrorAction SilentlyContinue
            }
        }
    }
} catch {
    Write-Output $_.Exception.Message
    exit 1
}
