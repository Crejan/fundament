"""The apt_sources module: deb822 and one-line sources parsed, the distribution's own
entries judged against base's archive set, converted entry by entry (review N1-N3)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
VARS = ROOT / "collections" / "ansible_collections" / "fundament" / "core" / "roles" / "base" \
    / "vars" / "main.yml"
ARCHIVES = {d: v["archives"] for d, v in yaml.safe_load(VARS.read_text())["base_apt_sources"]
            .items()}

DEBIAN_CLOUD = """\
Types: deb deb-src
URIs: mirror+file:///etc/apt/mirrors/debian.list
Suites: bookworm bookworm-updates bookworm-backports
Components: main

Types: deb deb-src
URIs: mirror+file:///etc/apt/mirrors/debian-security.list
Suites: bookworm-security
Components: main
"""
DEBIAN_CDN = """\
Types: deb
URIs: http://deb.debian.org/debian
Suites: bookworm bookworm-updates
Components: main non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
URIs: http://deb.debian.org/debian-security
Suites: bookworm-security
Components: main non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
"""
UBUNTU_CLOUD = """\
## Ubuntu distribution repository (cloud-init)
Types: deb
URIs: http://eu-central-1.ec2.archive.ubuntu.com/ubuntu/
Suites: noble noble-updates noble-backports
Components: main restricted universe multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg

