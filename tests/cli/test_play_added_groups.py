"""The playbooks that fill a group at run time and target it in a later play, run through
`fundament play` and the real ansible-playbook with the runner's configuration.

What stands in: the hosted directory (its action plugin, in the release's copy), the online
signer's host (its play runs on this machine, its program is a script), a memory store, and a
child that opens that store before it starts Ansible."""

from __future__ import annotations

import json
import os
import pickle
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fixture_release import can_unix_socket, fixture_release
from secret_fakes import build_store, derived, home_at
from test_person_cli import Pki

from fundament_cli import person
from fundament_cli.converge import play as play_module
from fundament_cli.converge import release
from fundament_model import load_site
from fundament_model.vpn import certificate_segments, segment_groups, vpn_identity
from fundament_secrets import decode
from fundament_secrets.generators import SshKey, generator
from fundament_secrets.provider import AGENT_SESSION

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
PLAYBOOKS = ROOT / "collections" / "ansible_collections" / "fundament"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}

# The child of the run: the runner's playbook and flags, over the test's store.
CHILD = textwrap.dedent('''
    import pickle, sys
    from pathlib import Path
    tests, top = sys.argv[1], Path(sys.argv[2])
    sys.path.insert(0, tests)
    import fundament_secrets, fundament_secrets.provider
    from secret_fakes import build_store, derived
    slots, values = pickle.loads((top / "store.pickle").read_bytes())
    store = build_store(top / "store-child", slots=tuple(derived(*s) for s in slots),
                        entities={"host": None, "service": None, "account": None,
                                  "person": None})
    for (ref, kind, _), data in zip(slots, values):
        store.put(ref, data, kind)
    fundament_secrets.open_store = lambda d, public_root=None, **kw: store
    fundament_secrets.provider._passwd_home = lambda: str(top)
    from ansible.cli.playbook import main
    main(["ansible-playbook", *sys.argv[3:]])
''')

DIRECTORY = textwrap.dedent('''
    from pathlib import Path

    from ansible.plugins.action import ActionBase


    class ActionModule(ActionBase):
        def run(self, tmp=None, task_vars=None):
            result = super().run(tmp, task_vars)
            action, person = self._task.args["action"], self._task.args["person"]
            with open({asked!r}, "a") as handle:
                handle.write(f"{{action}} {{person}}\\n")
            answer = {{"member_of": {groups!r}}} if action == "vpn_groups" else {{"steps": []}}
            return {{**result, **answer, "changed": False}}
''')


