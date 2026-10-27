from __future__ import annotations

DOCUMENTATION = r"""
module: secret_file
author: fundament
short_description: Deliver a secret from the site's store as a file
description:
  - The action reads the ref on the controller, in memory, and compares checksums with the
    target first; the bytes travel only when the file is absent or C(on_differ=replace).
  - Needs pipelining. Without it ansible writes the module, and with it the bytes, to a
    temporary file; core's copy and template write a controller temporary file in any case.
    The action refuses rather than leave the secret on a disk.
  - Always no_log; diff is never shown.
options:
  ref:
    description: The ref; its slot's kind decides the bytes (a blob as is).
    required: true
    type: str
  dest:
    description: The file on the target.
    required: true
    type: path
  owner:
    description: The file's owner.
    type: str
  group:
    description: The file's group.
    type: str
  mode:
    description: The file's mode.
    type: raw
    default: "0400"
  on_differ:
    description: A present file with other content fails (the pool-key rule) or is replaced.
    type: str
    choices: [fail, replace]
    default: fail
"""

EXAMPLES = r"""
- name: Install the pool key
  fundament.core.secret_file:
    ref: host/{{ inventory_hostname }}/pool-key
    dest: /etc/fundament/pool.key
    mode: "0400"
"""

RETURN = r"""
dest:
  description: The file written or checked.
  type: str
  returned: always
"""

import base64  # noqa: E402
import hashlib  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

# What the action sends the module; only it carries the bytes, and only on the second call.
MODULE_ARGS = dict(
    dest=dict(type="path", required=True),
    checksum=dict(type="str", required=True),
    content=dict(type="str", no_log=True),
    owner=dict(type="str"),
    group=dict(type="str"),
    mode=dict(type="raw"),
    on_differ=dict(type="str", choices=["fail", "replace"], default="fail"),
)


def current_checksum(dest: str) -> str | None:
    try:
        with open(dest, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except FileNotFoundError:
        return None


def write_atomic(dest: str, data: bytes) -> None:
    """A private temporary file beside dest, renamed over it; never world-readable.

    The name is unique (a killed run cannot block the next) and carries the product's
    `.fundament-` prefix, which the host library's leftover sweep looks for.
    """
    fd, tmp = tempfile.mkstemp(prefix=f".fundament-{os.path.basename(dest)}.",
                               dir=os.path.dirname(dest) or ".")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def run(module) -> dict:
    p = module.params
    have = current_checksum(p["dest"])
    file_args = module.load_file_common_arguments(
        {"path": p["dest"], "owner": p["owner"], "group": p["group"], "mode": p["mode"]})
    if p["content"] is None:
        if have == p["checksum"]:
            changed = module.set_fs_attributes_if_different(file_args, False)
            return {"changed": changed, "dest": p["dest"], "needs_content": False}
        return {"changed": False, "dest": p["dest"], "needs_content": True,
                "differs": have is not None}
    if have is not None and have != p["checksum"] and p["on_differ"] == "fail":
        module.fail_json(msg=f"{p['dest']}: present with other content; on_differ=fail")
    data = base64.b64decode(p["content"])
    if hashlib.sha256(data).hexdigest() != p["checksum"]:
        module.fail_json(msg=f"{p['dest']}: content does not match its checksum")
    if not module.check_mode:
        write_atomic(p["dest"], data)
        module.set_fs_attributes_if_different(file_args, False)
    return {"changed": True, "dest": p["dest"], "needs_content": False}


def main() -> None:
    module = AnsibleModule(argument_spec=MODULE_ARGS, supports_check_mode=True)
    module.exit_json(**run(module))


if __name__ == "__main__":
    main()
