# Upgrades and rolls back a real ccu in throwaway folders. Your own ccu is not touched.
#   pwsh scripts/upgrade_test.ps1 [-Old <git ref>] [-Port 8841]
# Run it with powershell.exe too: that is what the desktop app uses.
param([string]$Old = 'origin/main', [int]$Port = 8841)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
$dir = Join-Path ([IO.Path]::GetTempPath()) "ccu-upgrade-$PID"
$failed = 0
function Check($name, $ok) { if ($ok) { Write-Host "PASS $name" -ForegroundColor Green } else { Write-Host "FAIL $name" -ForegroundColor Red; $script:failed++ } }
function Version { (Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 3).version }
function Token { (Select-String '^bearer_token: (.+)$' "$dir\home\config.yaml").Matches[0].Groups[1].Value }
$shell = (Get-Process -Id $PID).Path
# In a program of its own, like the desktop app does it. Returns null, or what it says when it fails.
function Install($source) {
    $env:CCU_SOURCE = $source
    $p = Start-Process $shell '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$repo\install.ps1`"" -RedirectStandardOutput "$dir\out.txt" -RedirectStandardError "$dir\err.txt" -WindowStyle Hidden -PassThru
    $null = $p.Handle  # or Windows PowerShell forgets the exit code
    $p.WaitForExit()  # -Wait would also wait for the server it leaves running
    Get-Content "$dir\out.txt", "$dir\err.txt" | Add-Content "$dir\log.txt"
    if ($p.ExitCode) { if ((Get-Content "$dir\err.txt" -Raw) -match 'previous version was put back') { $Matches[0] } else { "exit code $($p.ExitCode)" } }
}
function Quiet($exe) { $ErrorActionPreference = 'Continue'; & $exe @args *>> "$dir\log.txt" }

function UserPath { (Get-Item HKCU:\Environment).GetValue('Path', '', 'DoNotExpandEnvironmentNames') }
$path = UserPath

$env:UV_TOOL_DIR = "$dir\tools"; $env:UV_TOOL_BIN_DIR = "$dir\bin"
$env:CCU_HOME = "$dir\home"; $env:CCU_DATA_DIR = "$dir\data"
$env:CCU_SETUP_ARGS = "--port $Port --no-autostart --no-claude --no-chrome --no-open"
New-Item -ItemType Directory $dir, "$dir\old", "$dir\broken" | Out-Null
try {
    # The old version, straight from git.
    & git -C $repo archive --format=tar -o "$dir\old.tar" $Old; & "$env:SystemRoot\System32\tar.exe" -xf "$dir\old.tar" -C "$dir\old"
    # The new one without the built desktop app, so no app gets installed. And one that can't start.
    & robocopy.exe $repo "$dir\new" /E /XD .git .venv .claude node_modules desktop android dist /NFL /NDL /NJH /NJS /NP | Out-Null
    # With a version of its own: what is in git may well have the same as the old one.
    $want = '99.0.0'
    foreach ($f in 'pyproject.toml', 'src\claude_computer_use\__init__.py') {
        $text = [IO.File]::ReadAllText("$dir\new\$f") -replace '(?m)^((?:__version__|version) = ").+?"', "`${1}$want`""
        [IO.File]::WriteAllText("$dir\new\$f", $text)
    }
    & robocopy.exe "$dir\new" "$dir\broken" /E /NFL /NDL /NJH /NJS /NP | Out-Null
    Set-Content "$dir\broken\src\claude_computer_use\server.py" 'raise SystemExit("broken on purpose")'

    Quiet uv tool install --force --python 3.12 "$dir\old"
    Quiet "$dir\bin\ccu.exe" setup --port $Port --no-autostart --no-claude --no-chrome --no-open
    $was = Version; $t0 = Token
    Set-Content "$dir\home\mine.txt" 'keep me'

    New-Item -ItemType Directory "$dir\data-backup" | Out-Null
    $why = Install "$dir\new"
    Check "a backup that can't be made stops the upgrade ($why)" ([bool]$why)
    Check 'and leaves the old version running' ((Version) -eq $was)
    Remove-Item "$dir\data-backup"

    $why = Install "$dir\broken"
    Check "a broken upgrade is reported ($why)" ($why -match 'previous version was put back')
    Check "the old version ($was) is running again" ((Version) -eq $was)
    $t1 = Token
    Check 'its tokens were replaced' ($t1 -ne $t0)
    Check 'the owner''s own file survived' ((Get-Content "$dir\home\mine.txt") -eq 'keep me')

    $why = Install "$dir\new"
    Check "a good upgrade works ($why)" ($null -eq $why)
    $now = Version
    Check "the new version ($now) is running" ($now -eq $want -and $now -ne $was)
    Check 'Claude Code''s token still works after a good upgrade, or was replaced for being exposed' ([bool](Token))

    # A Claude Code window that waits for messages keeps ccu's hook program running, and Windows locks its files.
    $env:CLAUDE_CODE_ENTRYPOINT = 'cli'  # what Claude Code tells its hooks in a terminal window
    Set-Content "$dir\window.json" '{"session_id": "upgrade-test", "cwd": "C:\\code"}'
    $waiting = Start-Process "$dir\tools\claude-computer-use\Scripts\ccu-hook.exe" 'claude-code', 'wait' -RedirectStandardInput "$dir\window.json" -WindowStyle Hidden -PassThru
    Start-Sleep 5
    Check 'a window can wait for messages' (-not $waiting.HasExited)
    $why = Install "$dir\new"
    Check "an upgrade works while a window waits ($why)" ($null -eq $why -and (Version) -eq $want)
    Check 'its waiting program has ended' ($waiting.WaitForExit(1000))

    $who = @(& icacls.exe "$dir\data-backup" | Where-Object { $_ -match ':\(' })
    Check 'only you and SYSTEM can read the backup' ($who.Count -eq 2 -and -not ($who -match '\(I\)'))
    Check 'your PATH is as it was' ((UserPath) -ceq $path)
} finally {
    if ($waiting -and -not $waiting.HasExited) { Quiet taskkill.exe /PID $waiting.Id /T /F }
    if (Test-Path "$dir\bin\ccu.exe") { Quiet "$dir\bin\ccu.exe" stop }
    if ($failed) { Get-Content "$dir\log.txt" -Tail 60 }
    Start-Sleep 1
    Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path $dir) { Write-Host "left behind: $dir" }
}
exit $failed
