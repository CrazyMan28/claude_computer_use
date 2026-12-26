"""install.sh against stand-ins for uv and ccu: upgrade, and putting the old version back."""

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "install.sh"
GIT_BASH = Path(r"C:\Program Files\Git\bin\bash.exe")
BASH = str(GIT_BASH) if sys.platform == "win32" else shutil.which("bash")
pytestmark = pytest.mark.skipif(not BASH or not Path(BASH).exists(), reason="needs bash")

# "Installing" writes the version named by the source into the tool folder and a ccu that reports it.
UV = r'''#!/usr/bin/env bash
case "$*" in
  "tool dir") echo "$ROOT/tools" ;;
  "tool dir --bin") echo "$ROOT/bin" ;;
  tool\ install*)
    src="${@: -1}"
    [[ "$src" == nothing ]] && exit 2
    mkdir -p "$ROOT/tools/claude-computer-use" "$ROOT/bin"
    echo "$src" > "$ROOT/tools/claude-computer-use/version"
    cat > "$ROOT/bin/ccu" <<'CCU'
#!/usr/bin/env bash
v="$(cat "$ROOT/tools/claude-computer-use/version")"
echo "$v $*" >> "$ROOT/calls"
if [[ "$1" == setup ]]; then
  [[ "$v" == broken ]] && { echo changed-by-broken > "$CCU_HOME/config.yaml"; exit 1; }
fi
exit 0
CCU
    chmod +x "$ROOT/bin/ccu" ;;
esac
'''