Types: deb
URIs: http://security.ubuntu.com/ubuntu
Suites: noble-security
Components: main restricted universe multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
"""


@pytest.fixture(scope="module")
def mod():
    from collection_loader import init_collections

    init_collections()
    from ansible_collections.fundament.core.plugins.modules import apt_sources

    return apt_sources


def _inspect(mod, tmp_path, distro, release, deb822="", lines=""):
    d, ln = tmp_path / "x.sources", tmp_path / "sources.list"
    d.write_text(deb822)
    ln.write_text(lines)
    return mod.inspect(ARCHIVES[distro], release, [str(ln)], [str(d)])


@pytest.mark.parametrize("distro, release, text, pockets", [
    ("Debian", "bookworm", DEBIAN_CLOUD, ["release", "updates", "backports", "security"]),
    ("Debian", "bookworm", DEBIAN_CDN, ["release", "updates", "security"]),
    ("Ubuntu", "noble", UBUNTU_CLOUD, ["release", "updates", "backports", "security"]),
])
def test_n1_stock_cloud_image_sources_are_the_distributions(mod, tmp_path, distro, release,
                                                            text, pockets):
    found = _inspect(mod, tmp_path, distro, release, text)
    assert found["foreign"] == [] and found["unknown_suites"] == []
    assert found["pockets"] == pockets
    assert all(e["ours"] for e in found["entries"])


@pytest.mark.parametrize("uri", [
    "http://ftp.de.debian.org/debian", "https://cdn-aws.deb.debian.org/debian",
    "http://security.debian.org", "http://security.debian.org/debian-security/",
    "http://ftp.debian.org/debian"])
def test_n1_n3_debian_hosts_as_shipped_are_ours(mod, uri):
    assert mod.ours(uri, ARCHIVES["Debian"])


@pytest.mark.parametrize("uri", [
    "http://archive.ubuntu.com/ubuntu", "http://de.archive.ubuntu.com/ubuntu/",
    "http://us-central1.gce.archive.ubuntu.com/ubuntu",
    "http://azure.archive.ubuntu.com/ubuntu", "http://ports.ubuntu.com/ubuntu-ports"])
def test_n1_ubuntu_hosts_as_shipped_are_ours(mod, uri):
    assert mod.ours(uri, ARCHIVES["Ubuntu"])


@pytest.mark.parametrize("uri", [
    "http://deb.debian.org.example.net/debian", "http://download.vendor.example/debian",
    "http://archive.ubuntu.com.example.net/ubuntu", "https://ppa.launchpadcontent.net/x/y/ubuntu"])
def test_other_hosts_are_not(mod, uri):
    assert not mod.ours(uri, ARCHIVES["Debian"]) and not mod.ours(uri, ARCHIVES["Ubuntu"])


def test_n2_a_continuation_line_uri_is_read(mod, tmp_path):
    text = ("Types: deb\nURIs: http://deb.debian.org/debian\n"
            "  http://download.vendor.example/debian\nSuites: bookworm\nComponents: main\n")
    found = _inspect(mod, tmp_path, "Debian", "bookworm", text)
    assert [f["uri"] for f in found["foreign"]] == ["http://download.vendor.example/debian"]


def test_n2_field_names_are_case_insensitive(mod, tmp_path):
    text = "types: deb\nUris: http://download.vendor.example/debian\nsuites: bookworm\n"
    found = _inspect(mod, tmp_path, "Debian", "bookworm", text)
    assert found["foreign"] == [{"file": str(tmp_path / "x.sources"),
                                 "uri": "http://download.vendor.example/debian"}]


def test_n2_a_mixed_file_is_kept_and_named(mod, tmp_path):
    text = DEBIAN_CDN + "\nTypes: deb\nURIs: https://download.vendor.example/pve\n" \
                        "Suites: bookworm\nComponents: pve-no-subscription\n"
    found = _inspect(mod, tmp_path, "Debian", "bookworm", text)
    assert [f["uri"] for f in found["foreign"]] == ["https://download.vendor.example/pve"]


def test_n2_a_disabled_stanza_is_still_judged_but_carries_no_pocket(mod, tmp_path):
    ours_off = DEBIAN_CDN + "\nTypes: deb\nURIs: http://deb.debian.org/debian\n" \
                            "Suites: bookworm-backports\nComponents: main\nEnabled: no\n"
    found = _inspect(mod, tmp_path, "Debian", "bookworm", ours_off)
    assert found["foreign"] == [] and "backports" not in found["pockets"]
    theirs_off = DEBIAN_CDN + "\nTypes: deb\nURIs: http://download.vendor.example/x\n" \
                              "Suites: bookworm\nEnabled: no\n"
    assert _inspect(mod, tmp_path, "Debian", "bookworm", theirs_off)["foreign"]


def test_one_line_entries_with_options_and_deb_src(mod, tmp_path):
    lines = ("# deb http://deb.debian.org/debian bookworm main\n"
             "deb [arch=amd64 signed-by=/usr/share/keyrings/x.gpg] http://ftp.de.debian.org/"
             "debian/ bookworm main contrib\n"
             "deb-src http://ftp.de.debian.org/debian bookworm main\n"
             "deb http://deb.debian.org/debian bookworm-backports main\n"
             "deb https://download.vendor.example/debian bookworm main\n")
    found = _inspect(mod, tmp_path, "Debian", "bookworm", lines=lines)
    ours = [e for e in found["entries"] if e["ours"]]
    assert len(ours) == 3 and ours[0]["components"] == ["main", "contrib"]
    assert "backports" in found["pockets"]  # n3: the pocket the host used
    assert found["foreign"] == []  # a one-line foreign entry stays where it is
    kept = mod.converted_lines(lines, ARCHIVES["Debian"])
    assert kept == ("# deb http://deb.debian.org/debian bookworm main\n"
                    "deb https://download.vendor.example/debian bookworm main\n")


def test_a_suite_that_is_no_pocket_is_named(mod, tmp_path):
    found = _inspect(mod, tmp_path, "Debian", "bookworm",
                     lines="deb http://deb.debian.org/debian stable main\n")
    assert found["unknown_suites"] == ["stable"]


def _module(args: dict) -> dict:
    path = ROOT / ".cache" / "apt_sources_args.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"ANSIBLE_MODULE_ARGS": args}))
    module = ROOT / "collections" / "ansible_collections" / "fundament" / "core" / "plugins" \
        / "modules" / "apt_sources.py"
    done = subprocess.run([sys.executable, str(module), str(path)], capture_output=True,
                          text=True, check=False)
    assert done.stdout, done.stderr
    return json.loads(done.stdout)


def test_convert_removes_only_the_distributions_entries(tmp_path):
    lst, d822 = tmp_path / "sources.list", tmp_path / "debian.sources"
    lst.write_text("deb http://ftp.de.debian.org/debian bookworm main\n"
                   "deb https://download.vendor.example/debian bookworm main\n")
    d822.write_text(DEBIAN_CLOUD)
    args = {"archives": ARCHIVES["Debian"], "release": "bookworm", "list_files": [str(lst)],
            "deb822_files": [str(d822)], "state": "convert"}
    result = _module(args)
    assert result["changed"] and not d822.exists()
    assert lst.read_text() == "deb https://download.vendor.example/debian bookworm main\n"
    assert _module(args)["changed"] is False  # idempotent


def test_convert_keeps_a_mixed_file_and_names_it(tmp_path):
    d822 = tmp_path / "debian.sources"
    d822.write_text(DEBIAN_CDN + "\nTypes: deb\nURIs: https://download.vendor.example/pve\n"
                    "Suites: bookworm\n")
    result = _module({"archives": ARCHIVES["Debian"], "release": "bookworm",
                      "deb822_files": [str(d822)], "state": "convert"})
    assert result["failed"] and "download.vendor.example/pve" in result["msg"]
    assert d822.exists()


def test_own_files_keep_their_pockets_on_the_next_run(mod, tmp_path):
    own = tmp_path / "fundament.sources"
    own.write_text("Types: deb\nURIs: http://mirror.example.org/debian\n"
                   "Suites: bookworm bookworm-updates bookworm-backports\nComponents: main\n\n"
                   "Types: deb\nURIs: http://security.debian.org/debian-security\n"
                   "Suites: bookworm-security\n")
    found = mod.inspect(ARCHIVES["Debian"], "bookworm", [], [], [str(own)])
    assert found["pockets"] == ["release", "updates", "backports"]
    assert found["foreign"] == []


def test_the_role_reads_and_converts_through_the_module():
    tasks = yaml.safe_load((VARS.parent.parent / "tasks" / "packages.yml").read_text())
    names = [t["name"] for t in tasks]
    order = ["Read the distribution's sources", "Refuse sources the conversion would lose",
             "Keep the pockets the host used", "Render the distribution's sources, the main "
             "archive on the site's mirror if any", "Convert the distribution's own entries"]
    assert [names.index(n) for n in order] == sorted(names.index(n) for n in order)
    assert not any("ansible.builtin.lineinfile" in t or "ansible.builtin.slurp" in t
                   for t in tasks)


def test_o2_deb_src_is_kept_and_sticky(mod, tmp_path):
    lines = "deb http://deb.debian.org/debian bookworm main\n" \
            "deb-src http://deb.debian.org/debian bookworm main\n"
    assert _inspect(mod, tmp_path, "Debian", "bookworm", lines=lines)["deb_src"] is True
    assert _inspect(mod, tmp_path, "Debian", "bookworm", DEBIAN_CDN)["deb_src"] is False
    own = tmp_path / "fundament.sources"
    own.write_text("Types: deb deb-src\nURIs: http://mirror.example.org/debian\n"
                   "Suites: bookworm\nComponents: main\n")
    assert mod.inspect(ARCHIVES["Debian"], "bookworm", [], [], [str(own)])["deb_src"] is True
    template = (VARS.parent.parent / "templates" / "fundament.sources.j2").read_text()
    assert template.count("Types: {{ base_apt_types | join(' ') }}") == 2


# -- decision 53 (review finding 7) ------------------------------------------------------

def test_r7_a_repeated_field_is_refused(mod, tmp_path):
    """The review's apt/ probe: the vendor URI was overwritten by the second URIs field and
    the file judged the distribution's."""
    text = ("Types: deb\nURIs: http://vendor.example.org/repo\n"
            "URIs: http://deb.debian.org/debian\nSuites: bookworm\nComponents: main\n")
    with pytest.raises(ValueError, match="repeats"):
        _inspect(mod, tmp_path, "Debian", "bookworm", text)
    with pytest.raises(ValueError, match="repeats"):
        mod.parse_deb822("Types: deb\nuris: a\nURIs: b\n")


