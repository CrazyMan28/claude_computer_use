# Claude Computer Use (ccu) - uninstaller for Windows.
#
#   irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/uninstall.ps1 | iex
#
# Removes the Claude Code MCP entry and skill, autostart, the Chrome pairing host,
# the extension files and the desktop app, then the uv tool. Set $env:CCU_PURGE = '1' to also delete
# the config/token (~\.ccu) and logs.

function Uninstall-Ccu {
    $ErrorActionPreference = 'Continue'
    $ccu = Get-Command ccu -ErrorAction SilentlyContinue
    if ($ccu) {
        $uargs = @('uninstall')
        if ($env:CCU_PURGE -eq '1') { $uargs += '--purge' }
        & $ccu.Source @uargs
    } else {
        Write-Host 'ccu not found on PATH; skipping `ccu uninstall`.'
    }
    $app = Get-Item "$env:LOCALAPPDATA\Programs\ccu-desktop\Uninstall ccu.exe" -ErrorAction SilentlyContinue
    if ($app) {
        Start-Process $app.FullName -ArgumentList '/S' -Wait
        Write-Host '  [ok]   removed the desktop app'
    }
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        & uv tool uninstall claude-computer-use
    }
    Write-Host 'Also remove "CCU Bridge" from chrome://extensions if you loaded it.'
}

Uninstall-Ccu
