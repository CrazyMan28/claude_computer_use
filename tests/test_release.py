"""Every release gets its own version, and the desktop app carries ccu itself."""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
PLACES = ["pyproject.toml", "uv.lock", "src/claude_computer_use/__init__.py", "desktop/package.json",
          "desktop/package-lock.json", "android/app/build.gradle.kts"]


def script(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def copy(tmp_path):
    for p in PLACES:
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / p, tmp_path / p)
    return tmp_path


def versions(root):
    text = {p: (root / p).read_text(encoding="utf-8") for p in PLACES}
    lock = json.loads(text["desktop/package-lock.json"])
    return {
        "pyproject": re.search(r'^version = "(.+)"', text["pyproject.toml"], re.M)[1],
        "uv.lock": re.search(r'name = "claude-computer-use"\nversion = "(.+)"', text["uv.lock"])[1],
        "server": re.search(r'__version__ = "(.+)"', text["src/claude_computer_use/__init__.py"])[1],
        "desktop": json.loads(text["desktop/package.json"])["version"],
        "desktop lock": lock["version"], "desktop lock 2": lock["packages"][""]["version"],
        "android": re.search(r'versionName = "(.+)"', text["android/app/build.gradle.kts"])[1],
    }


def test_every_part_of_ccu_has_the_same_version():
    assert len(set(versions(REPO).values())) == 1