def test_r7_deb_src_suites_are_judged(mod, tmp_path):
    found = _inspect(mod, tmp_path, "Debian", "bookworm",
                     lines="deb http://deb.debian.org/debian bookworm main\n"
                           "deb-src http://deb.debian.org/debian sid main\n")
    assert found["unknown_suites"] == ["sid"]
    found = _inspect(mod, tmp_path, "Debian", "bookworm",
                     lines="deb-src http://deb.debian.org/debian bookworm-backports main\n")
    assert found["pockets"] == ["backports"] and found["unknown_suites"] == []


def test_r7_a_stanza_without_uris_is_foreign(mod, tmp_path):
    text = DEBIAN_CDN + "\nTypes: deb\nSuites: bookworm\nComponents: main\n"
    found = _inspect(mod, tmp_path, "Debian", "bookworm", text)
    assert found["foreign"] == [{"file": str(tmp_path / "x.sources"),
                                 "uri": "a stanza without URIs"}]


def test_r7_the_role_stops_on_a_foreign_file():
    tasks = yaml.safe_load((VARS.parent.parent / "tasks" / "packages.yml").read_text())
    guard = next(t for t in tasks if t["name"] == "Refuse sources the conversion would lose")
    assert "base_vendor.foreign | length == 0" in guard["ansible.builtin.assert"]["that"]
