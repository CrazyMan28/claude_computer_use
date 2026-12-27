"""A run's own copy of a project, and the patch that comes back out.

The owner's side makes a Git bundle, so a run never needs access to the real
folder. The patch is computed with a new Git folder each time, because the agent
can change the settings of any that is there while it runs. Hooks, filters and
external diff tools are off, and Git itself is contained.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from claude_computer_use.hub.contain import Contained, clean_env

MAX_BUNDLE = 1024 * 1024 * 1024
MAX_PATCH = 10 * 1024 * 1024
KEEP_DAYS = 7
LOOK = 15  # seconds Git gets to look at a folder, while an agent or the owner waits for the answer
NULL = "NUL" if sys.platform == "win32" else "/dev/null"
NO_PROJECT = "That folder is not a Git project"
NO_COMMITS = "That project has no commits yet"
ELSEWHERE = "That project leads to another computer"


class WorkspaceError(Exception):
    """Safe to show."""


class GitSaidNo(WorkspaceError):
    """Git ran, and refused. Any other error is about Git itself."""


def _git(*args: str, cwd=None, env=None, timeout: float = 300, data: bytes = b"") -> bytes:
    exe = shutil.which("git")
    if not exe or not os.path.isabs(exe):
        raise WorkspaceError("Git is not installed")
    full = clean_env({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": NULL, "GIT_TERMINAL_PROMPT": "0",
                      "GIT_OPTIONAL_LOCKS": "0",
                      # A project can name the program that fetches what it is missing, so nothing is ever fetched for it.
                      "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none", **(env or {})})
    try:
        c = Contained([exe, "-c", f"core.hooksPath={NULL}", "-c", "core.fsmonitor=false", "-c", "core.longpaths=true",
                       "-c", "core.autocrlf=false", "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args],
                      cwd=cwd or os.getcwd(), env=full, stderr=subprocess.PIPE, binary=True)
    except OSError:
        raise WorkspaceError("Git could not be started") from None
    try:
        out, err = c.proc.communicate(data, timeout)
    except subprocess.TimeoutExpired:
        raise WorkspaceError("Git took too long") from None
    finally:
        c.kill()
    if c.proc.returncode:
        raise GitSaidNo(err.decode("utf-8", "replace").strip()[:300] or "Git failed")
    return out


def _remove(root: Path) -> None:
    def retry(fn, path, _exc):
        os.chmod(path, stat.S_IWRITE)  # Git marks its objects read-only
        fn(path)

    try:
        shutil.rmtree(root, onexc=retry)
    except OSError:
        shutil.rmtree(root, ignore_errors=True)


def _latest_only(path: Path, here: dict) -> bytes:
    """A bundle of just the last commit's files, for a copy that was cloned without its history."""
    tmp = Path(tempfile.mkdtemp(prefix="ccu-"))
    try:
        objects = _git("rev-parse", "--path-format=absolute", "--git-path", "objects", cwd=path, env=here)
        me = {"GIT_ALTERNATE_OBJECT_DIRECTORIES": objects.decode("utf-8", "surrogateescape").strip(),
              **{f"GIT_{who}_{k}": "ccu" for who in ("AUTHOR", "COMMITTER") for k in ("NAME", "EMAIL")}}
        tree = _git("rev-parse", "HEAD^{tree}", cwd=path, env=here).decode().strip()
        _git("init", "-q", "--bare", str(tmp))
        commit = _git("commit-tree", tree, "-m", "Copied by ccu", cwd=tmp, env=me).decode().strip()
        _git("update-ref", "--no-deref", "HEAD", commit, cwd=tmp, env=me)
        return _git("bundle", "create", "-q", "-", "HEAD", cwd=tmp, env=me)
    finally:
        _remove(tmp)


# ---- what a folder is, read by ccu itself. Git would follow a name to another computer.

def elsewhere(path: str) -> bool:
    """A share on another computer. Even asking whether it exists sends its name there, and on Windows the owner's
    sign-in."""
    return bool(re.match(r"[\\/]{2}|[\\/]\?\?[\\/]", path))


