"""A run's own copy of a project, and the patch that comes back out.

The owner's side makes a Git bundle, so a run never needs access to the real
folder. The patch is computed with a new Git folder each time, because the agent
can change the settings of any that is there while it runs. Hooks, filters and
external diff tools are off, and Git itself is contained.
"""

from __future__ import annotations

import os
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


class WorkspaceError(Exception):
    """Safe to show."""


def _git(*args: str, cwd=None, env=None, timeout: float = 300, data: bytes = b"") -> bytes:
    exe = shutil.which("git")
    if not exe or not os.path.isabs(exe):
        raise WorkspaceError("Git is not installed")
    null = "NUL" if sys.platform == "win32" else "/dev/null"
    full = clean_env({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": null, "GIT_TERMINAL_PROMPT": "0",
                      "GIT_OPTIONAL_LOCKS": "0",
                      # A project can name the program that fetches what it is missing, so nothing is ever fetched for it.
                      "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none", **(env or {})})
    try:
        c = Contained([exe, "-c", f"core.hooksPath={null}", "-c", "core.fsmonitor=false", "-c", "core.longpaths=true",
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
        raise WorkspaceError(err.decode("utf-8", "replace").strip()[:300] or "Git failed")
    return out


def _remove(root: Path) -> None:
    def retry(fn, path, _exc):
        os.chmod(path, stat.S_IWRITE)  # Git marks its objects read-only
        fn(path)

    try:
        shutil.rmtree(root, onexc=retry)
    except OSError:
        shutil.rmtree(root, ignore_errors=True)


def _latest_only(path: str) -> bytes:
    """A bundle of just the last commit's files, for a copy that was cloned without its history."""
    tmp = Path(tempfile.mkdtemp(prefix="ccu-"))
    try:
        objects = _git("rev-parse", "--path-format=absolute", "--git-path", "objects", cwd=path)
        me = {"GIT_ALTERNATE_OBJECT_DIRECTORIES": objects.decode("utf-8", "surrogateescape").strip(),
              **{f"GIT_{who}_{k}": "ccu" for who in ("AUTHOR", "COMMITTER") for k in ("NAME", "EMAIL")}}
        tree = _git("rev-parse", "HEAD^{tree}", cwd=path).decode().strip()
        _git("init", "-q", "--bare", str(tmp))
        commit = _git("commit-tree", tree, "-m", "Copied by ccu", cwd=tmp, env=me).decode().strip()
        _git("update-ref", "--no-deref", "HEAD", commit, cwd=tmp, env=me)
        return _git("bundle", "create", "-q", "-", "HEAD", cwd=tmp, env=me)
    finally:
        _remove(tmp)


def _check(path: str) -> None:
    if not Path(path).is_dir():
        raise WorkspaceError("There is no folder there")
    if not (Path(path) / ".git").exists():
        raise WorkspaceError("That folder is not a Git project")
    _git("--version")
    try:
        _git("rev-parse", "--verify", "-q", "HEAD^{commit}", cwd=path)
    except WorkspaceError:
        raise WorkspaceError("That project has no commits yet") from None


def project_of(path: Path) -> Path:
    """The Git project that this folder is in, or the folder itself."""
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), path)


def folder_problem(path: str) -> str | None:
    """Why no agent could work on a copy of this folder, or None. Better said when it is chosen than at the first message."""
    try:
        _check(path)
    except WorkspaceError as exc:
        return str(exc)
    return None


def make_bundle(path: str) -> bytes:
    """The project's committed history. Uncommitted changes are not included."""
    _check(path)
    shallow = _git("rev-parse", "--is-shallow-repository", cwd=path).strip() == b"true"
    data = _latest_only(path) if shallow else _git("bundle", "create", "-q", "-", "HEAD", cwd=path)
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
