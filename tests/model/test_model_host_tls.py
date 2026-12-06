"""host-tls: a host's TLS certificate from the site's authority, turned on by class."""

from __future__ import annotations

import configparser
from pathlib import Path

import yaml
from cryptography import x509

from fundament_model.bindings import bind_host_tls
from fundament_model.profile_table import bound_values, role_list
from fundament_model.query import fqdn

HOST_TLS = "fundament.linux.host_tls"
NFS_TLS = "fundament.storage.nfs_tls"
ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "collections" / "ansible_collections"
# The second site's ends of its mtls shares: the server, and a host of the mounting class.
ENDS = ("store", "desk1")


def tls_host(copy):
    copy.replace("hosts/quorum.yml", "classes: [managed]", "classes: [tls-host]")
    return copy.load()


def test_a_tls_host_gets_its_dns_name(copy_two):
    site = tls_host(copy_two)
    assert HOST_TLS in [e.role for e in role_list(site, "quorum")]
    bound = bind_host_tls(site, "quorum")
    assert bound["host_tls_names"][0] == fqdn(site, "quorum") is not None
    assert bound["host_tls_reload"] == []


def _role_dir(role: str) -> Path:
    namespace, collection, name = role.split(".")
    return ROLES / namespace / collection / "roles" / name


def _written(role: str, dest: str, site, host: str, **variables) -> str:
    """What the role's task for `dest` writes on a host that runs the role, through Ansible's
    own templar, given the host's bound inputs and what earlier tasks registered."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template
    from collection_loader import init_collections

    assert role in [e.role for e in role_list(site, host)], host
    init_collections()
    loader = DataLoader()
    folder = _role_dir(role)
    tasks = [t for b in loader.load_from_file(str(folder / "tasks" / "main.yml"),
                                              trusted_as_template=True)
             for t in b.get("block", [b])]
    [(task, args)] = [(t, t[m]) for t in tasks for m in ("ansible.builtin.copy",
                      "ansible.builtin.template") if t.get(m, {}).get("dest") == dest]
    values, problems = bound_values(site, host)
    assert problems == []
    prefix = f"{role}."
    variables |= {k.removeprefix(prefix): p.value for k, p in values.items()
                         if k.startswith(prefix)}
    templar = Templar(loader=loader, variables=variables)
    variables |= {k: templar.template(v) for k, v in task.get("vars", {}).items()}
    source = args.get("content") or trust_as_template(
        (folder / "templates" / args["src"]).read_text())
    return Templar(loader=loader, variables=variables).template(source)


def _certs(pem: str) -> list[x509.Certificate]:
    return x509.load_pem_x509_certificates(pem.encode())


def _root_file() -> str:
    """The file an approval service verifies its peers by: the one host_tls writes."""
    path = _role_dir("fundament.workstation.player") / "vars" / "main.yml"
    return yaml.safe_load(path.read_text())["player_tls_root"]


def test_the_root_file_is_the_sites_root_alone(second):
    """What a host's listeners are verified by is the site's root and no other: a root has no
    name scope, so a further one in the file could sign for this site's names."""
    own = second.site_ca_cert
    for host in ENDS:
        written = _written(HOST_TLS, _root_file(), second, host, host_tls_signed={"ca": own})
        assert _certs(written) == _certs(own)


def test_tlshd_verifies_both_its_ends_by_that_root_file(second):
    """A server and a client of an xprtsec share: the trust store both sections of tlshd name
    is the file held to the site's root above."""
    for host in ENDS:
        conf = configparser.ConfigParser()
        conf.read_string(_written(NFS_TLS, "{{ nfs_tls_config }}", second, host,
                                  nfs_tls_config="/etc/tlshd.conf"))
        assert {conf[f"authenticate.{end}"]["x509.truststore"]
                for end in ("client", "server")} == {_root_file()}


def test_tlshd_reads_the_crl_the_role_writes_in_its_server_section(second):
    for host in ENDS:
        conf = configparser.ConfigParser()
        conf.read_string(_written(NFS_TLS, "{{ nfs_tls_config }}", second, host,
                                  nfs_tls_config="/etc/tlshd.conf"))
        assert conf["authenticate.server"]["x509.crl"] == "/etc/fundament/tls/crl.pem"
        assert "x509.crl" not in conf["authenticate.client"]
