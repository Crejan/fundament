from __future__ import annotations

import fnmatch
import hashlib
import os
import stat
from pathlib import Path

from ansible import constants as C
from ansible.plugins.action import ActionBase

CHUNK = 1 << 20


def _sha256(fd: int) -> str:
    digest = hashlib.sha256()
    with os.fdopen(fd, "rb") as fh:
        while block := fh.read(CHUNK):
            digest.update(block)
    return digest.hexdigest()


def release_root() -> str:
    """The collections path this action ships in: <root>/ansible_collections/<ns>/<coll>/
    plugins/action/<this file>, resolved by real path."""
    return str(Path(os.path.realpath(__file__)).parents[5])


def fetch_root(local_tmp: str) -> str:
    """Where controller_wheels lays what it fetched: below the run's local temporary
    directory, which no host or site variable names."""
    return os.path.join(os.path.realpath(local_tmp), "fundament-wheels")


def _refusal(base: str, roots: list[str]) -> str | None:
    """Lexical: absolute, no `..`, below a real root. The descent by descriptor then
    follows no link, so lexically below is really below."""
    if not os.path.isabs(base):
        return f"{base!r} is not an absolute path"
    if ".." in base.split("/"):
        return f"{base!r} holds a .. component"
    norm = os.path.normpath(base)
    if not any(norm == r or norm.startswith(r.rstrip("/") + "/") for r in roots):
        return f"{base!r} is outside the role's files directory and the release root"
    return None


def controller_files(paths: list[str], patterns: list[str],
                     roots: list[str]) -> list[dict[str, str]]:
    """The regular files directly in `paths` whose name matches one of `patterns`, with
    their sha256, sorted by path; a missing directory lists nothing. Decision 49: every
    path lies below one of `roots` (the role's files directory, the release root), without
    `..`; a pattern is a file-name glob, never a path; a link on the way or a matching
    entry that is a link is refused. Every directory and file is opened by descriptor
    without following a link, so the object checked is the object read (review L3).
    Raises ValueError on a refusal."""
    from fundament_secrets import open_dir

    real_roots = [os.path.realpath(r) for r in roots]
    for pattern in patterns:
        if "/" in pattern or pattern in (".", ".."):
            raise ValueError(f"pattern {pattern!r} is a file name glob, never a path")
    out = []
    for base in paths:
        if (why := _refusal(base, real_roots)) is not None:
            raise ValueError(why)
        try:
            dfd = open_dir(base)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ValueError(f"{base!r}: {exc.filename} is a link or no directory (a link on "
                             "the way)") from None
        try:
            for name in os.listdir(dfd):
                if not any(fnmatch.fnmatchcase(name, p) for p in patterns):
                    continue
                path = os.path.join(base, name)
                try:
                    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
                except OSError as exc:
                    if stat.S_ISLNK(os.lstat(name, dir_fd=dfd).st_mode):
                        raise ValueError(f"{path} is a link; a role's controller files hold "
                                         "none") from None
                    raise ValueError(f"{path}: {exc.strerror}") from None
                if stat.S_ISREG(os.fstat(fd).st_mode):
                    out.append({"path": path, "checksum": _sha256(fd)})
                else:
                    os.close(fd)
        finally:
            os.close(dfd)
    return sorted(out, key=lambda f: f["path"])


class ActionModule(ActionBase):
    """Runs in the controller process: no inventory host and no transport, so no site
    host named like the controller can answer for it (decision 48, ruling 2); reads only
    below the calling role's files directory, the release root (decision 49) or what
    controller_wheels laid down in this run."""

    TRANSFERS_FILES = False
    _requires_connection = False
    _VALID_ARGS = frozenset({"paths", "patterns"})

    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        args = self._task.args
        paths, patterns = args.get("paths"), args.get("patterns")
        if not (isinstance(paths, list) and all(isinstance(p, str) for p in paths)
                and isinstance(patterns, list) and patterns
                and all(isinstance(p, str) for p in patterns)):
            return {**result, "failed": True,
                    "msg": "controller_files: paths and patterns are lists of strings"}
        role = getattr(self._task, "_role", None)
        roots = [release_root(), fetch_root(C.DEFAULT_LOCAL_TMP)]
        if role is not None and getattr(role, "_role_path", None):
            roots.append(os.path.join(role._role_path, "files"))
        try:
            files = controller_files([str(p) for p in paths], [str(p) for p in patterns],
                                     roots)
        except (OSError, ValueError) as exc:
            return {**result, "failed": True, "msg": f"controller_files: {exc}"}
        return {**result, "changed": False, "files": files}
