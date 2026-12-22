"""install.sh against stand-ins for uv and ccu: upgrade, and putting the old version back."""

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

    def go(source):
        root = tmp_path.as_posix()
        env = {**os.environ, "ROOT": root, "CCU_HOME": f"{root}/home", "CCU_DATA_DIR": f"{root}/data",
               "CCU_SOURCE": source}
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
