from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import urllib.parse

from ansible import constants as C
from ansible.module_utils.urls import open_url
from ansible.plugins.action import ActionBase
from ansible_collections.fundament.core.plugins.action.controller_files import (
    controller_files,
    fetch_root,
    release_root,
)

WHEEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\.whl")
SHA256 = re.compile(r"[0-9a-f]{64}")
# A wheel is a few MiB; more is not one.
LIMIT = 64 << 20


def pinned_file(release: dict, pattern: re.Pattern[str], kind: str,
                limit: int) -> tuple[str, bytes]:
    """The file a release record names, {path|url, sha256}: its name and bytes, the digest
    checked. A `url` is https and fetched here, on the controller."""
    path, url = str(release.get("path") or ""), str(release.get("url") or "")
    digest = str(release.get("sha256") or "")
    if bool(path) == bool(url) or not SHA256.fullmatch(digest):
        raise ValueError("a release is exactly one of path and url, and the sha256, "
                         "64 lowercase hex digits")
    if url and not url.startswith("https://"):
        raise ValueError(f"{url}: not an https address")
    name = os.path.basename(path or urllib.parse.unquote(urllib.parse.urlsplit(url).path))
    if not pattern.fullmatch(name):
        raise ValueError(f"{path or url} names no {kind}")
    if path:
        with open(path, "rb") as fh:
            data = fh.read(limit + 1)
    else:
        with open_url(url, timeout=60) as answer:
            data = answer.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{name} is larger than {limit >> 20} MiB")
    if (found := hashlib.sha256(data).hexdigest()) != digest:
        raise ValueError(f"{name} has sha256 {found}, the release pins {digest}")
    return name, data


def release_wheel(release: dict) -> tuple[str, bytes]:
    """`pinned_file` of a wheel."""
    return pinned_file(release, WHEEL,
                       "wheel (<name>.whl, the installer reads its tags from the file name)",
                       LIMIT)


def lay(name: str, data: bytes, beside: list[dict[str, str]], root: str) -> str:
    """One directory below `root` holding that wheel and the wheels `beside` lists, named by
    all their digests, so a second host of the run finds it."""
    key = hashlib.sha256("|".join(
        [f"{name}:{hashlib.sha256(data).hexdigest()}",
         *(f"{os.path.basename(f['path'])}:{f['checksum']}" for f in beside)]).encode())
    out = os.path.join(root, key.hexdigest()[:32])
    if os.path.isdir(out):
        return out
    os.makedirs(root, mode=0o700, exist_ok=True)
    build = tempfile.mkdtemp(dir=root)
    for found in beside:
        shutil.copyfile(found["path"], os.path.join(build, os.path.basename(found["path"])))
    with open(os.path.join(build, name), "wb") as fh:
        fh.write(data)
    try:
        os.rename(build, out)
    except OSError:  # another host's worker was first
        shutil.rmtree(build)
    return out


class ActionModule(ActionBase):
    """Runs in the controller process, as controller_files: no host and no transport. Writes
    only below the run's own local temporary directory, which controller_files reads."""

    TRANSFERS_FILES = False
    _requires_connection = False
    _VALID_ARGS = frozenset({"release", "beside"})

    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        release, beside = self._task.args.get("release"), self._task.args.get("beside")
        if not (isinstance(release, dict) and isinstance(beside, list)
                and all(isinstance(p, str) for p in beside)):
            return {**result, "failed": True,
                    "msg": "controller_wheels: release is a record, beside a list of paths"}
        role = getattr(self._task, "_role", None)
        roots = [release_root()]
        if role is not None and getattr(role, "_role_path", None):
            roots.append(os.path.join(role._role_path, "files"))
        try:
            found = controller_files([str(p) for p in beside], ["*.whl"], roots)
            if not found:
                raise ValueError(f"no wheel in {', '.join(beside)} (run `make wheels` on "
                                 "the controller)")
            name, data = release_wheel(release)
            out = lay(name, data, found, fetch_root(C.DEFAULT_LOCAL_TMP))
        except (OSError, ValueError) as exc:
            return {**result, "failed": True, "msg": f"controller_wheels: {exc}"}
        return {**result, "changed": False, "dir": out, "wheel": name}