def real(path) -> Path:
    """The folder itself, with every link on the way followed, but none to another computer."""
    path, links = Path(os.path.abspath(path)), 0
    if elsewhere(str(path)):
        raise WorkspaceError(ELSEWHERE)
    if sys.platform == "win32" and any(":" in p for p in path.parts[1:]):  # another spelling of the same folder
        raise WorkspaceError("There is no folder there")
    at, todo = Path(path.anchor), list(reversed(path.parts[1:]))
    while todo:
        at /= todo.pop()
        if at.is_symlink():
            to, links = os.readlink(at), links + 1
            to = to[4:] if re.match(r"\\\\\?\\[A-Za-z]:", to) else to  # how Windows writes a link to a drive
            if elsewhere(to) or links > 40:
                raise WorkspaceError(ELSEWHERE)
            goal = Path(os.path.normpath(at.parent / to))
            at, todo = Path(goal.anchor), todo + list(reversed(goal.parts[1:]))
    at = at.resolve()  # and a drive letter can stand for a share
    if elsewhere(str(at)):
        raise WorkspaceError(ELSEWHERE)
    return at


def _text(file: Path) -> str:
    with open(file, "rb") as f:
        return f.read(1024 * 1024).decode("utf-8", "surrogateescape")


def _joined(at: Path, to: str) -> Path:
    if elsewhere(to):
        raise WorkspaceError(ELSEWHERE)
    return real(at / to)


def _git_folders(at: Path) -> tuple[Path, Path]:
    """The project's own Git folder, and the one it shares with its other working copies."""
    git = real(at / ".git")
    if git.is_file():
        if not (to := _text(git).rstrip("\r\n")).startswith("gitdir: "):
            raise WorkspaceError(NO_PROJECT)
        git = _joined(at, to[8:])
    more = real(git / "commondir")
    common = _joined(git, _text(more).rstrip("\r\n")) if more.is_file() else git
    if not (os.path.lexists(git / "HEAD") and all(real(common / k).is_dir() for k in ("objects", "refs"))):
        raise WorkspaceError(NO_PROJECT)  # Git would pass over it, and take the project around it
    return git, common


def _settings(file: Path, deep: int = 0) -> None:
    """Refuses settings that send Git to another computer, also those in the files they include."""
    at = real(file)
    if not at.is_file():
        return
    if deep > 10:
        raise WorkspaceError("That project's settings include too many others")
    # Not from the project's folder, and with none of its own, so that Git reads this one file and nothing else.
    listed = _git("config", "--file", str(at), "--no-includes", "-z", "--list", cwd=tempfile.gettempdir(),
                  env={"GIT_DIR": NULL}, timeout=LOOK)
    for entry in listed.decode("utf-8", "surrogateescape").split("\0"):
        key, _, value = entry.partition("\n")
        more = key == "include.path" or (key.startswith("includeif.") and key.endswith(".path"))
        if (more or key.startswith("core.")) and elsewhere(value):
            raise WorkspaceError(ELSEWHERE)
        if more:
            _settings(file.parent / os.path.expanduser(value), deep + 1)


def _borrows(objects: Path, deep: int = 0) -> None:
    """The same for the folders that a project takes files from."""
    at = real(objects)
    list_ = real(at / "info" / "alternates")
    if deep > 5 or not list_.is_file():  # Git goes no deeper either
        return
    for line in _text(list_).split("\n"):
        if line.startswith('"'):
            raise WorkspaceError("That project takes files from a folder with an odd name")
        if line and not line.startswith("#"):
            _borrows(_joined(at, line), deep + 1)


def _check(path) -> tuple[Path, dict]:
    """The folder, and what tells Git where its project is, so that it doesn't look for itself."""
    at = real(path)
    if not at.is_dir():
        raise WorkspaceError("There is no folder there")
    git, common = _git_folders(at)
    here = {"GIT_DIR": str(git), **({"GIT_COMMON_DIR": str(common)} if common != git else {})}
    try:
        for file in (common / "config", git / "config.worktree"):
            _settings(file)
        _borrows(common / "objects")
        # Git looks for itself this once: only then it refuses a project that belongs to another account.
        said = _git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=at,
                    env={"GIT_CEILING_DIRECTORIES": str(at.parent)}, timeout=LOOK)
    except GitSaidNo:
        raise WorkspaceError("Git can't read that project. It may belong to another account on this computer") from None
    if real(said.decode("utf-8", "surrogateescape").rstrip("\r\n")) != common:
        raise WorkspaceError(NO_PROJECT)
    try:
        _git("rev-parse", "--verify", "-q", "HEAD^{commit}", cwd=at, env=here, timeout=LOOK)
    except GitSaidNo:
        raise WorkspaceError(NO_COMMITS) from None
    return at, here


def project_of(path: Path) -> Path:
    """The Git project that this folder is in, or the folder itself."""
    return next((p for p in (path, *path.parents) if os.path.lexists(p / ".git")), path)


