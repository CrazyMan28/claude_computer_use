"""A run's own copy of a project, and the patch that comes back out.

The owner's side makes a Git bundle, so a run never needs access to the real
folder. The patch is computed with a second Git directory that the agent's copy
doesn't configure, with hooks, filters and external diff tools off.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from claude_computer_use.hub.contain import clean_env

MAX_BUNDLE = 1024 * 1024 * 1024
MAX_PATCH = 10 * 1024 * 1024


class WorkspaceError(Exception):
    """Safe to show."""


def _git(*args: str, cwd=None, env=None, timeout: float = 300) -> bytes:
    exe = shutil.which("git")
    if not exe or not os.path.isabs(exe):
        raise WorkspaceError("Git is not installed")
    null = "NUL" if sys.platform == "win32" else "/dev/null"
    full = clean_env({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": null, "GIT_TERMINAL_PROMPT": "0",
                      "GIT_OPTIONAL_LOCKS": "0", **(env or {})})
    try:
        r = subprocess.run(
            [exe, "-c", f"core.hooksPath={null}", "-c", "core.fsmonitor=false", "-c", "core.longpaths=true",
             "-c", "core.autocrlf=false", *args],
            cwd=cwd, env=full, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise WorkspaceError("Git took too long") from None
    if r.returncode:
        raise WorkspaceError(r.stderr.decode("utf-8", "replace").strip()[:300] or "Git failed")
    return r.stdout


def make_bundle(path: str) -> bytes:
    """The project's committed history. Uncommitted changes are not included."""
    if not (Path(path) / ".git").exists():
        raise WorkspaceError("That folder is not a Git project")
    try:
        _git("rev-parse", "--verify", "-q", "HEAD^{commit}", cwd=path)
    except WorkspaceError:
        raise WorkspaceError("That project has no commits yet") from None
    data = _git("bundle", "create", "-q", "-", "HEAD", cwd=path)
    if len(data) > MAX_BUNDLE:
        raise WorkspaceError("That project is too big (over 1 GB of history)")
    return data


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.work, self._meta = root / "work", root / "meta.git"

    @classmethod
    def create(cls, root: Path, bundle: bytes) -> "Workspace":
        ws = cls(root)
        root.mkdir(parents=True)
        ws.work.mkdir()
        f = root / "project.bundle"
        f.write_bytes(bundle)
        _git("init", "-q", str(ws.work))
        _git("fetch", "-q", str(f), "HEAD", cwd=ws.work)
        _git("checkout", "-q", "-b", "agent", "FETCH_HEAD", cwd=ws.work)
        (ws.work / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
        _git("init", "-q", "--bare", str(ws._meta))
        _git("fetch", "-q", str(f), "HEAD:refs/heads/base", cwd=ws._meta)
        f.unlink()
        return ws

    def diff(self) -> str:
        """Everything the run changed since the start, committed or not."""
        env = {"GIT_DIR": str(self._meta), "GIT_WORK_TREE": str(self.work),
               "GIT_INDEX_FILE": str(self.root / "index")}
        _git("read-tree", "base", env=env, cwd=self.work)
        _git("add", "-A", env=env, cwd=self.work)
        out = _git("diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", "--no-color", "base",
                   env=env, cwd=self.work)
        if len(out) > MAX_PATCH:
            return f"(The changes are too big to send: {len(out) // 1048576} MB)"
        return out.decode("utf-8", "replace")

    def remove(self) -> None:
        def retry(fn, path, _exc):
            os.chmod(path, stat.S_IWRITE)  # Git marks its objects read-only
            fn(path)

        try:
            shutil.rmtree(self.root, onexc=retry)
        except OSError:
            shutil.rmtree(self.root, ignore_errors=True)
