# Claude Computer Use (ccu) - one-command installer for Windows.
#
#   irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex
#
# Installs uv (if missing), installs ccu as a uv tool, then runs `ccu setup`:
# token + autostart + Claude Code MCP registration + Chrome pairing host.
# Safe to re-run (it upgrades in place). No admin rights needed.
#
# Overrides (optional):  $env:CCU_SOURCE = path or URL to install from
#                        $env:CCU_SETUP_ARGS = extra args for `ccu setup`

function Install-Ccu {
    $ErrorActionPreference = 'Stop'
    $source = if ($env:CCU_SOURCE) { $env:CCU_SOURCE } else {
        'https://github.com/CrazyMan28/claude_computer_use/archive/refs/heads/main.zip'
    }

    Write-Host ''
    Write-Host 'Claude Computer Use (ccu) installer' -ForegroundColor Cyan

    # 1. Claude Code
    if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
        Write-Host ''
        Write-Host 'Claude Code (the `claude` command) was not found.' -ForegroundColor Yellow
        Write-Host 'Install it first, open a new terminal, then re-run this installer:'
        Write-Host '    irm https://claude.ai/install.ps1 | iex'
        return
    }
    Write-Host '  [ok]   Claude Code found'

    # 2. uv (brings its own Python; no system Python needed)
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if (-not $uv) {
        Write-Host '  ...    installing uv'
        Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
        $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
        $uv = Get-Command uv -ErrorAction SilentlyContinue
        if (-not $uv) { throw 'uv installed but not on PATH; open a new terminal and re-run.' }
    }
    Write-Host '  [ok]   uv found'

    # 3. ccu itself
    Write-Host '  ...    installing ccu (first run downloads Python 3.12 and dependencies)'
    & uv tool install --force --python 3.12 $source
    if ($LASTEXITCODE -ne 0) { throw "uv tool install failed ($LASTEXITCODE)" }
    $bin = (& uv tool dir --bin).Trim()
    $ccu = Join-Path $bin 'ccu.exe'
    if (-not (Test-Path $ccu)) { throw "ccu.exe not found in $bin" }
    & uv tool update-shell *> $null
    if (-not ($env:Path -split ';' | Where-Object { $_ -eq $bin })) { $env:Path = "$bin;$env:Path" }
    Write-Host "  [ok]   ccu installed ($ccu)"
    Write-Host ''

    # 4. setup + check
    $setupArgs = @('setup')
    if ($env:CCU_SETUP_ARGS) { $setupArgs += ($env:CCU_SETUP_ARGS -split ' ' | Where-Object { $_ }) }
    & $ccu @setupArgs
    if ($LASTEXITCODE -ne 0) { throw "ccu setup failed ($LASTEXITCODE)" }
    Write-Host ''
    & $ccu doctor
}

Install-Ccu
