"""The autoinstall's last steps in the target (pxe_server's files/install_finish.py).

The PCR pin bound at install must be the one disk_encryption binds at enrolment,
or enrolment's stale check finds every install-time bind working but different.
The boot order puts the disk first: the PXE flag stays until enroll, so a host
that rebooted into the network would install again.
"""
import base64
import importlib.util
import itertools
import json
import pathlib
import re
import shlex

import jinja2
import yaml

from fundament_iso.build import render_user_data

ROOT = pathlib.Path(__file__).resolve().parents[2]
ENROLL = ROOT / "collections/ansible_collections/fundament/enroll/roles/pxe_server"
FINISH = ENROLL / "files/install_finish.py"
_SPEC = importlib.util.spec_from_file_location("install_finish", FINISH)
install_finish = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(install_finish)
DISK = ROOT / "collections/ansible_collections/fundament/linux/roles/disk_encryption/vars/main.yml"

EFIBOOTMGR = """\
BootCurrent: 0004
Timeout: 1 seconds
BootOrder: 0004,0000,0003
Boot0000* UiApp\tFvVol(7cb8bdc9-f8eb-4f34-aaea-3ee4af6516a1)/FvFile(462caa21-7614-4503-836e-8ab6f4662331)
Boot0003* UEFI HTTPv4 (MAC:BC2411000001)\tPciRoot(0x0)/Pci(0x12,0x0)/MAC(bc2411000001,1)/IPv4(0.0.0.0)/Uri()
Boot0004* UEFI PXEv4 (MAC:BC2411000001)\tPciRoot(0x0)/Pci(0x12,0x0)/MAC(bc2411000001,1)/IPv4(0.0.0.0)
Boot0005* ubuntu\tHD(1,GPT,0b8f8f0a-1c8e-4e8a-9b7e-1d6f5a9f3e21,0x800,0x100000)/File(\\EFI\\ubuntu\\shimx64.efi)
"""


def test_disk_first_then_network_then_the_rest():
    assert install_finish.disk_first(EFIBOOTMGR) == ["0005", "0004", "0003", "0000"]


def test_an_already_ordered_list_is_kept():
    text = EFIBOOTMGR.replace("BootOrder: 0004,0000,0003", "BootOrder: 0005,0004,0003,0000")
    assert install_finish.disk_first(text) == ["0005", "0004", "0003", "0000"]


def test_no_disk_entry_refuses():
    text = "\n".join(l for l in EFIBOOTMGR.splitlines() if "ubuntu" not in l)
    assert install_finish.disk_first(text) is None


def test_no_tpm_is_not_an_install_failure(monkeypatch):
    monkeypatch.setattr(install_finish.os.path, "exists", lambda p: False)
    assert install_finish.tpm_bind("temporary", "sha256", "0,2,7") == 0


# --- the user-data that runs it (iso_config/user-data.j2) ----------------------


DISK_VARS = yaml.safe_load(DISK.read_text())
# The initramfs of the release decides the clevis package; the role's table is the one home.
CLEVIS_PACKAGES = {"24.04": DISK_VARS["disk_encryption_packages"]["Debian"],
                   "26.04": DISK_VARS["disk_encryption_packages"]["Ubuntu-dracut"]}
RELEASES = sorted(CLEVIS_PACKAGES)
PIN = json.dumps(DISK_VARS["disk_encryption_pin"], separators=(",", ":"))


def user_data(profile, trim_blocks, release="24.04"):
    """trim_blocks=False is the image builder's environment, True is Ansible's."""
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ENROLL / "templates")),
                             trim_blocks=trim_blocks,
                             undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    text = env.get_template("user-data.j2").render(
        hostname="desk1", timezone="Etc/UTC", locale="en_US.UTF-8", keyboard_layout="us",
        luks_password="install-secret", root_password_hash="$y$hash",
        automation_key="ssh-ed25519 AAAA",
        install_finish_b64=base64.b64encode(FINISH.read_bytes()).decode(),
        autoinstall_profile=profile, ubuntu_release=release)
    return yaml.safe_load(text)["autoinstall"]


PROFILES = [(p, t) for p in ("pxe", "usb") for t in (False, True)]


def _late(doc, word):
    return [c for c in doc["late-commands"] if word in c]


def test_the_rendered_pin_is_the_enroll_pin():
    for profile, trim in PROFILES:
        [bind] = _late(user_data(profile, trim), "tpm-bind")
        argv = shlex.split(bind.split(" -- ", 1)[1])
        bank, ids = argv[argv.index("--pcr-bank") + 1], argv[argv.index("--pcr-ids") + 1]
        assert install_finish.tpm_pin(bank, ids) == PIN


def test_the_install_carries_the_enroll_role_packages_and_one_initramfs():
    for release, (profile, trim) in itertools.product(RELEASES, PROFILES):
        doc = user_data(profile, trim, release)
        assert set(CLEVIS_PACKAGES[release]) <= set(doc["packages"])
        assert "efibootmgr" in doc["packages"]
        assert len(_late(doc, "update-initramfs")) == 1
        bind, order, initramfs = (
            doc["late-commands"].index(_late(doc, w)[0]) for w in ("tpm-bind", "boot-order", "update-initramfs"))
        assert bind < initramfs and order < initramfs


def test_a_dracut_release_installs_no_package_that_replaces_dracut():
    for profile, trim in PROFILES:
        doc = user_data(profile, trim, "26.04")
        assert "clevis-initramfs" not in doc["packages"]
        assert not _late(doc, "initramfs-tools")
        old = user_data(profile, trim, "24.04")
        assert _late(old, "initramfs-tools")


def test_the_inlined_helper_is_this_file():
    doc = user_data("pxe", True)
    [write] = _late(doc, "base64 -d")
    b64 = re.search(r"echo '([^']+)'", write).group(1)
    assert base64.b64decode(b64) == FINISH.read_bytes()


def test_pxe_reboots_unattended_and_insists_on_the_disk_first():
    for trim in (False, True):
        doc = user_data("pxe", trim)
        assert doc["shutdown"] == "reboot" and "power_state" not in doc
        assert not _late(doc, "/dev/tty1") and not _late(doc, "sleep 30")
        assert _late(doc, "boot-order")[0].endswith("boot-order --required")


def test_usb_keeps_poweroff_and_the_mac_print():
    for trim in (False, True):
        doc = user_data("usb", trim)
        assert doc["power_state"] == {"mode": "poweroff"} and "shutdown" not in doc
        assert _late(doc, "/dev/tty1") and _late(doc, "boot-order")[0].endswith("boot-order")


def test_the_builder_renders_both_layouts_with_the_usb_profile():
    values = dict(timezone="Etc/UTC", locale="en_US.UTF-8", keyboard="us",
                  automation_key="ssh-ed25519 AAAA comment", luks_password="install-secret",
                  root_password_hash="$y$hash")
    metal = yaml.safe_load(render_user_data("bare-metal", release="26.04", **values))["autoinstall"]
    assert metal["power_state"] == {"mode": "poweroff"}
    assert _late(metal, "boot-order")[0].endswith("boot-order")
    assert _late(metal, "ssh-ed25519 AAAA'")  # the key's comment stays off the host
    vm = yaml.safe_load(render_user_data("vm", release="26.04", **values))["autoinstall"]
    assert not [c for c in vm["storage"]["config"] if c["type"] == "dm_crypt"]