def repository(path: str) -> str:
    """Which repository a project's folder belongs to: the same for all its working copies. Empty if it has none."""
    try:
        return os.path.normcase(_git_folders(real(path))[1])
    except (WorkspaceError, OSError, ValueError):
        return ""


def folder_problem(path: str) -> str | None:
    """Why no agent could work on a copy of this folder, or None. Better said when it is chosen than at the first message."""
    try:
        _check(path)
    except WorkspaceError as exc:
        return str(exc)
    except (OSError, ValueError):
        return "That folder can't be read"
    return None


def make_bundle(path: str) -> bytes:
    """The project's committed history. Uncommitted changes are not included."""
    at, here = _check(path)
    shallow = _git("rev-parse", "--is-shallow-repository", cwd=at, env=here).strip() == b"true"
    data = _latest_only(at, here) if shallow else _git("bundle", "create", "-q", "-", "HEAD", cwd=at, env=here)
    if len(data) > MAX_BUNDLE:
        raise WorkspaceError("That project is too big (over 1 GB of history)")
    return data


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.work, self._meta = root / "work", root / "meta.git"
        self._base = ""

    @classmethod
    def create(cls, root: Path, bundle: bytes) -> "Workspace":
        ws = cls(root)
        root.mkdir(parents=True)
        ws.work.mkdir()
        f = root / "project.bundle"
        f.write_bytes(bundle)
        ours = {"GIT_ALLOW_PROTOCOL": "file"}  # from the bundle we just made
        _git("init", "-q", str(ws.work))
        _git("fetch", "-q", str(f), "HEAD", cwd=ws.work, env=ours)
        _git("checkout", "-q", "-b", "agent", "FETCH_HEAD", cwd=ws.work)
        (ws.work / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
        _git("init", "-q", "--bare", str(ws._meta))
        _git("fetch", "-q", str(f), "HEAD:refs/heads/base", cwd=ws._meta, env=ours)
        ws._base = _git("rev-parse", "refs/heads/base^{commit}", cwd=ws._meta).decode().strip()
        f.unlink()
        return ws

    def diff(self) -> bytes:
        """Everything the run changed since the start, committed or not."""
        tmp = Path(tempfile.mkdtemp(prefix="diff-", dir=self.root))
        try:
            _git("init", "-q", "--bare", str(tmp / "git"))
            env = {"GIT_DIR": str(tmp / "git"), "GIT_WORK_TREE": str(self.work), "GIT_INDEX_FILE": str(tmp / "index"),
                   "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(self._meta / "objects")}
            _git("read-tree", self._base, env=env, cwd=self.work)
            _git("add", "-u", env=env, cwd=self.work)
            _git("update-index", "--add", "--remove", "-z", "--stdin", env=env, cwd=self.work,
                 data=b"\0".join(self._new_files(env, tmp)))
            _git("diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", "--no-color",
                 f"--output={tmp / 'patch'}", self._base, "--", env=env, cwd=self.work)
            size = (tmp / "patch").stat().st_size
            if size > MAX_PATCH:
                raise WorkspaceError(f"The changes are too big to send: {size // 1048576} MB")
            return (tmp / "patch").read_bytes()
        finally:
            _remove(tmp)

    def _new_files(self, env: dict, tmp: Path) -> list[bytes]:
        """Files Git doesn't know yet. It lists a repository inside the copy as one name with a
        slash at the end and would leave out what is in it, so those are listed one by one."""
        out, look, seen = [], [b""], set()
        while look:
            at = look.pop()
            here = os.path.join(os.fsencode(self.work), at)
            real = os.path.realpath(here)
            if real in seen:  # a link back to where we already were
                continue
            seen.add(real)
            e = {**env, "GIT_WORK_TREE": os.fsdecode(here), "GIT_INDEX_FILE": str(tmp / "none")} if at else env
            for name in _git("ls-files", "-o", "--exclude-standard", "-z", env=e, cwd=os.fsdecode(here)).split(b"\0"):
                if name:
                    (look if name.endswith(b"/") else out).append(at + name)
        return out

    def keep(self) -> None:
        """The patch could not be made, so the files stay for the owner to look at."""
        _remove(self.work / ".git")  # an agent may have put commands in its settings
        (self.root / "KEEP").touch()

    def sweep(self) -> None:
        """Remove what a crash left behind, and what was kept long enough."""
        mark = self.root / "KEEP"
        if not mark.exists() or time.time() - mark.stat().st_mtime > KEEP_DAYS * 86400:
            self.remove()

    def remove(self) -> None:
        _remove(self.root)