def test_a_new_version_reaches_every_part_and_changes_nothing_else(copy):
    before = {p: (copy / p).read_text(encoding="utf-8").splitlines() for p in PLACES}
    script("set_version").set_version(copy, "0.3.41")
    assert set(versions(copy).values()) == {"0.3.41"}
    gradle = (copy / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    assert re.search(r"versionCode = (\d+)", gradle)[1] == "30041"
    for p in PLACES:
        after = (copy / p).read_text(encoding="utf-8").splitlines()
        changed = [new for old, new in zip(before[p], after, strict=True) if old != new]
        assert changed and all("0.3.41" in line or "versionCode" in line for line in changed), p


def test_android_takes_each_release_as_newer_than_the_one_before():
    code = script("set_version").android_code
    order = ["0.2.0", "0.2.1", "0.2.9999", "0.3.1", "1.0.2"]
    assert [code(v) for v in order] == sorted({code(v) for v in order})
    assert code("0.2.1") > 2  # what the first builds by hand had


def test_a_build_of_a_pull_request_never_looks_newer_than_a_release():
    # The two count separately. Whoever tried build 17 got no update until release 18.
    text = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    numbers = re.findall(r"set_version\.py --release (.+)", text)
    assert numbers == ["${{ github.event_name == 'push' && github.run_number || 1 }}"] * 2
    code = script("set_version").android_code
    assert code(versions(REPO)["pyproject"]) > code("0.2.17"), "somebody has that build"


@pytest.mark.parametrize("bad", ["", "1.2", "v0.2.1", "0.2.1-beta", "0.2.10000", "0.100.1", "0.2.1\n", "0.2.1; rm x"])
def test_anything_but_a_plain_version_is_refused(copy, bad):
    before = versions(copy)
    with pytest.raises(ValueError):
        script("set_version").set_version(copy, bad)
    assert versions(copy) == before


def test_the_release_number_becomes_the_last_part(copy):
    r = subprocess.run([sys.executable, str(REPO / "scripts/set_version.py"), "--release", "7", "--root", str(copy)],
                       capture_output=True, text=True)
    major_minor = versions(REPO)["pyproject"].rsplit(".", 1)[0]
    assert (r.returncode, r.stdout.strip()) == (0, f"{major_minor}.7"), r.stderr
    assert set(versions(copy).values()) == {f"{major_minor}.7"}


@pytest.mark.skipif(not shutil.which("uv"), reason="needs uv")
def test_the_app_carries_ccu_its_exact_parts_and_the_installer(tmp_path):
    out = tmp_path / "server"
    script("bundle_server").bundle(out)
    version = versions(REPO)["pyproject"]
    win = sys.platform == "win32"
    assert {p.name for p in out.iterdir()} == {
        f"claude_computer_use-{version}-py3-none-any.whl", "constraints.txt", "uv-license.txt",
        *(("install.ps1", "uv.exe") if win else ("install.sh", "uv"))}
    pins = [x.partition(";")[0].strip() for x in (out / "constraints.txt").read_text().splitlines()]
    assert len(pins) > 20 and all(re.fullmatch(r"[a-z0-9._-]+==[\w.]+", p) for p in pins)
    assert subprocess.run([str(out / ("uv.exe" if win else "uv")), "--version"], capture_output=True).returncode == 0


GIT_BASH = Path(r"C:\Program Files\Git\bin\bash.exe")
BASH = str(GIT_BASH) if sys.platform == "win32" else shutil.which("bash")


@pytest.fixture
def publish(tmp_path):
    """publish_release.sh in a copy of its folder, with a stand-in for gh that writes down what it is told."""
    root = tmp_path / "repo"
    for p in [*PLACES, "scripts/set_version.py", "scripts/publish_release.sh"]:
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_bytes((REPO / p).read_bytes().replace(b"\r\n", b"\n"))
    fake, files = tmp_path / "fake", tmp_path / "files"
    fake.mkdir(), files.mkdir()
    (fake / "gh").write_bytes(b'#!/usr/bin/env bash\nif [[ "$2" == list ]]; then printf "%s\\n" $THERE; '
                              b'else printf "%s\\0" "$@" > "$SAID"; fi\n')
    (fake / "gh").chmod(0o755)

    def go(*names, there=""):
        for n in names:
            (files / n).write_text(n)
        env = {**os.environ, "PYTHON": Path(sys.executable).as_posix(), "SAID": (tmp_path / "said").as_posix(), "THERE": there,
               "GITHUB_RUN_NUMBER": "7", "GITHUB_SHA": "abc", "GITHUB_REPOSITORY": "o/r"}
        r = subprocess.run([BASH, "-c", 'export PATH="$(cd "$1" && pwd):$PATH"; bash "$2" "$3"', "_", fake.as_posix(),
                            (root / "scripts/publish_release.sh").as_posix(), files.as_posix()],
                           env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        said = tmp_path / "said"
        return r, said.read_text(encoding="utf-8").split("\0")[:-1] if said.exists() else None, files
    return go


APPS = ["ccu-setup-{}.exe", "ccu-{}-x86_64.AppImage", "ccu-{}-amd64.deb", "ccu.tar.gz"]
needs_bash = pytest.mark.skipif(not BASH or not Path(BASH).exists(), reason="needs bash")


@needs_bash
def test_a_release_has_every_app_and_their_checksums(publish):
    v = versions(REPO)["pyproject"].rsplit(".", 1)[0] + ".7"
    apps = [a.format(v) for a in APPS]
    r, said, files = publish(*apps, "ccu.apk")
    assert r.returncode == 0, r.stderr
    assert said[:3] == ["release", "create", f"v{v}"]
    assert sorted(said[said.index("--") + 1:]) == sorted([*apps, f"ccu-{v}.apk", "SHA256SUMS.txt"])
    assert said[said.index("--target") + 1] == "abc" and said[said.index("--repo") + 1] == "o/r"
    sums = (files / "SHA256SUMS.txt").read_text().splitlines()
    assert {line.split(maxsplit=1)[1].lstrip("*") for line in sums} == {*apps, f"ccu-{v}.apk"}
    assert f"ccu-{v}.apk" in said[said.index("--notes") + 1]


@needs_bash
def test_without_a_signing_key_a_release_has_the_test_build_and_says_what_that_means(publish):
    v = versions(REPO)["pyproject"].rsplit(".", 1)[0] + ".7"
    r, said, files = publish(*[a.format(v) for a in APPS], "ccu-debug.apk")
    assert r.returncode == 0, r.stderr
    assert f"ccu-{v}-debug.apk" in said[said.index("--") + 1:] and "ccu-debug.apk" not in said
    assert f"ccu-{v}-debug.apk" in (files / "SHA256SUMS.txt").read_text()
    notes = said[said.index("--notes") + 1]
    assert f"| Android phone | `ccu-{v}-debug.apk` |" in notes and "ccu reset-phones" in notes


@pytest.mark.skipif(not BASH or not Path(BASH).exists(), reason="needs bash")
@pytest.mark.parametrize("key, made", [("", "ccu-debug.apk"), ("a key", "ccu.apk")])
def test_every_release_gets_an_android_app(tmp_path, key, made):
    jobs = {n: yaml.safe_load((REPO / f".github/workflows/{n}.yml").read_text(encoding="utf-8"))["jobs"] for n in ("ci", "release")}
    kept = next(s["with"] for s in jobs["ci"]["android"]["steps"] if "upload-artifact" in s.get("uses", ""))
    steps = jobs["release"]["sign"]["steps"]
    got = next(s["with"] for s in steps if "download-artifact" in s.get("uses", ""))
    assert got["name"] == kept["name"]
    # An artifact keeps the folders below the one that all its files share.
    paths = [Path(p) for p in kept["path"].split()]
    for p in paths:
        f = tmp_path / got["path"] / p.relative_to(os.path.commonpath([x.parent for x in paths]))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(p.name)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/sign_apk.sh").write_bytes(b'#!/usr/bin/env bash\n[[ -f "$1" ]] && cp "$1" "$2"\n')
    (tmp_path / "scripts/sign_apk.sh").chmod(0o755)
    run = next(s["run"] for s in steps if "sign_apk.sh" in s.get("run", ""))
    r = subprocess.run([BASH, "-e", "-c", run], cwd=tmp_path, capture_output=True, text=True, timeout=60,
                       env={**os.environ, "ANDROID_KEYSTORE": key, "ANDROID_KEYSTORE_PASSWORD": key, "GITHUB_OUTPUT": (tmp_path / "out").as_posix()})
    assert r.returncode == 0, r.stderr
    assert [p.name for p in tmp_path.glob("*.apk")] == [made]
    up = next(s for s in steps if "upload-artifact" in s.get("uses", ""))
    assert "if" not in up and Path(made).match(up["with"]["path"]) and up["with"]["name"].startswith("app-")


@needs_bash
@pytest.mark.parametrize("there, latest", [("", "true"), ("v{0}.6 v{0}.5", "true"), ("v{0}.10 v{0}.6", "false")])
def test_a_release_that_finishes_late_does_not_become_the_latest(publish, there, latest):
    line = versions(REPO)["pyproject"].rsplit(".", 1)[0]
    r, said, _ = publish(*[a.format(f"{line}.7") for a in APPS], "ccu.apk", there=there.format(line))
    assert r.returncode == 0, r.stderr
    assert f"--latest={latest}" in said


def test_the_one_command_installs_take_the_latest_release():
    # main's own version never changes, so the apps would take newer code from there for older.
    url = "https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu.tar.gz"
    for name in ("install.ps1", "install.sh"):
        text = (REPO / name).read_text(encoding="utf-8")
        assert url in text and "refs/heads/main.zip" not in text


@needs_bash
@pytest.mark.parametrize("missing", [0, 3, 4])
def test_nothing_is_released_when_an_app_is_missing(publish, missing):
    v = versions(REPO)["pyproject"].rsplit(".", 1)[0] + ".7"
    names = [*[a.format(v) for a in APPS], "ccu.apk"]
    gone = names.pop(missing).replace("ccu.apk", f"ccu-{v}.apk")
    r, said, _ = publish(*names)
    assert r.returncode != 0 and said is None and f"missing: {gone}" in r.stderr


def test_nothing_that_was_downloaded_can_replace_a_script_next_to_the_key():
    jobs = yaml.safe_load((REPO / ".github/workflows/release.yml").read_text(encoding="utf-8"))["jobs"]
    for job in (jobs["sign"], jobs["publish"]):
        assert all(s["with"].get("path") for s in job["steps"] if "download-artifact" in s.get("uses", ""))
    assert jobs["sign"]["environment"] == "release"  # its secrets are only for main
    secret = [name for name, job in jobs.items() if "secrets." in json.dumps(job)]
    assert secret == ["sign"]
