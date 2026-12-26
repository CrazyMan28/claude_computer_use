# Claude Computer Use (ccu) - one-command installer for Windows.
#
#   irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex
#
# Installs uv (if missing), installs ccu as a uv tool, then runs `ccu setup`:
# token + autostart + Claude Code MCP registration + Chrome pairing host.
# Then it installs the desktop app of the same release. The last line says what to do next.
# Safe to re-run: it upgrades in place, and puts the old version back if the new
# one can't answer a test call. No admin rights needed.
#
# Overrides (optional):  $env:CCU_SOURCE = path or URL to install from
#                        $env:CCU_SETUP_ARGS = extra args for `ccu setup`
#                        $env:CCU_APP = 1 when the desktop app runs this

# Runs a program and hides what it says. Windows PowerShell would take any word on stderr for a failure.
function Invoke-CcuQuiet($exe) {
    $ErrorActionPreference = 'Continue'
    & $exe @args *> $null
}

function Get-CcuPlaces {
    $data = if ($env:CCU_DATA_DIR) { $env:CCU_DATA_DIR } else { Join-Path $env:LOCALAPPDATA 'ccu' }
    @{
        tool   = Join-Path (& uv tool dir).Trim() 'claude-computer-use'
        bin    = (& uv tool dir --bin).Trim()
        config = if ($env:CCU_HOME) { $env:CCU_HOME } else { Join-Path $env:USERPROFILE '.ccu' }
        ext    = Join-Path $data 'extension'
        backup = "$data-backup"
    }
}

# Copies a folder's contents. robocopy's exit codes below 8 all mean success.
function Copy-CcuFolder($from, $to, [switch]$Exact) {
    $mode = if ($Exact) { '/MIR' } else { '/E' }
    & robocopy.exe $from $to $mode /R:3 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "could not copy $from to $to ($LASTEXITCODE)" }
}

function Backup-Ccu($at) {
    # Only a folder this function made is ever replaced.
    if (Test-Path $at.backup) {
        if (-not (Test-Path (Join-Path $at.backup 'ccu-backup.txt'))) { throw "$($at.backup) is not a ccu backup; move it away first" }
        Remove-Item $at.backup -Recurse -Force
    }
    New-Item -ItemType Directory $at.backup | Out-Null
    # It holds tokens: this user, SYSTEM and nobody else.
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    & icacls.exe $at.backup /inheritance:r /grant:r "*${me}:(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'could not protect the backup folder' }
    Set-Content (Join-Path $at.backup 'ccu-backup.txt') 'Made by the ccu installer before an upgrade.'
    Copy-CcuFolder $at.tool (Join-Path $at.backup 'tool')
    New-Item -ItemType Directory (Join-Path $at.backup 'bin') | Out-Null
    foreach ($exe in 'ccu.exe', 'ccu-hook.exe', 'ccu-native-host.exe', 'ccu-serve-w.exe') {
        $f = Join-Path $at.bin $exe
        if (Test-Path $f) { Copy-Item $f (Join-Path $at.backup 'bin') }
    }
    foreach ($part in 'config', 'ext') {
        if (Test-Path $at[$part]) { Copy-CcuFolder $at[$part] (Join-Path $at.backup $part) }
    }
}

function Restore-Ccu($at, $setupArgs) {
    $ccu = Join-Path $at.bin 'ccu.exe'
    if (Test-Path $ccu) { Invoke-CcuQuiet $ccu stop }
    Copy-CcuFolder (Join-Path $at.backup 'tool') $at.tool -Exact
    Copy-Item (Join-Path $at.backup 'bin\*') $at.bin -Force
    if (Test-Path (Join-Path $at.backup 'config')) { Copy-CcuFolder (Join-Path $at.backup 'config') $at.config -Exact }
    if (Test-Path (Join-Path $at.backup 'ext')) { Copy-CcuFolder (Join-Path $at.backup 'ext') $at.ext -Exact }
    # New tokens, so nothing handed out by the failed version keeps working.
    & $ccu @setupArgs --rotate-token
    if ($LASTEXITCODE -ne 0) { throw 'the old version was put back, but its setup failed. Run `ccu setup`' }
}

$CcuApp = "$env:LOCALAPPDATA\Programs\ccu-desktop\ccu.exe"

function Get-CcuAppVersion {
    if (Test-Path $CcuApp) { (Get-Item $CcuApp).VersionInfo.ProductVersion -replace '^(\d+\.\d+\.\d+).*', '$1' }
}

# Puts it in place quietly, and opens it again in the background if it was running.
function Start-CcuAppInstaller($file) {
    $was = Get-Process ccu -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $CcuApp }
    $p = Start-Process $file -ArgumentList '/S' -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "its installer failed ($($p.ExitCode))" }
    if ($was) { Start-Process $CcuApp -ArgumentList '--hidden' }
    Write-Host '  [ok]   desktop app installed (look for "ccu" in the Start menu)'
}

