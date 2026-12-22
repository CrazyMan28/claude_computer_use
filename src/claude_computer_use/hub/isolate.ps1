# Run by `ccu isolate` as administrator. Data, passwords included, arrives as JSON on stdin.
param([Parameter(Mandatory)][ValidateSet('accounts', 'services', 'signin', 'undo')][string]$Step)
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
function Get-Secret([string]$name) { ConvertTo-SecureString $d.passwords.$name -AsPlainText -Force }

try {
    switch ($Step) {
        'accounts' {
            foreach ($n in $names) { $null = Get-Ours $n }
            foreach ($n in $names) {
                Stop-Ours $n
                Get-Process -IncludeUserName | Where-Object UserName -EQ "$env:COMPUTERNAME\$n" |
                    Stop-Process -Force -ErrorAction SilentlyContinue
                if (Get-Ours $n) { Set-LocalUser -Name $n -Password (Get-Secret $n) }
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
            $cred = New-Object pscredential "$env:COMPUTERNAME\ccu-agents", (Get-Secret 'ccu-agents')
            $p = Start-Process -FilePath $d.file -ArgumentList $d.args -Credential $cred -LoadUserProfile `
                -WorkingDirectory $d.root -Wait -PassThru
            if ($p.ExitCode) { throw "the sign-in ended with code $($p.ExitCode)" }
        }
        'undo' {
            Get-NetFirewallRule -Group 'ccu' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
            foreach ($n in $names) {
                Stop-Ours $n
                Get-ScheduledTask -TaskPath '\ccu\' -TaskName $n -ErrorAction SilentlyContinue |
                    Unregister-ScheduledTask -Confirm:$false
                $u = Get-Ours $n
                if ($u) {
                    Get-CimInstance Win32_UserProfile -Filter "SID='$($u.SID.Value)'" | Remove-CimInstance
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
