"""An autoinstall ISO from the installer's image row: the source ISO with a `nocloud` directory
and a patched grub.cfg, every boot structure kept by xorriso's replay."""

from __future__ import annotations

import base64
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from fundament_cli.converge.release import collection_root
from fundament_model import load_site
from fundament_model.entities import Image, Site
from fundament_model.netboot import default_medium, installer_media, medium_release
from fundament_secrets import open_store

from .paths import output_dir, source_dir

# A bare-metal install has a screen in front of it, and one ISO boots many boards whose SOL
# units differ, so no console= can be right for all of them; the boot service's menu names
# every one.
GRUB_GRAPHICAL = r"""
set gfxmode=1024x768
menuentry "Autoinstall Ubuntu Server" {
    set gfxpayload=keep
    linux   /casper/vmlinuz quiet nomodeset --- autoinstall ds=nocloud\;s=/cdrom/nocloud/
    initrd  /casper/initrd
}
"""
# A guest has one UART and nobody watching a screen, so ttyS0 is deterministic here. GRUB has
# to be told, or the menu is invisible. ttyS0 last: the last console= is /dev/console and takes
# input; tty0 first so the hypervisor's GUI still shows it. No `quiet`: seeing is the point.
GRUB_SERIAL = r"""
set gfxmode=1024x768
serial --unit=0 --speed=115200
terminal_input serial console
terminal_output serial console
menuentry "Autoinstall Ubuntu Server" {
    set gfxpayload=keep
    linux   /casper/vmlinuz nomodeset console=tty0 console=ttyS0,115200n8 --- autoinstall ds=nocloud\;s=/cdrom/nocloud/
    initrd  /casper/initrd
}
"""


@dataclass(frozen=True)
class Layout:
    template: str
    grub: str
    hostname: str
    output: str


LAYOUTS = {
    "bare-metal": Layout("user-data.j2", GRUB_GRAPHICAL, "new-machine", "autoinstall.iso"),
    "vm": Layout("user-data-vm.j2", GRUB_SERIAL, "new-vm", "autoinstall-vm.iso"),
}


class BuildError(Exception):
    pass


def _role() -> Path:
    return collection_root() / "ansible_collections/fundament/enroll/roles/pxe_server"


def render_user_data(layout: str, *, release: str, timezone: str, locale: str, keyboard: str,
                     automation_key: str, luks_password: str, root_password_hash: str) -> str:
    """The user-data of the media profile: prints the MACs, powers off."""
    role = _role()
    env = Environment(loader=FileSystemLoader(role / "templates"), undefined=StrictUndefined,
                      keep_trailing_newline=True)
    # Key type and data only: a comment is nobody's business on the installed host.
    key = " ".join(automation_key.split()[:2])
    finish = base64.b64encode((role / "files/install_finish.py").read_bytes()).decode()
    return env.get_template(LAYOUTS[layout].template).render(
        ubuntu_release=release, hostname=LAYOUTS[layout].hostname, timezone=timezone,
        locale=locale,
        keyboard_layout=keyboard, automation_key=key, luks_password=luks_password,
        root_password_hash=root_password_hash, install_finish_b64=finish,
        autoinstall_profile="usb")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url: str, sha256: str | None) -> Path:
    """The pinned image from the cache, downloaded beside it and renamed when complete."""
    target = source_dir() / url.rsplit("/", 1)[-1]
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        print(f"[*] Downloading {url}")
        partial = target.with_name(target.name + ".partial")
        with urllib.request.urlopen(url) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out, 1 << 20)
        partial.rename(target)
    if not sha256:
        print(f"[!] WARNING: {target.name} is used unchecked: the image row states no sha256; "
              "state the digest of the file you looked at beside its source in virt.yml",
              file=sys.stderr)
    elif _sha256(target) != sha256:
        raise BuildError(f"{target}: sha256 differs from the image row's; remove the file")
    return target


def _xorriso(*args: str) -> None:
    result = subprocess.run(["xorriso", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise BuildError(f"xorriso failed: {result.stderr}")


def repack(source: Path, target: Path, user_data: str, grub_entry: str) -> None:
    """Modify a copy of the ISO, preserving MBR, GPT and EFI."""
    if shutil.which("xorriso") is None:
        raise BuildError("xorriso not found; install it (apt or brew)")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        nocloud = root / "nocloud"
        nocloud.mkdir(mode=0o700)
        (nocloud / "user-data").write_text(user_data)
        (nocloud / "meta-data").write_text("")
        grub = root / "grub.cfg"
        _xorriso("-indev", str(source), "-osirrox", "on",
                 "-extract", "/boot/grub/grub.cfg", str(grub))
        grub.chmod(0o644)
        grub.write_text(re.sub(r"set timeout=\d+", "set timeout=1",
                               grub_entry + grub.read_text()))
        _xorriso("-indev", str(source), "-outdev", str(target),
                 "-boot_image", "any", "replay",
                 "-map", str(nocloud), "/nocloud",
                 "-update", str(grub), "/boot/grub/grub.cfg",
                 "-commit")


def medium(site: Site, release: str | None) -> Image:
    """The image row a build takes: the release's, else the one meant without a name."""
    media = installer_media(site)
    if not media:
        raise BuildError("no image of kind iso with an os of family ubuntu and a version in "
                         "virt.yml")
    if release is None:
        found = default_medium(site)
    else:
        found = next((m for m in media if medium_release(site, m) == release), None)
    if found is None:
        have = ", ".join(medium_release(site, m) for m in media)
        why = f"no iso image of release {release}" if release else \
            "site.yml default_os is none of their OSes"
        raise BuildError(f"virt.yml has installer media of Ubuntu {have}; {why}: name one "
                         "with --release")
    return found


def build(site_dir: Path, layout: str, keyboard: str, release: str | None = None) -> Path:
    """Build the site's image; never prints the user-data, which holds the secrets."""
    site = load_site(site_dir)
    image = medium(site, release)
    service = next((s for s in site.services.values() if s.type == "pxe"), None)
    if service is None:
        raise BuildError("no service of type pxe: its slots hold the install passphrase and "
                         "the root hash")
    if not site.automation_public:
        raise BuildError("public/site/automation-key.pub is missing; an installed host trusts "
                         "the automation key")
    store = open_store(site_dir)
    user_data = render_user_data(
        layout, release=medium_release(site, image), timezone=site.info.timezone,
        locale=site.info.locale, keyboard=keyboard,
        automation_key=site.automation_public,
        luks_password=store.get(f"service/{service.name}/install-passphrase"),
        root_password_hash=store.get(f"service/{service.name}/install-root-hash"))
    source = fetch(image.source, image.sha256)
    target = output_dir() / f"{site.info.name}-{image.os}-{LAYOUTS[layout].output}"
    repack(source, target, user_data, LAYOUTS[layout].grub)
    print(f"[+] {target} ({target.stat().st_size / 1024**3:.2f} GB)")
    return target
