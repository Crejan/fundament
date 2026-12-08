"""Whatever decides on a membership, through `fundament play` and the real ansible-playbook: a
question that was not answered ends non-zero and yields no certificate.

What stands in, beside `test_play_added_groups`: the hosted directory's API (the client the
release's own action builds, so the action, the secret gate and the read stay real), the
directory server's `ldapsearch` on this machine, the online signer's program."""

# ruff: noqa: F811 (a test's parameter `run` is the fixture imported below)
from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
import yaml
from test_play_added_groups import request, run, with_pool  # noqa: F401 (run: a fixture)

from fundament_cli import person
from fundament_cli.converge.errors import Refused
from fundament_model import load_site
from fundament_model.hosted import admin_key_ref, hosted_ldap
from fundament_model.vpn import certificate_segments, segment_groups, vpn_identity

SITES = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites"
# The directory does not answer, in each way, or says that the person is a member or is none.
SILENT = ("refused", "unreachable", "no-key")
# What a run says of each, so that no case passes by failing over something else.
WHY = {"refused": "unauthorized_client", "unreachable": "unable to find the server",
       "no-key": "admin-key", "no": "Sign the request with the VPN CA"}

HOSTED = textwrap.dedent('''

    def directory(key_json, admin_email, scopes):
        from types import SimpleNamespace as N

        def call(answer):
            def execute():
                if {mode!r} == "refused":
                    raise PermissionError("unauthorized_client: the scope is not delegated")
                if {mode!r} == "unreachable":
                    raise ConnectionError("unable to find the server")
                return answer
            return N(execute=execute)

        return N(users=lambda: N(get=lambda **kw: call({{"primaryEmail": kw["userKey"]}})),
                 members=lambda: N(hasMember=lambda **kw: call({{"isMember": {mode!r} == "yes"}})))
''')


def collection(root: Path) -> Path:
    return root / "ansible_collections" / "fundament"


