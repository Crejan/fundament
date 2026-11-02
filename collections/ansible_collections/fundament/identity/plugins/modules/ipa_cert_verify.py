from __future__ import annotations

DOCUMENTATION = r"""
module: ipa_cert_verify
author: fundament
short_description: Check a freshly issued user certificate before it is stored
description:
  - IPA barely validates a profile at import, so the first certificate is the proof that the
    derived profile is right - its extended key usage is the profile's and nothing else, its
    subject carries the CA's organisation (the inherited subject base), and its AIA names an
    OCSP responder, which is what a relying party checks revocation against.
  - A certificate that fails is a task failure. One that cannot be read says so in C(checked),
    which must not fail the run.
options:
  path:
    description: The certificate, PEM.
    required: true
    type: path
  eku:
    description: The OIDs the certificate must carry alone, comma separated.
    required: true
    type: str
"""

RETURN = r"""
checked:
  description: Whether the check could run.
  type: bool
  returned: always
results:
  description: One line per check.
  type: list
  elements: str
  returned: always
"""

import re  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

# How openssl spells the usages it knows; any other it prints as the OID itself.
NAMES = {"1.3.6.1.5.5.7.3.1": "TLS Web Server Authentication",
         "1.3.6.1.5.5.7.3.2": "TLS Web Client Authentication"}


def organisation(line):
    found = re.search(r"(?:^|[,/]\s*)O\s*=\s*([^,/]+)", line)
    return found.group(1).strip() if found else None


def main():
    module = AnsibleModule(
        argument_spec={"path": {"type": "path", "required": True},
                       "eku": {"type": "str", "required": True}},
        supports_check_mode=True,
    )
    rc, out, err = module.run_command([
        "openssl", "x509", "-in", module.params["path"], "-noout", "-subject", "-issuer",
        "-ext", "extendedKeyUsage,authorityInfoAccess"])
    if rc != 0:
        module.exit_json(changed=False, checked=False, results=[f"cannot verify: {err.strip()}"])
    lines = out.splitlines()
    subject = next((x for x in lines if x.startswith("subject")), "")
    issuer = next((x for x in lines if x.startswith("issuer")), "")
    at = next((n for n, x in enumerate(lines) if "Extended Key Usage" in x), None)
    usages = sorted(u.strip() for u in lines[at + 1].split(",")) if at is not None else None
    want = sorted(NAMES.get(o.strip(), o.strip()) for o in module.params["eku"].split(","))
    failures, results = [], []
    if usages != want:
        failures.append(f"extended key usage is {usages}, expected {want} alone")
    else:
        results.append(f"extended key usage {want}")
    org, ca = organisation(subject), organisation(issuer)
    if not org:
        failures.append("subject carries no organisation (no subject base)")
    elif org != ca:
        failures.append(f"subject organisation {org} does not match the CA's {ca}")
    else:
        results.append(f"subject base O={org}")
    if "OCSP - URI:" not in out:
        failures.append("no OCSP responder in the AIA: revocation would not work")
    else:
        results.append("OCSP responder present")
    if failures:
        module.fail_json(msg="; ".join(failures), checked=True, results=results)
    module.exit_json(changed=False, checked=True, results=results)


if __name__ == "__main__":
    main()
