from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tarfile

from ansible.plugins.action import ActionBase

# npm install and the frontend build on a cold cache.
TIMEOUT = 1800
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")
CHUNK = 1 << 20


def content_digest(path: str) -> str:
    """sha256 over the members' names, modes, types and contents in name order: the archive's
    own bytes carry build times, so two builds of one tree differ there and nowhere here."""
    total = hashlib.sha256()
    with tarfile.open(path, "r:gz") as tar:
        for member in sorted(tar.getmembers(), key=lambda m: m.name):
            total.update(f"{member.name}\0{member.mode:o}\0".encode() + member.type)
            if member.isfile():
                part = hashlib.sha256()
                fh = tar.extractfile(member)
                while fh is not None and (block := fh.read(CHUNK)):
                    part.update(block)
                total.update(part.digest())
            elif member.issym() or member.islnk():
                total.update(member.linkname.encode())
            total.update(b"\n")
    return total.hexdigest()


def build(checkout: str, package: str, base_url: str, dashboard: str) -> dict[str, str]:
    """`make tar` in the checkout with the frontend's build-time values; the tarball it names
    on its last line, its version and its content digest. Raises ValueError on a refusal."""
    if not os.path.isabs(checkout) or not os.path.isdir(checkout):
        raise ValueError(f"{checkout!r} is no directory on the controller")
    env = {**os.environ, "VITE_BASE_URL": base_url, "VITE_GRAFANA_URL_TEMPLATE": dashboard}
    try:
        done = subprocess.run(["make", "tar"], cwd=checkout, env=env, capture_output=True,
                              text=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"make tar in {checkout}: {exc}") from None
    if done.returncode != 0:
        raise ValueError(f"make tar in {checkout} failed ({done.returncode}): "
                         f"{(done.stderr or done.stdout)[-2000:]}")
    lines = done.stdout.strip().splitlines()
    tarball = os.path.realpath(os.path.join(checkout, lines[-1].strip() if lines else ""))
    if not tarball.startswith(os.path.realpath(checkout) + os.sep) or not os.path.isfile(tarball):
        raise ValueError(f"make tar in {checkout} named no tarball inside the checkout")
    name = os.path.basename(tarball)
    prefix, suffix = f"{package}-", ".tar.gz"
    version = name[len(prefix):-len(suffix)] if name.startswith(prefix) and name.endswith(
        suffix) else ""
    if not VERSION.fullmatch(version):
        raise ValueError(f"{name} is not {package}-<version>{suffix}")
    return {"tarball": tarball, "version": version, "digest": content_digest(tarball)}


class ActionModule(ActionBase):
    """Runs in the controller process: the build is the controller's, no host's."""

    TRANSFERS_FILES = False
    _requires_connection = False
    _VALID_ARGS = frozenset({"checkout", "package", "base_url", "dashboard_url_template"})

    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        args = self._task.args
        values = {k: args.get(k, "") for k in self._VALID_ARGS}
        if not all(isinstance(v, str) for v in values.values()) or not values["checkout"] \
                or not values["package"]:
            return {**result, "failed": True, "msg": "seat_manager_build: checkout and package "
                    "are strings, base_url and dashboard_url_template too"}
        if self._task.check_mode:
            return {**result, "skipped": True, "msg": "no build in check mode"}
        try:
            out = build(values["checkout"], values["package"], values["base_url"],
                        values["dashboard_url_template"])
        except (OSError, ValueError, tarfile.TarError) as exc:
            return {**result, "failed": True, "msg": f"seat_manager_build: {exc}"}
        # The build changes the controller's checkout (dist/), never a host.
        return {**result, "changed": False, **out}