def sub(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text, (path.name, old)
    path.write_text(text.replace(old, new))


def key(mode: str) -> tuple:
    """The admin key's slot in the store; with `no-key` the store holds none."""
    ref = admin_key_ref(hosted_ldap(load_site(SITES / "example-hosted")).name)
    return () if mode == "no-key" else ((ref, "text", b'{"stand": "in"}'),)


def hosted(mode: str, signer: Path | None = None):
    def edit(site: Path, root: Path) -> None:
        with_pool(site, root)
        with open(collection(root) / "identity/plugins/module_utils/workspace.py", "a") as handle:
            handle.write(HOSTED.format(mode=mode))
        if signer is None:
            return
        with open(site / "services.yml", "a") as handle:
            handle.write("signer:\n  type: ca\n  provided_by: {host: gw}\n"
                         "  segments: [uplink]\n  params: {oidc: false}\n")
        signer_program(root, signer)

    return edit


def signer_program(root: Path, called: Path) -> None:
    """The signer's host is this machine; its program notes that it was asked to sign."""
    program = root.parent / "fundament-ca-sign"
    program.write_text("#!/bin/sh\ncat >/dev/null\n"
                       f'echo "$@" >>{called}\necho \'{{"chain": ["c"]}}\'\n')
    program.chmod(0o755)
    book = collection(root) / "network/playbooks/vpn_sign.yml"
    sub(book, "/usr/local/sbin/fundament-ca-sign", str(program))
    sub(book, "  hosts: type_ca\n", "  hosts: type_ca\n  vars: {ansible_connection: local}\n")


def certificate(go, fixture: str, login: str, *more: str, **kwargs):
    dest = go.top / "person.pem"
    code, out, _ = go(fixture, "network.vpn_client_cert", "-e", f"person={login}",
                      "-e", f"csr={request(go.top, login)}", "-e", f"dest={dest}", *more,
                      real_directory=True, **kwargs)
    return code, out, dest


@pytest.mark.parametrize(("mode", "flags"), [
    ("refused", []), ("refused", ["--check"]), ("unreachable", []), ("no-key", []),
    ("no-key", ["--check"]), ("no", []), ("no", ["--check"]),
])
def test_a_membership_question_that_was_not_answered_never_yields_a_certificate(
        run, mode, flags):
    code, out, dest = certificate(run, "example-hosted", "ann", *flags, edit=hosted(mode),
                                  held=key(mode))
    assert code != 0 and not dest.exists() and WHY[mode] in out, out


def test_an_answer_that_admits_yields_the_certificate(run):
    code, out, dest = certificate(run, "example-hosted", "ann", edit=hosted("yes"),
                                  held=key("yes"))
    assert code == 0 and dest.exists(), out


def test_an_answer_cannot_be_passed_in(run):
    code, out, dest = certificate(run, "example-hosted", "ann", "-e", "vpn_member_of=engineers",
                                  edit=hosted("no"), held=key("no"))
    assert code != 0 and not dest.exists() and "the answer is the holder's" in out, out


@pytest.mark.parametrize(("mode", "flags"), [
    *[(mode, ["--check"]) for mode in SILENT], ("refused", []),
])
def test_a_membership_question_that_was_not_answered_never_yields_a_certificate_asked_alone(
        run, mode, flags):
    code, out, _ = run("example-hosted", "network.vpn_groups", "-e", "person=ann", *flags,
                       edit=hosted(mode), held=key(mode), real_directory=True)
    assert code != 0 and "no answer: ann" in out and WHY[mode] in out, out


@pytest.mark.parametrize("mode", ["yes", "no"])
def test_a_stated_answer_ends_the_question_zero(run, mode):
    code, out, _ = run("example-hosted", "network.vpn_groups", "-e", "person=ann", "--check",
                       edit=hosted(mode), held=key(mode), real_directory=True)
    assert code == 0, out


@pytest.mark.parametrize("mode", ["yes", "no", "refused"])
def test_the_enrolment_takes_a_stated_answer_alone(run, monkeypatch, mode):
    """The enrolment's own question, started as it starts it, over the site the fixture made."""
    from fundament_cli.converge import play as play_module

    real, asked = play_module.main, []

    def enrolment(argv: list[str]) -> int:
        monkeypatch.setattr(play_module, "main", real)
        path = Path(argv[1])
        try:
            asked.append(person._member_of(path, load_site(path), "ann"))
        except Refused as exc:
            asked.append(str(exc))
        return 0

    # The fixture makes the site and the store, then starts the runner: there the enrolment asks.
    monkeypatch.setattr(play_module, "main", enrolment)
    run("example-hosted", "network.vpn_groups", edit=hosted(mode), held=key(mode),
        real_directory=True)
    if mode == "refused":
        assert "gave no answer" in asked[0] and "unauthorized_client" in asked[0], asked
        return
    site = load_site(run.top / "example-hosted")
    groups = sorted({g for s in certificate_segments(site) for g in segment_groups(site, s)})
    assert sorted(asked[0]) == (groups if mode == "yes" else []), asked


def names(login: str) -> str:
    site = load_site(SITES / "example-two")
    return " ".join(vpn_identity(site, login).names)


@pytest.mark.parametrize("mode", ["yes", "no", "refused", "unreachable", "no-key"])
def test_a_membership_question_that_was_not_answered_never_yields_a_certificate_at_the_signer(
        run, mode):
    called = run.top / "signed"
    code, out, _ = run(
        "example-hosted", "network.vpn_sign", "-e", "person=ann", "-e", "csr=eA==",
        "-e", "names=ann@example.org", edit=hosted(mode, signer=called), held=key(mode),
        real_directory=True)
    if mode == "yes":
        assert code == 0 and called.read_text().split()[-2:] == ["ann", "ann@example.org"], out
    else:
        why = "Refuse a name the memberships do not admit" if mode == "no" else WHY[mode]
        assert code != 0 and not called.exists() and why in out, out


@pytest.mark.parametrize(("more", "signs"), [("", True), (" ann@admins.vpn.example.org", False)])
def test_the_signer_is_given_no_name_the_answer_does_not_admit(run, more, signs):
    called = run.top / "signed"
    code, out, _ = run(
        "example-two", "network.vpn_sign", "-e", "person=carol", "-e", "csr=eA==",
        "-e", f"names={names('carol')}{more}",
        edit=lambda site, root: signer_program(root, called))
    assert (code == 0) is signs and called.exists() is signs, out


def test_a_site_without_a_holder_is_asked_nothing_and_ends_non_zero(run):
    code, out, _ = run("example-two", "network.vpn_groups", "-e", "person=carol")
    assert code != 0 and "there is no holder to ask" in out, out


def test_a_listed_person_without_an_answer_ends_the_list_non_zero(run):
    def edit(site: Path, root: Path) -> None:
        hosted("refused", signer=run.top / "signed")(site, root)
        program = root.parent / "fundament-ca-revoke"
        program.write_text('#!/bin/sh\necho \'{"certificates": [{"serial": "7", "login": '
                           '"ann", "names": []}]}\'\n')
        program.chmod(0o755)
        book = collection(root) / "network/playbooks/vpn_list.yml"
        sub(book, "/usr/local/sbin/fundament-ca-revoke", str(program))
        sub(book, "  hosts: type_ca\n", "  hosts: type_ca\n  connection: local\n")
        sub(book, "lookup('fundament.identity.model', 'vpn_appliances')", "[]")

    code, out, _ = run("example-hosted", "network.vpn_list", edit=edit, held=key("refused"),
                       real_directory=True)
    assert code != 0 and "no answer: ann" in out, out


# The directory server's answers to the one search: refused, not reached, the entry without the
# segment's group, the entry with it.
SEARCH = {
    "refused": "echo 'ldap_bind: Insufficient access (50)' >&2; exit 50",
    "unreachable": "echo \"Can't contact LDAP server (-1)\" >&2; exit 255",
    "no": "echo 'dn: uid=alice,cn=users'",
    "yes": "echo 'dn: uid=alice,cn=users'; "
           "echo 'memberOf: cn={group},cn=groups,cn=accounts,dc=example'",
}


def pool(site: Path, group: str) -> None:
    """A pool of the group's members terminated on the directory site's appliance."""
    sub(site / "hosts/fw.yml", "interfaces:\n",
        "interfaces:\n  - {name: ipsec0, type: ipsec, key: enc0}\n")
    with open(site / "segments.yml", "a") as handle:
        handle.write(f"roam:\n  members: {group}\n  egress: deny\n  role: vpn\n"
                     "  prefix: 198.51.100.96/27\n  gateway: 1\n")
    (site / "attachments/roam.yml").write_text(
        "1: {owner: fw, interface: ipsec0, static: true}\n")


def directory(mode: str):
    def edit(site: Path, root: Path) -> None:
        group = next(iter(yaml.safe_load((site / "identity.yml").read_text())["groups"]))
        pool(site, group)
        assert list(certificate_segments(load_site(site))) == ["roam"]
        program = root.parent / "ldapsearch"
        program.write_text(f"#!/bin/sh\n{SEARCH[mode].format(group=group)}\n")
        program.chmod(0o755)
        playbooks = collection(root) / "network/playbooks"
        sub(playbooks / "tasks/vpn_directory.yml", "- ldapsearch\n", f"- {program}\n")
        for name, hosts in (("vpn_groups.yml", "vpn_groups_directory"),
                            ("vpn_client_cert.yml", "vpn_directory")):
            # The model reaches the host through its hypervisor; a play's variables outrank that.
            sub(playbooks / name, f"  hosts: {hosts}\n  become: true\n",
                f"  hosts: {hosts}\n  vars: {{ansible_connection: local}}\n")

    return edit


SAID = {"refused": "Insufficient access", "unreachable": "Can't contact LDAP server",
        "no": "Sign the request with the VPN CA", "yes": "roam"}


@pytest.mark.parametrize("mode", list(SEARCH))
def test_a_membership_question_that_was_not_answered_never_yields_a_certificate_of_a_directory(
        run, mode):
    code, out, dest = certificate(run, "example", "alice", edit=directory(mode))
    assert (code == 0) is (mode == "yes") and dest.exists() is (mode == "yes"), out
    assert SAID[mode] in out, out


@pytest.mark.parametrize("mode", ["refused", "unreachable"])
def test_a_directory_that_does_not_answer_ends_the_question_non_zero(run, mode):
    code, out, _ = run("example", "network.vpn_groups", "-e", "person=alice", "--check",
                       edit=directory(mode))
    assert code != 0 and "no answer: alice" in out and SAID[mode] in out, out


@pytest.mark.parametrize("mode", list(SEARCH))
def test_a_membership_question_that_was_not_answered_never_yields_a_certificate_signed_there(
        run, mode):
    """The signer of a directory site: the answer travels from the directory's host to it."""
    called = run.top / "signed"

    def edit(site: Path, root: Path) -> None:
        directory(mode)(site, root)
        with open(site / "services.yml", "a") as handle:
            handle.write("signer:\n  type: ca\n  provided_by: {host: hv1}\n"
                         "  segments: [admin]\n  params: {oidc: false}\n")
        signer_program(root, called)
        sub(collection(root) / "network/playbooks/vpn_sign.yml",
            "  hosts: vpn_sign_directory\n  become: true\n",
            "  hosts: vpn_sign_directory\n  vars: {ansible_connection: local}\n")

    names = "alice@example.org alice@roam.vpn.example.org"
    code, out, _ = run("example", "network.vpn_sign", "-e", "person=alice", "-e", "csr=eA==",
                       "-e", f"names={names}", edit=edit)
    assert (code == 0) is (mode == "yes") and called.exists() is (mode == "yes"), out
    said = {"no": "Refuse a name the memberships do not admit", "yes": "Sign"}
    assert said.get(mode, SAID[mode]) in out, out