@pytest.fixture
def run(monkeypatch, capfd):
    """`run(fixture, playbook, *args)`: the play of a site made from the fixture, its exit code,
    what it printed, the persons the hosted directory was asked about. `held` are further slots
    of the store; `real_directory` leaves the release's own action of the hosted directory;
    `verb(site)` runs a verb that starts plays of its own, in place of `playbook`."""
    top = None
    for base in (None, "/tmp/claude"):
        if base is not None and not os.path.isdir(base):
            continue
        candidate = Path(os.path.realpath(tempfile.mkdtemp(prefix="g", dir=base)))
        # The run's socket directory under this home must fit sun_path (103 bytes).
        if len(str(candidate)) <= 29 and can_unix_socket(candidate):
            top = candidate
            break
        shutil.rmtree(candidate, ignore_errors=True)
    if top is None:
        pytest.skip("no short directory takes a unix socket (can_unix_socket); run "
                    "unsandboxed: make test")
    home_at(monkeypatch, top)
    # These are the operator's plays; the store, the site and the directory here are the test's.
    monkeypatch.delenv(AGENT_SESSION, raising=False)
    monkeypatch.setattr(release, "product_checkout", lambda: None)
    root = fixture_release(top)
    # A play is refused at load over a module it names, run or not.
    for vendored in ("ansible/posix", "community/general", "freeipa/ansible_freeipa"):
        shutil.copytree(ROOT / "collections" / "ansible_collections" / vendored,
                        root / "ansible_collections" / vendored, dirs_exist_ok=True)
    monkeypatch.setattr(release, "collection_root", lambda: root)
    asked = top / "asked"
    (top / "child.py").write_text(CHILD)
    argv = play_module.playbook_argv
    monkeypatch.setattr(play_module, "playbook_argv", lambda run_dir, playbook, **flags: [
        sys.executable, "-I", str(top / "child.py"), str(ROOT / "tests"), str(top),
        *argv(run_dir, playbook, **flags)[5:]])

    def go(fixture: str, playbook: str, *args: str, edit=None, held=(), real_directory=False,
           verb=None):
        site = top / fixture
        shutil.copytree(SITES / fixture, site)
        slots = [(ref, kind, "stop") for ref, kind, _ in held]
        values = [data for _, _, data in held]
        for ref, name in (("site/ca/vpn", "x509-ca"), ("site/ca/x509", "x509-ca")):
            data = generator(name).generate()[0]
            half = site / "public" / f"{ref}.pub"
            half.parent.mkdir(parents=True, exist_ok=True)
            half.write_text(decode("record", data)["certificate"])
            slots.append((ref, "record", "stop"))
            values.append(data)
        # The fixtures' host key halves are placeholders; the runner pins what it reads.
        for half in sorted(site.glob("public/host/*/ssh-host-key.pub")):
            half.write_bytes(SshKey().generate({})[1].public_half + b"\n")
        private, public = SshKey().generate({})
        (site / "public" / "site" / "automation-key.pub").write_bytes(public.public_half + b"\n")
        slots.append(("site/automation-key", "blob", "stop"))
        values.append(private)
        if edit:
            edit(site, root)
        for command in (["init", "-q", "--template=", "-b", "main"], ["add", "-A"],
                        ["commit", "-qm", "site"]):
            subprocess.run(["git", *command], cwd=site, env={**os.environ, **GIT_ENV},
                           capture_output=True, check=True)
        (top / "store.pickle").write_bytes(pickle.dumps((slots, values)))
        store = build_store(top / "store-view", slots=tuple(derived(*s) for s in slots),
                            entities={"host": None, "service": None, "account": None,
                                      "person": None})
        for (ref, kind, _), data in zip(slots, values, strict=True):
            store.put(ref, data, kind)
        monkeypatch.setattr("fundament_secrets.open_store",
                            lambda d, public_root=None, **kw: store)
        model = load_site(site)
        settings = top / ".config" / "fundament" / "secrets" / "converge"
        settings.mkdir(parents=True, exist_ok=True)
        (settings / f"{model.info.name}.{model.info.base_domain}.toml").write_text(
            "agent_key_lifetime = 600\n")
        (settings / f"{model.info.name}.{model.info.base_domain}.toml").chmod(0o600)
        groups = sorted({g for s in certificate_segments(model)
                         for g in segment_groups(model, s)})
        if not real_directory:
            (root / "ansible_collections" / "fundament" / "identity" / "plugins" / "action"
             / "workspace_person.py").write_text(
                DIRECTORY.format(asked=str(asked), groups=groups))
        code = verb(site) if verb else \
            play_module.main(["--site", str(site), playbook, *args])
        said = capfd.readouterr()
        out = said.out + said.err
        if "Local RPC server did not start" in out:
            pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under "
                        "/tmp/claude, where it allows a socket, lets it")
        return code, out, asked.read_text().split("\n")[:-1] if asked.is_file() else []

    go.top = top
    yield go
    shutil.rmtree(top, ignore_errors=True)


def without_signer(site: Path, root: Path) -> None:
    services = yaml.safe_load((site / "services.yml").read_text())
    for name in [n for n, s in services.items() if s.get("type") == "ca"]:
        del services[name]
    (site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))


def with_pool(site: Path, root: Path) -> None:
    """The hosted site with a pool its engineers take certificates for, terminated on a Linux
    host of its own: the fixture has no VPN."""
    for name, text in (
            ("segments.yml", "uplink:\n  role: public\n  prefix: 203.0.113.0/29\n  gateway: 1\n"
                             "roam:\n  members: engineers\n  role: vpn\n"
                             "  prefix: 192.0.2.128/27\n  gateway: 1\n"),
            ("services.yml", "ike:\n  type: ikev2\n  provided_by: {host: gw}\n"
                             "  segments: [uplink]\n"),
            ("hosts/gw.yml", "kind: machine\nos: debian-12\nclasses: [managed, cloud-hub]\n"
                             "interfaces:\n"
                             '  - {name: eth0, type: ethernet, mac: "02:00:00:00:0b:01"}\n'
                             "  - {name: ipsec0, type: ipsec}\n"
                             "names:\n  - {name: remote-gw, at: uplink, public: true}\n"),
            ("attachments/roam.yml", "1: {owner: gw, interface: ipsec0, static: true}\n"),
            ("attachments/uplink.yml", "3: {owner: gw, interface: eth0, static: true}\n")):
        with open(site / name, "a") as handle:
            handle.write(text)


def request(top: Path, login: str) -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    path = top / "person.csr"
    path.write_bytes(x509.CertificateSigningRequestBuilder().subject_name(x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, login)])).sign(key, hashes.SHA256())
        .public_bytes(serialization.Encoding.PEM))
    return str(path)