@pytest.fixture
def run(tmp_path):
    fake = tmp_path / "fake"
    fake.mkdir()
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "config.yaml").write_text("mine\n")
    for name, body in {"uv": UV, "claude": "#!/usr/bin/env bash\n"}.items():
        (fake / name).write_bytes(body.encode())
        (fake / name).chmod(0o755)

    def go(source, **more):
        root = tmp_path.as_posix()
        env = {**os.environ, "ROOT": root, "CCU_HOME": f"{root}/home", "CCU_DATA_DIR": f"{root}/data",
               "XDG_DATA_HOME": f"{root}/share", **({"CCU_SOURCE": source} if source else {}), **more}
        r = subprocess.run([BASH, "-c", 'export PATH="$(cd "$1" && pwd):$PATH"; bash "$2"', "_", fake.as_posix(),
                            SCRIPT.as_posix()], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        version = tmp_path / "tools/claude-computer-use/version"
        return r, version.read_text().strip() if version.exists() else None

    go.path = tmp_path
    return go


def test_first_install_and_upgrade(run):
    r, version = run("one")
    assert r.returncode == 0, r.stderr
    assert version == "one"
    r, version = run("two")
    assert r.returncode == 0, r.stderr
    assert version == "two"
    calls = (run.path / "calls").read_text().splitlines()
    assert calls == ["one setup", "one doctor", "one stop", "two setup", "two doctor"]


@pytest.mark.parametrize("bad", ["broken", "nothing"])
def test_a_failed_upgrade_puts_the_old_version_and_settings_back(run, bad):
    run("one")
    r, version = run(bad)
    assert r.returncode != 0
    assert "previous version was put back" in r.stderr
    assert version == "one"
    assert (run.path / "home/config.yaml").read_text() == "mine\n"
    assert (run.path / "calls").read_text().splitlines()[-1] == "one setup --rotate-token"
    if sys.platform != "win32":
        assert (run.path / "data-backup").stat().st_mode & 0o077 == 0


def test_a_failed_first_install_just_fails(run):
    r, version = run("nothing")
    assert r.returncode != 0
    assert version is None and "put back" not in r.stderr


def test_a_backup_that_cannot_be_made_leaves_the_old_version_running(run):
    run("one")
    (run.path / "data-backup").mkdir()  # somebody else's folder, so it is not replaced
    r, version = run("two")
    assert r.returncode != 0
    assert "is not a ccu backup" in r.stderr
    assert version == "one"
    assert (run.path / "calls").read_text().splitlines()[-2:] == ["one stop", "one start"]


# ---- the desktop app comes along

# "Downloading" takes the file with that name from a folder. The names say what was asked for.
CURL = r'''#!/usr/bin/env bash
out="$3"; url="$4"
echo "$url" >> "$ROOT/urls"
cp "$ROOT/release/${url##*/}" "$out"
'''


@pytest.fixture
def release(run):
    root = run.path
    (root / "release").mkdir()
    for n in ("ccu.deb", "ccu.AppImage"):
        (root / "release" / n).write_bytes(n.encode())
    sums = "".join(f"{hashlib.sha256(n.encode()).hexdigest()} *{n}\n" for n in ("ccu.AppImage", "ccu.deb"))
    (root / "release" / "SHA256SUMS.txt").write_bytes(sums.encode())

    def fake(name, body):
        (root / "fake" / name).write_bytes(body.encode())
        (root / "fake" / name).chmod(0o755)

    fake("curl", CURL)
    fake("uname", "#!/usr/bin/env bash\necho x86_64\n")
    run.fake = fake
    return root


BASE = "https://github.com/CrazyMan28/claude_computer_use/releases/latest/download"


@pytest.mark.skipif(bool(shutil.which("apt-get")), reason="this system would take the .deb")
def test_the_app_is_installed_too_when_the_release_is(run, release):
    r, version = run(None)
    assert r.returncode == 0, r.stderr
    assert version == f"{BASE}/ccu.tar.gz"
    assert (release / "urls").read_text().split() == [f"{BASE}/SHA256SUMS.txt", f"{BASE}/ccu.AppImage"]
    assert (release / "data/ccu.AppImage").read_bytes() == b"ccu.AppImage"
    entry = (release / "share/applications/ccu-desktop.desktop").read_text()
    assert "data/ccu.AppImage" in entry and "Name=ccu" in entry
    assert (release / "calls").read_text().splitlines()[-1].endswith("doctor")  # its last line is the next step


def test_a_damaged_app_is_not_installed(run, release):
    for n in ("ccu.deb", "ccu.AppImage"):
        (release / "release" / n).write_bytes(b"something else")
    r, version = run(None)
    assert r.returncode == 0 and version and not (release / "data/ccu.AppImage").exists()
    assert "[warn]" in r.stdout and "app" in r.stdout


def test_a_deb_goes_through_apt_or_says_how(run, release):
    run.fake("apt-get", "#!/usr/bin/env bash\n")
    run.fake("sudo", '#!/usr/bin/env bash\necho "$*" >> "$ROOT/sudo"\n')
    r, _ = run(None)
    assert r.returncode == 0, r.stderr
    assert (release / "sudo").read_text().split()[:4] == ["-n", "apt-get", "install", "-y"]
    run.fake("sudo", "#!/usr/bin/env bash\nexit 1\n")
    r, _ = run(None)
    assert r.returncode == 0 and "sudo apt install" in r.stdout and (release / "data/ccu.deb").exists()


def test_the_app_itself_and_other_sources_bring_no_app(run, release):
    run("one")
    run(None, CCU_APP="1")
    assert not (release / "urls").exists()


# ---- the same on Windows, where a download is a function

PS1 = SCRIPT.with_name("install.ps1")
LOAD = r"""
$ast = [Management.Automation.Language.Parser]::ParseFile('{ps1}', [ref]$null, [ref]$null)
$ast.FindAll({{ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }}, $false) | ForEach-Object {{ Invoke-Expression $_.Extent.Text }}
function Invoke-WebRequest($Uri, $OutFile, [switch]$UseBasicParsing) {{ Add-Content '{log}' "get $Uri"; Copy-Item (Join-Path '{release}' ($Uri -split '/')[-1]) $OutFile }}
function Start-Process($FilePath, $ArgumentList, [switch]$Wait, [switch]$PassThru) {{ Add-Content '{log}' "run $(Split-Path $FilePath -Leaf) $ArgumentList $([IO.File]::ReadAllText($FilePath))"; [pscustomobject]@{{ ExitCode = 0 }} }}
function Get-CcuAppVersion {{ '{installed}' }}
$ErrorActionPreference = 'Stop'
Install-CcuApp 'https://x.example/download' '0.3.7'
"""


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell")
@pytest.mark.parametrize("shell", ["powershell", "pwsh"])
@pytest.mark.parametrize("installed, damaged, ran", [("", False, True), ("0.3.6", False, True), ("0.3.7", False, False),
                                                    ("", True, False)])
def test_windows_gets_the_app_once_and_only_whole(tmp_path, shell, installed, damaged, ran):
    if not shutil.which(shell):
        pytest.skip(shell)
    release, log = tmp_path / "release", tmp_path / "log"
    release.mkdir()
    (release / "ccu-setup.exe").write_bytes(b"other" if damaged else b"app")
    (release / "SHA256SUMS.txt").write_bytes(f"{'0' * 64} *ccu.deb\n{hashlib.sha256(b'app').hexdigest()} *ccu-setup.exe\n".encode())
    (tmp_path / "t.ps1").write_text(LOAD.format(ps1=PS1, log=log, release=release, installed=installed), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if shell == "pwsh" or k.lower() != "psmodulepath"}
    r = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp_path / "t.ps1")],
                       capture_output=True, text=True, timeout=60, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    did = log.read_text().splitlines() if log.exists() else []
    assert ("run ccu-setup.exe /S app" in did) is ran and bool(did) is (installed != "0.3.7")
    assert ("[warn]" in r.stdout) is damaged


def test_the_windows_installer_brings_the_app_only_with_the_release():
    text = PS1.read_text(encoding="utf-8")
    assert "if (-not $env:CCU_SOURCE -and -not $env:CCU_APP) { Install-CcuApp" in text
    assert text.index("{ Install-CcuApp") < text.index("& $ccu doctor")
