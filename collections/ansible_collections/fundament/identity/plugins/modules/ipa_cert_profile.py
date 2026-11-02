from __future__ import annotations

DOCUMENTATION = r"""
module: ipa_cert_profile
author: fundament
short_description: Derive a user certificate profile from the CA's service profile
description:
  - C(derive) rewrites exactly four keys of an exported profile (profileId, desc, name and the
    extended key usage OID list) and passes every other byte through, including the C($$)
    FreeIPA writes for Dogtag's own substitutions. Each key must occur exactly once or nothing
    is written. C(name) is the label the CA's own UI shows.
  - C(check) compares those four keys in a registered profile. A file it cannot read counts as
    a difference, so the role rebuilds.
options:
  mode:
    description: What to do.
    required: true
    type: str
    choices: [derive, check]
  source:
    description: The exported profile.
    required: true
    type: path
  dest:
    description: Where C(derive) writes, mode 0600.
    type: path
  profile_id:
    description: The profile's id.
    required: true
    type: str
  description:
    description: The profile's description.
    required: true
    type: str
  display_name:
    description: The label the CA's UI shows.
    required: true
    type: str
  eku:
    description: The extended key usage OID list.
    required: true
    type: str
"""

RETURN = r"""
match:
  description: In C(check), whether all four keys match.
  type: bool
  returned: always
lines:
  description: What was compared or rewritten.
  type: list
  elements: str
  returned: always
"""

import os  # noqa: E402
import tempfile  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

EKU_SUFFIX = ".exKeyUsageOIDs"


def key_of(line):
    """The key of a `key=value` line, or None for anything else."""
    return line.split("=", 1)[0].strip() if "=" in line else None


def locate(lines, wanted):
    """Line index per derived key. `name` is the bare key, never a `policyset...name`."""
    where = {}
    for key in wanted:
        hits = [at for at, line in enumerate(lines)
                if ((key_of(line) or "").endswith(EKU_SUFFIX) if key == "eku"
                    else key_of(line) == key)]
        if len(hits) != 1:
            what = "extended key usage" if key == "eku" else key
            raise ValueError(f"expected exactly one {what} line, found {len(hits)}")
        where[key] = hits[0]
    return where


def main():
    module = AnsibleModule(
        argument_spec={
            "mode": {"type": "str", "required": True, "choices": ["derive", "check"]},
            "source": {"type": "path", "required": True},
            "dest": {"type": "path"},
            "profile_id": {"type": "str", "required": True},
            "description": {"type": "str", "required": True},
            "display_name": {"type": "str", "required": True},
            "eku": {"type": "str", "required": True},
        },
        required_if=[("mode", "derive", ["dest"])],
        supports_check_mode=True,
    )
    p = module.params
    wanted = {"profileId": p["profile_id"], "desc": p["description"],
              "name": p["display_name"], "eku": p["eku"]}
    try:
        # newline="": text mode would turn every CRLF into LF, and "every other byte unchanged"
        # is the promise.
        with open(p["source"], encoding="utf-8", newline="") as handle:
            lines = handle.read().splitlines(keepends=True)
        where = locate(lines, wanted)
    except (OSError, ValueError) as unreadable:
        if p["mode"] == "check":
            module.exit_json(changed=False, match=False, lines=[str(unreadable)])
        module.fail_json(msg=str(unreadable))

    if p["mode"] == "check":
        report, match = [], True
        for key, at in where.items():
            found = lines[at].split("=", 1)[1].strip()
            report.append(f"{'ok  ' if found == wanted[key] else 'DIFF'} {key}={found}")
            match = match and found == wanted[key]
        module.exit_json(changed=False, match=match, lines=report)

    report = []
    for key, at in where.items():
        line = lines[at]
        ending = line[len(line.rstrip("\r\n")):]
        lines[at] = f"{line.split('=', 1)[0]}={wanted[key]}{ending}"
        report.append(lines[at].rstrip())
    if not module.check_mode:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p["dest"]))
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as out:
            out.write("".join(lines))
        os.chmod(tmp, 0o600)
        os.replace(tmp, p["dest"])
    module.exit_json(changed=True, match=False, lines=report)


if __name__ == "__main__":
    main()