@pytest.mark.parametrize(("fixture", "person", "edit", "asks"), [
    ("example-two", "carol", without_signer, []),
    ("example-hosted", "ann", with_pool, ["vpn_groups ann"]),
], ids=["persons.yml", "hosted"])
def test_a_play_with_a_rightly_empty_added_group_ends_zero_after_its_work_vpn_client_cert(
        run, fixture, person, edit, asks):
    dest = run.top / "person.pem"
    code, out, asked = run(fixture, "network.vpn_client_cert", "-e", f"person={person}",
                           "-e", f"csr={request(run.top, person)}", "-e", f"dest={dest}",
                           edit=edit)
    assert code == 0, out
    assert asked == asks and x509.load_pem_x509_certificate(dest.read_bytes())


@pytest.mark.parametrize(("fixture", "playbook", "args", "asks"), [
    ("example-hosted", "network.vpn_groups", ["-e", "person=ann"], ["vpn_groups ann"]),
    # No window to open, no home to make.
    ("example-hosted", "identity.onboard", ["-e", "person=ann"], ["onboard ann"]),
    ("example-two", "storage.make_homes", [], []),
    ("example-hosted", "storage.make_homes", [], []),
    ("example-home", "storage.nfs_crl", [], []),
    # No signer: nothing was issued and nothing is to be listed.
    ("example-hosted", "network.vpn_list", [], []),
], ids=lambda v: v if isinstance(v, str) else "")
def test_a_play_with_a_rightly_empty_added_group_ends_zero_after_its_work(
        run, fixture, playbook, args, asks):
    code, out, asked = run(fixture, playbook, *args)
    assert code == 0, out
    assert asked == asks, out
    assert "skipping: no hosts matched" in out
    assert "State that there is none" not in out


# The signer's journal: one certificate of a person, and nothing left to revoke.
SIGNER = textwrap.dedent('''\
    #!/bin/sh
    case "$1" in
      --issued) echo '{"certificates": [{"serial": "7", "login": "carol", "names": []}]}' ;;
      *) echo 'revoked 7' ;;
    esac
''')


def signer_here(site: Path, root: Path) -> None:
    """The ca service's host is this machine; no host takes persons over IKEv2 that the
    revocation could be taken to."""
    program = root.parent / "fundament-ca-revoke"
    program.write_text(SIGNER)
    program.chmod(0o755)
    for name in ("identity/playbooks/ca_revoke.yml", "network/playbooks/vpn_list.yml"):
        path = root / "ansible_collections" / "fundament" / name
        text = path.read_text()
        text = text.replace("/usr/local/sbin/fundament-ca-revoke", str(program))
        text = text.replace("  hosts: type_ca\n", "  hosts: type_ca\n  connection: local\n")
        text = text.replace("lookup('fundament.identity.model', 'vpn_appliances')", "[]")
        path.write_text(text)


@pytest.mark.parametrize(("playbook", "args"), [
    ("network.vpn_list", []),
    ("identity.ca_revoke", ["-e", "person=carol"]),
])
def test_a_play_with_a_rightly_empty_added_group_ends_zero_after_its_work_at_the_signer(
        run, playbook, args):
    code, out, _ = run("example-two", playbook, *args, edit=signer_here)
    assert code == 0, out
    assert "skipping: no hosts matched" in out


def test_a_pattern_that_names_no_group_still_stops_the_run(run):
    def misspelt(site: Path, root: Path) -> None:
        path = root / "ansible_collections" / "fundament" / "storage" / "playbooks"
        book = path / "make_homes.yml"
        book.write_text(book.read_text().replace("  hosts: homes_pool\n",
                                                 "  hosts: homes_pol\n"))

    code, out, _ = run("example-two", "storage.make_homes", edit=misspelt)
    assert code != 0 and "Could not match supplied host pattern" in out and "homes_pol" in out


def cloud_start(site: Path) -> None:
    """The hosted site as one that starts in the cloud: the controller sits in the pool the
    responder of a cloud VM ends, and that VM is the online signer too."""
    for name, old, new in (
            ("site.yml", "providers:\n", "providers:\n"
             "  nimbus: {type: cloud, driver: verda, accounts: {lookup: {purpose: service}}, "
             "image_prefix: _nb_}\n"
             "  dns-host: {type: public-dns, zone: example.org, driver: rfc2136}\n"),
            ("site.yml", "controller: {segment: office}", "controller: {segment: roam}"),
            ("policy.yml", "admin-sources: {segments: [office]}",
             "admin-sources: {segments: [office, roam]}")):
        text = (site / name).read_text()
        assert old in text, f"{old!r} not in {name}"
        (site / name).write_text(text.replace(old, new))
    for name, text in (
            ("segments.yml", "roam:\n  members: engineers\n  role: vpn\n"
                             "  prefix: 192.0.2.128/27\n  gateway: 1\n"),
            ("services.yml", "ike:\n  type: ikev2\n  provided_by: {host: gw}\n  segments: []\n"
                             "signer:\n  type: ca\n  provided_by: {host: gw}\n"
                             "  segments: [roam]\n"),
            ("hosts/gw.yml", "kind: cloud_vm\nos: debian-12\nclasses: [managed, cloud-hub]\n"
                             "placement: {provider: nimbus, account: lookup, "
                             "instance_type: small-2, location: eu-1,\n"
                             "            image: {template: debian}, os_volume: {size: 20}}\n"
                             "interfaces:\n  - {name: eth0, type: ethernet}\n"
                             "  - {name: ipsec0, type: ipsec}\n"
                             "names:\n  - {name: remote-gw, public: true}\n"),
            ("cloud.yml", "templates:\n  - {provider: nimbus, families: [debian], "
                          "name: _nb_ debian 12, version: '12', region: eu-1}\n"),
            ("attachments/roam.yml", "1: {owner: gw, interface: ipsec0, static: true}\n")):
        with open(site / name, "a") as handle:
            handle.write(text)


