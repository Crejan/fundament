from __future__ import annotations

DOCUMENTATION = r"""
module: apt_lists
author: fundament
short_description: Refresh the host's apt package lists where they are old
description:
  - Runs C(apt-get update --error-on=any) where the host holds no list at all or its last
    successful refresh is older than O(max_age). That time is apt's
    C(periodic/update-success-stamp), which M(ansible.builtin.apt) judges C(cache_valid_time) by
    too; this module writes it after a refresh that succeeded. The lists directory would not do,
    since a refresh that fails for one source still renews it and the next ask would pass.
  - Not M(ansible.builtin.apt) itself. It installs python3-apt where that is missing, and this
    refresh also runs in a check run, which installs nothing. And a source that cannot be reached
    has to fail here by name, which plain C(apt-get update) does not do.
  - Changed where a list differs afterwards. Check mode says whether it would refresh and asks no
    source; the role C(fundament.linux.package_lists) runs it with C(check_mode false).
options:
  max_age:
    description: Lists refreshed within this many seconds are left alone.
    type: int
    default: 3600
  tolerate:
    description:
      - Source URI prefixes whose failure alone does not fail the refresh; it is a warning.
      - The default is Proxmox's enterprise archive, which refuses a node without a subscription.
        A fresh node has it enabled, and C(fundament.virt.proxmox), which disables it, runs later.
    type: list
    elements: str
    default: ["https://enterprise.proxmox.com/"]
"""

EXAMPLES = r"""
- name: "example: lists no older than an hour"
  fundament.linux.apt_lists:
"""

RETURN = r"""
refreshed:
  description: Whether the sources were asked (or, in check mode, would be).
  type: bool
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
import os  # noqa: E402
import shlex  # noqa: E402
import time  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

# apt's summary line beside the failures it names one by one.
SUMMARY = "E: Some index files failed to download."


def directories(module: AnsibleModule) -> tuple[str, str]:
    """apt's lists and state directories, as its own configuration says them."""
    _, out, _ = module.run_command(
        [module.get_bin_path("apt-config", required=True), "shell",
         "lists", "Dir::State::Lists/d", "state", "Dir::State/d"], check_rc=True)
    said = dict(word.split("=", 1) for word in shlex.split(out))
    return said["lists"], said["state"]


def held(lists: str) -> dict[str, tuple[int, int]]:
    """The list files, by time and size: apt stamps each with the archive's time."""
    if not os.path.isdir(lists):
        return {}
    with os.scandir(lists) as entries:
        return {e.name: (e.stat().st_mtime_ns, e.stat().st_size)
                for e in entries if e.is_file() and e.name != "lock"}


def old(stamp: str, files: dict, max_age: int) -> bool:
    # An image may ship a stamp and no list: no list at all is old at any age.
    if not any(name.endswith("Release") for name in files) or not os.path.exists(stamp):
        return True
    return time.time() - os.stat(stamp).st_mtime > max_age


def only_tolerated(out: str, err: str, prefixes: list[str]) -> bool:
    errors = [line for line in err.splitlines()
              if line.startswith("E: ") and not line.startswith(SUMMARY)]
    # "Err:<n> <uri> <suite> ..." for every source that failed.
    failed = [line.split()[1] for line in out.splitlines() if line.startswith("Err:")]
    return (bool(errors)
            and all(any(prefix in line for prefix in prefixes) for line in errors)
            and all(uri.startswith(tuple(prefixes)) for uri in failed))


def main() -> None:
    module = AnsibleModule(
        argument_spec={
            "max_age": {"type": "int", "default": 3600},
            "tolerate": {"type": "list", "elements": "str",
                         "default": ["https://enterprise.proxmox.com/"]},
        },
        supports_check_mode=True,
    )
    lists, state = directories(module)
    stamp = os.path.join(state, "periodic", "update-success-stamp")
    before = held(lists)
    if not old(stamp, before, module.params["max_age"]):
        module.exit_json(changed=False, refreshed=False)
    if module.check_mode:
        module.exit_json(changed=True, refreshed=True)
    rc, out, err = module.run_command(
        [module.get_bin_path("apt-get", required=True), "update", "--error-on=any"],
        environ_update={"LC_ALL": "C"})
    if rc:
        if not only_tolerated(out, err, module.params["tolerate"]):
            said = [line for line in err.splitlines() if line.startswith("E: ")]
            module.fail_json(msg="the package lists were not refreshed: "
                                 + (" ".join(said) or err.strip() or f"apt-get exit {rc}"),
                             rc=rc, stdout=out, stderr=err)
        module.warn("a source that is tolerated refused the refresh: "
                    + " ".join(line for line in err.splitlines() if line.startswith("E: ")))
    os.makedirs(os.path.dirname(stamp), exist_ok=True)
    with open(stamp, "a", encoding="ascii"):
        os.utime(stamp)
    module.exit_json(changed=held(lists) != before, refreshed=True)


if __name__ == "__main__":
    main()