# The desktop app of the release, if what arrives is exactly what the release lists. ccu works without it.
function Install-CcuApp($release, $version) {
    if ($version -and (Get-CcuAppVersion) -eq $version) { Write-Host "  [ok]   desktop app $version found"; return }
    Write-Host '  ...    downloading the desktop app (about 125 MB)'
    $dir = Join-Path ([IO.Path]::GetTempPath()) "ccu-app-$([Guid]::NewGuid())"
    New-Item -ItemType Directory $dir | Out-Null
    try {
        $ProgressPreference = 'SilentlyContinue'  # with it, Windows PowerShell takes many times as long
        foreach ($f in 'SHA256SUMS.txt', 'ccu-setup.exe') { Invoke-WebRequest "$release/$f" -OutFile (Join-Path $dir $f) -UseBasicParsing }
        $want = Get-Content (Join-Path $dir 'SHA256SUMS.txt') | Where-Object { $_ -match '^([0-9a-f]{64}) [ *]ccu-setup\.exe$' } | ForEach-Object { $Matches[1] }
        $sha = [Security.Cryptography.SHA256]::Create()
        $file = [IO.File]::OpenRead((Join-Path $dir 'ccu-setup.exe'))
        try { $got = -join ($sha.ComputeHash($file) | ForEach-Object { $_.ToString('x2') }) } finally { $file.Dispose() }
        if (-not $want -or $got -ne $want) { throw 'the download is damaged' }
        Start-CcuAppInstaller (Join-Path $dir 'ccu-setup.exe')
    } catch {
        Write-Host "  [warn] the desktop app was not installed: $($_.Exception.Message). Get ccu-setup.exe from https://github.com/CrazyMan28/claude_computer_use/releases/latest" -ForegroundColor Yellow
    } finally {
        Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Install-Ccu {
    $ErrorActionPreference = 'Stop'
    $release = 'https://github.com/CrazyMan28/claude_computer_use/releases/latest/download'
    $source = if ($env:CCU_SOURCE) { $env:CCU_SOURCE } else { "$release/ccu.tar.gz" }

    Write-Host ''
    Write-Host 'Claude Computer Use (ccu) installer' -ForegroundColor Cyan

    # 1. Claude Code
    if (Get-Command claude -ErrorAction SilentlyContinue) {
        Write-Host '  [ok]   Claude Code found'
    } elseif ($env:CCU_APP) {
        # The desktop app can install Claude Code afterwards.
        Write-Host '  [warn] Claude Code not found, so it is not connected yet' -ForegroundColor Yellow
    } else {
        Write-Host ''
        Write-Host 'Claude Code (the `claude` command) was not found.' -ForegroundColor Yellow
        Write-Host 'Install it first, open a new terminal, then re-run this installer:'
        Write-Host '    irm https://claude.ai/install.ps1 | iex'
        return
    }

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

    $setupArgs = @('setup')
    if ($env:CCU_SETUP_ARGS) { $setupArgs += ($env:CCU_SETUP_ARGS -split ' ' | Where-Object { $_ }) }
    $at = Get-CcuPlaces
    $bin = $at.bin

    # 3. keep the version that works now
    $upgrade = (Test-Path (Join-Path $bin 'ccu.exe')) -and (Test-Path $at.tool)
    if ($upgrade) {
        Invoke-CcuQuiet (Join-Path $bin 'ccu.exe') stop
        try { Backup-Ccu $at } catch { Invoke-CcuQuiet (Join-Path $bin 'ccu.exe') start; throw }
        Write-Host "  [ok]   current version backed up ($($at.backup))"
    }

    try {
        Update-Ccu $source $bin $setupArgs
    } catch {
        if (-not $upgrade) { throw }
        Write-Host "  [FAIL] $($_.Exception.Message)" -ForegroundColor Red
        Write-Host '  ...    putting the previous version back'
        Restore-Ccu $at $setupArgs
        throw 'The upgrade failed, so your previous version was put back and is running. Its tokens were replaced.'
    }

    $ccu = Join-Path $bin 'ccu.exe'

    # 4. the desktop app: of the release, or of a checkout that has built it. The app that runs this has itself.
    if (-not $env:CCU_SOURCE -and -not $env:CCU_APP) { Install-CcuApp $release ((& $ccu --version) -replace '^ccu ') }
    $app = if (Test-Path $source -PathType Container) { Get-ChildItem (Join-Path $source 'desktop\dist') -Filter 'ccu-setup-*.exe' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1 }
    if ($app) {
        Write-Host '  ...    installing the desktop app'
        try { Start-CcuAppInstaller $app.FullName }
        catch { Write-Host "  [warn] the desktop app was not installed: $($_.Exception.Message). Run $($app.FullName) yourself" -ForegroundColor Yellow }
    }

    # 5. what works, and on the last line what to do next
    Write-Host ''
    & $ccu doctor
}

function Update-Ccu($source, $bin, $setupArgs) {
    Write-Host '  ...    installing ccu (first run downloads Python 3.12 and dependencies)'
    & uv tool install --force --python 3.12 $source
    if ($LASTEXITCODE -ne 0) { throw "uv tool install failed ($LASTEXITCODE)" }
    $ccu = Join-Path $bin 'ccu.exe'
    if (-not (Test-Path $ccu)) { throw "ccu.exe not found in $bin" }
    # A folder of your own choice is yours to put on PATH.
    if (-not $env:UV_TOOL_BIN_DIR) { Invoke-CcuQuiet uv tool update-shell }
    if (-not ($env:Path -split ';' | Where-Object { $_ -eq $bin })) { $env:Path = "$bin;$env:Path" }
    Write-Host "  [ok]   ccu installed ($ccu)"
    Write-Host ''

    # `ccu setup` starts the server and makes a real test call. Not zero means it doesn't work.
    & $ccu @setupArgs
    if ($LASTEXITCODE -ne 0) { throw "ccu setup failed ($LASTEXITCODE)" }
}

Install-Ccu
