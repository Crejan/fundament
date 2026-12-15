"""A role that installs a certificate on a host lists it for the expiry collector."""

import pathlib
import re

COLLECTIONS = (pathlib.Path(__file__).resolve().parents[2]
               / "collections/ansible_collections/fundament")

# What puts a certificate on a host: a signing on the controller, a key module's certificate,
# the kit's receiver, the issuer's file under a mount.
INSTALLS = re.compile(r"site_ca_sign|x509_certificate|fundament-cert-receive|acme_cert_file")

# Roles whose certificates a host-side collector cannot read.
ELSEWHERE = {
    "freeipa_server": "the directory's access exporter reads what its entries hold",
    "ipa_cert": "the directory's access exporter reads what its entries hold",
    "opnsense_converge": "the appliance runs no collector",
}


def test_installed_certificates_are_watched():
    unlisted = []
    for tasks in sorted(COLLECTIONS.glob("*/roles/*/tasks")):
        role = tasks.parent.name
        text = "".join(f.read_text() for f in sorted(tasks.glob("*.yml")))
        if INSTALLS.search(text) and role not in ELSEWHERE \
                and "/etc/fundament/certs.d/" not in text:
            unlisted.append(role)
    assert unlisted == []