@pytest.mark.parametrize("known", [True, False], ids=["key-known", "no-key"])
def test_the_first_vpn_certificate_takes_at_for_a_gateway_whose_key_is_known(
        run, monkeypatch, capfd, known):
    """A hosted directory, whose question connects to no host, and `--at` for the gateway
    before its public name answers: signed where the controller holds a key of it; else
    refused with that reason, and nobody is asked, since a play makes no first contact."""
    pki = Pki()
    csr = request(run.top, "ann")
    der = x509.load_pem_x509_csr(Path(csr).read_bytes()).public_bytes(serialization.Encoding.DER)

    def edit(site: Path, root: Path) -> None:
        cloud_start(site)
        (site / "public" / "site" / "ca" / "vpn.pub").write_bytes(pki.root_pem)
        if known:
            half = site / "public" / "host" / "gw" / "ssh-host-key.pub"
            half.parent.mkdir(parents=True)
            half.write_bytes(SshKey().generate({})[1].public_half + b"\n")
        model = load_site(site)
        names = vpn_identity(model, "ann", sorted(
            {g for s in certificate_segments(model) for g in segment_groups(model, s)})).names
        program = root.parent / "fundament-ca-sign"
        answer = json.dumps({"chain": pki.sign("ann", der, list(names))})
        # Reads the request first: a signer that exits unread leaves the module writing to a
        # closed pipe.
        program.write_text(f"#!/bin/sh\ncat >/dev/null\ncat <<'END'\n{answer}\nEND\n")
        program.chmod(0o755)
        play = root / "ansible_collections/fundament/network/playbooks/vpn_sign.yml"
        play.write_text(play.read_text()
                        .replace("/usr/local/sbin/fundament-ca-sign", str(program))
                        .replace("  hosts: type_ca\n", "  hosts: type_ca\n  connection: local\n"))

    code, out, asked = run(
        "example-hosted", "person vpn-cert", edit=edit,
        verb=lambda site: person.main(["vpn-cert", "--site", str(site), "ann", csr, "--out",
                                          str(run.top), "--at", "gw=203.0.113.7"]))
    written = run.top / "ann-example-hosted.pem"
    if known:
        assert code == 0, out
        assert "way to gw: 203.0.113.7, given by --at" in out
        assert asked == ["vpn_groups ann", "vpn_groups ann"] and written.is_file()
    else:
        assert code == 2 and "--at gw: no key of it is known here" in out, out
        assert asked == [] and not written.exists()


def tasks(items):
    for task in items or []:
        yield task
        for key in ("block", "rescue", "always"):
            yield from tasks(task.get(key))


def test_every_group_a_playbook_fills_and_targets_is_declared_and_asked_for_members():
    from collection_loader import init_collections

    init_collections()
    from ansible_collections.fundament.core.plugins.inventory.site import PLAY_GROUPS

    filled, targeted, asked_to_exist = set(), set(), []
    for path in sorted(PLAYBOOKS.glob("*/playbooks/**/*.yml")):
        text = path.read_text()
        asked_to_exist += [f"{path.name}: {g}" for g in PLAY_GROUPS if f"'{g}' in groups" in text]
        entries = yaml.safe_load(text)
        plays = [e for e in entries if "hosts" in e or "ansible.builtin.import_playbook" in e]
        for entry in plays:
            targeted.add(str(entry.get("hosts", "")))
            targeted.update(str(v) for v in (entry.get("vars") or {}).values()
                            if "ansible.builtin.import_playbook" in entry)
        for entry in (plays and [t for p in plays for k in ("pre_tasks", "tasks", "post_tasks")
                                 for t in tasks(p.get(k))]) or list(tasks(entries)):
            if add := entry.get("ansible.builtin.add_host"):
                filled.add(add.get("groups"))
            if by := entry.get("ansible.builtin.group_by"):
                filled.add(by["key"])
    assert sorted(filled & targeted) == sorted(PLAY_GROUPS)
    assert not asked_to_exist
