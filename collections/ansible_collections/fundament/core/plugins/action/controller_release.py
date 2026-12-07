from __future__ import annotations

import os
import re

from ansible import constants as C
from ansible.plugins.action import ActionBase
from ansible_collections.fundament.core.plugins.action.controller_files import fetch_root
from ansible_collections.fundament.core.plugins.action.controller_wheels import lay, pinned_file

ARCHIVE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.tar\.gz")
# A release of several programs is tens of MiB; more is not one.
LIMIT = 256 << 20


class ActionModule(ActionBase):
    """Runs in the controller process, as controller_wheels: no host and no transport. Writes
    only below the run's own local temporary directory."""

    TRANSFERS_FILES = False
    _requires_connection = False
    _VALID_ARGS = frozenset({"release"})

    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        release = self._task.args.get("release")
        if not isinstance(release, dict):
            return {**result, "failed": True, "msg": "controller_release: release is a record"}
        try:
            name, data = pinned_file(release, ARCHIVE, "archive (<name>.tar.gz)", LIMIT)
            out = lay(name, data, [], fetch_root(C.DEFAULT_LOCAL_TMP))
        except (OSError, ValueError) as exc:
            return {**result, "failed": True, "msg": f"controller_release: {exc}"}
        return {**result, "changed": False, "path": os.path.join(out, name)}
