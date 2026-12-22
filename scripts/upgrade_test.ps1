# Upgrades and rolls back a real ccu in throwaway folders. Your own ccu is not touched.
#   pwsh scripts/upgrade_test.ps1 [-Old <git ref>] [-Port 8841]
param([string]$Old = 'origin/main', [int]$Port = 8841)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
$dir = Join-Path ([IO.Path]::GetTempPath()) "ccu-upgrade-$PID"
$failed = 0
function Check($name, $ok) { if ($ok) { Write-Host "PASS $name" -ForegroundColor Green } else { Write-Host "FAIL $name" -ForegroundColor Red; $script:failed++ } }
function Version { (Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 3).version }
function Token { (Select-String '^bearer_token: (.+)$' "$dir\home\config.yaml").Matches[0].Groups[1].Value }
function Install($source) { $env:CCU_SOURCE = $source; try { & "$repo\install.ps1" *>> "$dir\log.txt"; $null } catch { $_.Exception.Message } }

$env:UV_TOOL_DIR = "$dir\tools"; $env:UV_TOOL_BIN_DIR = "$dir\bin"
$env:CCU_HOME = "$dir\home"; $env:CCU_DATA_DIR = "$dir\data"
$env:CCU_SETUP_ARGS = "--port $Port --no-autostart --no-claude --no-chrome --no-open"
New-Item -ItemType Directory $dir, "$dir\old", "$dir\broken" | Out-Null
try {
    # The old version, straight from git.
    & git -C $repo archive --format=tar -o "$dir\old.tar" $Old; & "$env:SystemRoot\System32\tar.exe" -xf "$dir\old.tar" -C "$dir\old"
    # The new one without the built desktop app, so no app gets installed. And one that can't start.
    & robocopy.exe $repo "$dir\new" /E /XD .git .venv .claude node_modules desktop android dist /NFL /NDL /NJH /NJS /NP | Out-Null
    & robocopy.exe "$dir\new" "$dir\broken" /E /NFL /NDL /NJH /NJS /NP | Out-Null
    Set-Content "$dir\broken\src\claude_computer_use\server.py" 'raise SystemExit("broken on purpose")'

    & uv tool install --force --python 3.12 "$dir\old" *>> "$dir\log.txt"
    & "$dir\bin\ccu.exe" setup --port $Port --no-autostart --no-claude --no-chrome --no-open *>> "$dir\log.txt"
    $was = Version; $t0 = Token
    Set-Content "$dir\home\mine.txt" 'keep me'

    $why = Install "$dir\broken"
    Check "a broken upgrade is reported ($why)" ($why -match 'previous version was put back')
    Check "the old version ($was) is running again" ((Version) -eq $was)
    $t1 = Token
    Check 'its tokens were replaced' ($t1 -ne $t0)
    Check 'the owner''s own file survived' ((Get-Content "$dir\home\mine.txt") -eq 'keep me')

    $why = Install "$dir\new"
    Check "a good upgrade works ($why)" ($null -eq $why)
    $now = Version
    $want = (Select-String '^version = "(.+)"' "$repo\pyproject.toml").Matches[0].Groups[1].Value
    Check "the new version ($now) is running" ($now -eq $want -and $now -ne $was)
    Check 'Claude Code''s token still works after a good upgrade, or was replaced for being exposed' ([bool](Token))
    $acl = (Get-Acl "$dir\data-backup").Access
    Check 'only you and SYSTEM can read the backup' ($acl.Count -eq 2 -and -not ($acl | Where-Object IsInherited))
} finally {
    if (Test-Path "$dir\bin\ccu.exe") { & "$dir\bin\ccu.exe" stop *> $null }
    if ($failed) { Get-Content "$dir\log.txt" -Tail 60 }
    Start-Sleep 1
    Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path $dir) { Write-Host "left behind: $dir" }
}
exit $failed
