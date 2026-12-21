#!/usr/bin/env python3
"""A throwaway Debian 13 or Ubuntu machine in the guest, to run a site's play on before a real host.

    trial_host.py up [--os debian-13|ubuntu-26.04|ubuntu-24.04] [--uefi] | ssh [CMD ...] | stop |
        snapshot NAME | restore NAME | destroy | status

Stdlib only, like everything in tools/: it runs before any environment exists. The page is
README.md next to this file.

The machine is QEMU system emulation (no KVM in the guest), started by the calling account.
Its only way out is a filtering HTTP proxy this program runs per connection: the machine's
network is QEMU user mode with `restrict=on`, which leaves no route to the guest, the host or
the outside except the explicit forwards, and the one forward is the proxy at 10.0.2.100:3128.
The proxy answers a name only when it is on the allow list; it resolves nothing else, so no
name outside the list leaves the guest, not even as a DNS query. Every decision is a line in
`proxy.log`.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import select
import shlex
import shutil
import signal
import socket
import string
import subprocess
import sys
import tarfile
import tempfile
import time
from http import client as http_client
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("TRIAL_HOST_HOME", Path.home() / ".cache/gastown/trial-host"))
VM = HOME / "vm"
PREFIX = HOME / "prefix"

MIRROR = "https://cdimage.debian.org/debian-cd/current/amd64/iso-cd"
ISO_NAME = "debian-13.8.0-amd64-netinst.iso"
# What the machine may reach, one line per name and why (a role of the product names the URL and
# pins what it fetches, or Debian's and Proxmox's signed archives). A name starting with a dot is
# that domain and everything below it; any other is that host alone.
ALLOW = (
    (".debian.org", "the system's archive and its security archive: apt, signed Release files"),
    (".proxmox.com", "fundament.virt.proxmox_install: the repository and its key, checked "
                     "against a pinned checksum; the guests' templates"),
    ("archive.ubuntu.com", "the guests' system archive (an Ubuntu template): apt, signed "
                           "Release files"),
    ("security.ubuntu.com", "the guests' security archive: apt, signed Release files"),
    ("packages.smallstep.com", "fundament.identity.step_ca: the signer's repository and its key, "
                               "the key pinned by step_ca_apt_key_sha256"),
    ("pkgs.infra.smallstep.com", "where packages.smallstep.com redirects to: the same repository"),
    ("dl.google.com", "fundament.workstation.gnome_desktop: the Chrome repository and its key, "
                      "the key pinned by gnome_desktop_chrome_key_sha256"),
    ("packages.microsoft.com", "fundament.workstation.developer: the VS Code repository and its "
                               "key, the key pinned by developer_vscode_key_sha256"),
    ("pkgs.netbird.io", "fundament.network.mesh_peer: the client's repository and its key, the key "
                        "pinned by mesh_peer_key_sha256"),
    ("static.rust-lang.org", "fundament.workstation.developer: the rustup-init binary, pinned by "
                             "version and sha256; the stable toolchain rustup then fetches is "
                             "checked against the channel manifest it reads from this host, not "
                             "pinned"),
    ("files.pythonhosted.org", "fundament.linux.host_kit: `uv sync --locked` fetches the wheels "
                               "the environment's uv.lock names, each pinned by its sha256"),
    ("support.reprisesoftware.com", "fundament.workstation.dcv_license_server: the RLM bundle, "
                                    "checksum pinned"),
    ("api.snapcraft.io", "Ubuntu's snap store, which the `ubuntu-desktop` metapackage's firefox "
                         "package asks in its preinst (fundament.workstation.gnome_desktop): the "
                         "store's signed assertions pin every snap, as apt's Release files do"),
    (".snapcraftcontent.com", "where the store sends a snap's download"),
    ("download.zulip.com", "fundament.edge.zulip: the installer tarball, pinned by its sha256; "
                           "what the installer fetches by itself is not on the list"),
    ("github.com", "fundament.linux.host_kit: the uv release, checksum pinned"),
    ("objects.githubusercontent.com", "where github.com sends a release download"),
    ("release-assets.githubusercontent.com", "where github.com sends a release download"),
)
PROXY_ADDR = "10.0.2.100:3128"
MEMORY = "16G"
CPUS = "4"
# The systems `up --os` makes. Debian comes from the netinst installer; an Ubuntu release from
# Ubuntu's own published cloud image, which is what a provider's Ubuntu image is made from.
OS_DEFAULT = "debian-13"
UBUNTU = ("ubuntu-26.04", "ubuntu-24.04")
UBUNTU_MIRROR = "https://cloud-images.ubuntu.com/releases"
# The image's SHA256SUMS is signed by this key, which Debian's archive ships in `ubuntu-keyring`.
UBUNTU_KEYRING = "usr/share/keyrings/ubuntu-cloudimage-keyring.gpg"
# `up --uefi`: OVMF from Debian's archive (the package `ovmf`, which apt checks like qemu), copied
# into the machine's own directory with a variable file of the state the machine starts in. `on`
# is Secure Boot enabled with the vendor keys (what a provider's UEFI machine has, and what a
# signed shim boots under); `setup` is the empty store, Secure Boot not yet enforcing.
OVMF_DIR = "usr/share/OVMF"
OVMF_CODE = "OVMF_CODE_4M.secboot.fd"
OVMF_VARS = {"on": "OVMF_VARS_4M.ms.fd", "setup": "OVMF_VARS_4M.fd"}
# Fixed, so that the seed's network data can name the interface (a provider's image does the same).
MAC = "52:54:00:12:34:56"
ROOT_SIZE_DEFAULT = "100G"
DATA_SIZE_DEFAULT = "32G"
SSH_PORT = int(os.environ.get("TRIAL_HOST_SSH_PORT", "2222"))
# What a run dials: a documentation address, which the product accepts where it refuses a
# loopback one; ssh-shim.sh turns it into the machine's forwarded port. A host that `--at` does
# not reach (a machine, not a cloud VM) is dialled at its model address: say it here.
TRIAL_ADDRESS = os.environ.get("TRIAL_HOST_ADDRESS", "192.0.2.10")
SITE = HOME / "site"
STORE_REMOTE = HOME / "secrets-remote.git"
SHIM = HOME / "shim"


# --- state --------------------------------------------------------------------------------


def path(name: str) -> Path:
    return VM / name


def state() -> dict:
    try:
        return json.loads(path("state.json").read_text())
    except FileNotFoundError:
        return {}


def save_state(**update: object) -> None:
    VM.mkdir(parents=True, exist_ok=True)
    data = state() | update
    path("state.json").write_text(json.dumps(data, indent=2) + "\n")


def say(text: str) -> None:
    print(f"trial-host: {text}", flush=True)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kw)


def pid_alive() -> int | None:
    try:
        pid = int(path("qemu.pid").read_text())
        os.kill(pid, 0)
    except (FileNotFoundError, ValueError, ProcessLookupError):
        return None
    return pid


# --- the programs, from Debian's signed archive -------------------------------------------


def apt_env() -> dict:
    apt = HOME / "apt"
    for sub in ("lists/partial", "cache/archives/partial", "state"):
        (apt / sub).mkdir(parents=True, exist_ok=True)
    conf = apt / "apt.conf"
    conf.write_text(
        f'Dir::State "{apt}/state";\nDir::State::lists "{apt}/lists";\n'
        f'Dir::Cache "{apt}/cache";\nAPT::Sandbox::User "";\nDebug::NoLocking "true";\n'
    )
    return os.environ | {"APT_CONFIG": str(conf)}


def ensure_programs() -> None:
    """qemu and bsdtar, from the archive apt verifies, unpacked without root under HOME."""
    if (PREFIX / "usr/bin/qemu-system-x86_64").exists():
        return
    say("fetching qemu from Debian's archive (apt verifies its signed Release files)")
    env = apt_env()
    debs = HOME / "debs"
    debs.mkdir(parents=True, exist_ok=True)
    run(["apt-get", "update", "-q"], env=env, stdout=subprocess.DEVNULL)
    wanted = ["qemu-system-x86", "qemu-utils", "libarchive-tools"]
    plan = run(
        ["apt-get", "install", "--print-uris", "-y", "--no-install-recommends", *wanted],
        env=env,
        capture_output=True,
        text=True,
    ).stdout
    names = [line.split()[1].split("_")[0] for line in plan.splitlines() if line.startswith("'")]
    run(["apt-get", "download", "-q", *names], env=env, cwd=debs, stdout=subprocess.DEVNULL)
    for deb in sorted(debs.glob("*.deb")):
        run(["dpkg-deb", "-x", str(deb), str(PREFIX)])


def ensure_ovmf() -> None:
    """The firmware files, from the archive apt verifies, unpacked without root under HOME."""
    if (PREFIX / OVMF_DIR / OVMF_CODE).exists():
        return
    say("fetching OVMF from Debian's archive (apt verifies its signed Release files)")
    env = apt_env()
    debs = HOME / "debs"
    debs.mkdir(parents=True, exist_ok=True)
    run(["apt-get", "update", "-q"], env=env, stdout=subprocess.DEVNULL)
    run(["apt-get", "download", "-q", "ovmf"], env=env, cwd=debs, stdout=subprocess.DEVNULL)
    for deb in sorted(debs.glob("ovmf_*.deb")):
        run(["dpkg-deb", "-x", str(deb), str(PREFIX)])


def make_firmware(secure_boot: str) -> None:
    """The machine's own copies: the code, and the variable store it starts from. The variables
    are written by the guest (a key enrolled, a MOK queued), so no machine shares them."""
    ensure_ovmf()
    shutil.copyfile(PREFIX / OVMF_DIR / OVMF_CODE, path("ovmf_code.fd"))
    shutil.copyfile(PREFIX / OVMF_DIR / OVMF_VARS[secure_boot], path("ovmf_vars.fd"))


def prog_env() -> dict:
    return os.environ | {"LD_LIBRARY_PATH": str(PREFIX / "usr/lib/x86_64-linux-gnu")}


def tool(name: str) -> str:
    return str(PREFIX / "usr/bin" / name)


def ensure_installer() -> tuple[Path, Path]:
    """The netinst ISO, accepted only where Debian's CD key signed its checksum file."""
    img = HOME / "img"
    img.mkdir(parents=True, exist_ok=True)
    iso = img / ISO_NAME
    kernel, initrd = img / "vmlinuz", img / "initrd.gz"
    if kernel.exists() and initrd.exists():
        return kernel, initrd
    if not iso.exists():
        say("fetching the Debian installer and checking its signed checksum")
        for name in ("SHA512SUMS", "SHA512SUMS.sign", ISO_NAME):
            run(["curl", "-fsSL", "-o", str(img / name), f"{MIRROR}/{name}"])
        keys = HOME / "keyring"
        if not (keys / "usr/share/keyrings/debian-role-keys.gpg").exists():
            run(
                ["apt-get", "download", "-q", "debian-keyring"],
                env=apt_env(),
                cwd=HOME / "debs",
                stdout=subprocess.DEVNULL,
            )
            for deb in (HOME / "debs").glob("debian-keyring_*.deb"):
                run(["dpkg-deb", "-x", str(deb), str(keys)])
        run(
            [
                "gpgv",
                "--keyring",
                str(keys / "usr/share/keyrings/debian-role-keys.gpg"),
                str(img / "SHA512SUMS.sign"),
                str(img / "SHA512SUMS"),
            ]
        )
        line = next(x for x in (img / "SHA512SUMS").read_text().splitlines() if ISO_NAME in x)
        run(["sha512sum", "-c", "-"], input=line + "\n", text=True, cwd=img)
    say("unpacking the installer's kernel and initrd")
    for name, dest in (("vmlinuz", kernel), ("initrd.gz", initrd)):
        run([tool("bsdtar"), "-xf", str(iso), f"install.amd/{name}"], env=prog_env(), cwd=img)
        shutil.move(img / "install.amd" / name, dest)
    return kernel, initrd


def verify_image(image: Path, sums: Path, sig: Path, keyring: Path) -> None:
    """Accept an image only where the key signed its checksum file and the file matches it."""
    if subprocess.run(["gpgv", "--keyring", str(keyring), str(sig), str(sums)],
                      capture_output=True).returncode != 0:
        raise SystemExit(f"trial-host: {sums.name} is not signed by the Ubuntu cloud image key")
    line = next((x for x in sums.read_text().splitlines() if x.endswith(f" *{image.name}")), "")
    if not line:
        raise SystemExit(f"trial-host: {sums.name} has no line for {image.name}")
    if subprocess.run(["sha256sum", "-c", "-"], input=line + "\n", text=True, cwd=image.parent,
                      capture_output=True).returncode != 0:
        raise SystemExit(f"trial-host: {image.name} does not match its signed digest")


def ensure_ubuntu_image(release: str) -> Path:
    """Ubuntu's cloud image of a release, kept only after the chain from Debian's archive held:
    the key from `ubuntu-keyring` (apt checks Debian's signed Release files), the signature over
    SHA256SUMS, the digest of the file."""
    number = release.removeprefix("ubuntu-")
    img = HOME / "img" / release
    image = img / f"{release}-server-cloudimg-amd64.img"
    if image.exists():
        return image
    keys = HOME / "keyring-ubuntu"
    if not (keys / UBUNTU_KEYRING).exists():
        say("fetching Ubuntu's image key from Debian's archive (package ubuntu-keyring)")
        (HOME / "debs").mkdir(parents=True, exist_ok=True)
        run(["apt-get", "download", "-q", "ubuntu-keyring"], env=apt_env(), cwd=HOME / "debs",
            stdout=subprocess.DEVNULL)
        for deb in (HOME / "debs").glob("ubuntu-keyring_*.deb"):
            run(["dpkg-deb", "-x", str(deb), str(keys)])
    # The release's number is the directory; a file is in `incoming` until it has been verified.
    incoming = img / "incoming"
    shutil.rmtree(incoming, ignore_errors=True)
    incoming.mkdir(parents=True)
    say(f"fetching Ubuntu {number}'s cloud image and checking its signed checksum")
    for name in ("SHA256SUMS", "SHA256SUMS.gpg", image.name):
        run(["curl", "-fsSL", "-o", str(incoming / name),
             f"{UBUNTU_MIRROR}/{number}/release/{name}"])
    verify_image(incoming / image.name, incoming / "SHA256SUMS", incoming / "SHA256SUMS.gpg",
                 keys / UBUNTU_KEYRING)
    shutil.move(incoming / image.name, image)
    shutil.rmtree(incoming)
    return image


def make_seed() -> None:
    """The NoCloud seed a provider's data stands for: an ISO labelled cidata, made by bsdtar."""
    subs = {"HOSTNAME": state()["hostname"], "PROXY": PROXY_ADDR, "MAC": MAC,
            "KEY": path("id_ed25519.pub").read_text().strip()}
    with tempfile.TemporaryDirectory(prefix="trial-host-", dir=HOME) as tmp:
        stage = Path(tmp)
        for name in ("meta-data", "user-data", "network-config"):
            text = string.Template((HERE / "seed" / name).read_text()).substitute(subs)
            (stage / name).write_text(text)
        run([tool("bsdtar"), "--format", "iso9660", "--options", "iso9660:volume-id=cidata",
             "-cf", str(path("seed.iso")), "meta-data", "user-data", "network-config"],
            env=prog_env(), cwd=stage)


def install_ubuntu() -> None:
    """Ubuntu's own image is the system disk, grown to the size asked; the data disk is blank."""
    image = ensure_ubuntu_image(state()["os"])
    ensure_key()
    run([tool("qemu-img"), "convert", "-O", "qcow2", str(image), str(path("root.qcow2"))],
        env=prog_env())
    run([tool("qemu-img"), "resize", "-q", str(path("root.qcow2")), state()["root_size"]],
        env=prog_env())
    run([tool("qemu-img"), "create", "-q", "-f", "qcow2", str(path("data.qcow2")),
         state()["data_size"]], env=prog_env())
    make_seed()


# --- the machine --------------------------------------------------------------------------


def ensure_key() -> Path:
    key = path("id_ed25519")
    if not key.exists():
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "trial-host", "-f", str(key)])
    return key


def ssh_base() -> list[str]:
    return [
        "ssh",
        "-i",
        str(path("id_ed25519")),
        "-p",
        str(SSH_PORT),
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "UserKnownHostsFile=/dev/null",
        "-o",
        "LogLevel=ERROR",
        "-o",
        "BatchMode=yes",
        "root@127.0.0.1",
    ]


def write_ssh_config() -> None:
    path("ssh_config").write_text(
        "Host trial-host\n  HostName 127.0.0.1\n  User root\n"
        f"  Port {SSH_PORT}\n  IdentityFile {path('id_ed25519')}\n  IdentitiesOnly yes\n"
        "  StrictHostKeyChecking no\n  UserKnownHostsFile /dev/null\n  LogLevel ERROR\n"
    )


def seed_args() -> list[str]:
    """An Ubuntu machine boots with its seed disk attached, and told where cloud-init finds data."""
    if not path("seed.iso").exists():
        return []
    return ["-drive", f"file={path('seed.iso')},if=virtio,format=raw,readonly=on",
            "-smbios", "type=1,serial=ds=nocloud"]


def firmware_args() -> list[str]:
    """A UEFI machine: the q35 board with SMM that the Secure Boot firmware needs, its code read
    only and its variables writable, flash writes allowed only from the firmware itself."""
    if not path("ovmf_vars.fd").exists():
        return ["-machine", "pc"]
    return ["-machine", "q35,smm=on",
            "-global", "driver=cfi.pflash01,property=secure,value=on",
            "-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={path('ovmf_code.fd')}",
            "-drive", f"if=pflash,format=raw,unit=1,file={path('ovmf_vars.fd')}"]


def qemu_cmd(extra: list[str]) -> list[str]:
    allow = path("allow.txt")
    # A state's own names (`allow-extra.txt` under HOME, one `name  # why` per line) outlast the
    # restarts that rewrite allow.txt; the program's list is the product's, this file the trial's.
    extra_names = HOME / "allow-extra.txt"
    own = extra_names.read_text() if extra_names.exists() else ""
    allow.write_text("".join(f"{name}  # {why}\n" for name, why in ALLOW) + own)
    me = Path(__file__).resolve()
    proxy = f"cmd:{sys.executable} {me} proxy-stdio {path('proxy.log')} {allow}"
    if "," in proxy or " " in str(HOME):
        raise SystemExit("trial-host: the state directory must not contain spaces or commas")
    netdev = (
        f"user,id=n0,restrict=on,hostfwd=tcp:127.0.0.1:{SSH_PORT}-:22,"
        f"guestfwd=tcp:{PROXY_ADDR}-{proxy.replace(',', ',,')}"
    )
    return [
        tool("qemu-system-x86_64"),
        "-L",
        str(PREFIX / "usr/share/qemu"),
        "-L",
        str(PREFIX / "usr/share/seabios"),
        *firmware_args(),
        "-accel",
        "tcg,thread=multi,tb-size=2048",
        "-cpu",
        "max",
        "-smp",
        CPUS,
        "-m",
        MEMORY,
        "-drive",
        f"file={path('root.qcow2')},if=virtio,format=qcow2",
        "-drive",
        f"file={path('data.qcow2')},if=virtio,format=qcow2",
        "-netdev",
        netdev,
        "-device",
        f"virtio-net-pci,netdev=n0,mac={MAC}",
        *seed_args(),
        "-nodefaults",
        "-display",
        "none",
        "-serial",
        f"file:{path('serial.log')}",
        # A board's second port is the BMC's console (ttyS1): a role that sets it up has a device.
        "-serial",
        f"file:{path('serial1.log')}",
        "-monitor",
        f"unix:{path('monitor.sock')},server,nowait",
        "-pidfile",
        str(path("qemu.pid")),
        "-daemonize",
        *extra,
    ]


def install_system() -> None:
    """A fresh Debian 13 from the signed installer, preseeded; the root key is installed."""
    kernel, initrd = ensure_installer()
    key = ensure_key()
    iso = HOME / "img" / ISO_NAME
    with tempfile.TemporaryDirectory(prefix="trial-host-", dir=HOME) as tmp:
        stage = Path(tmp)
        subs = {
            "ROOTPW": secrets.token_hex(16),
            "PROXY": PROXY_ADDR,
            "HOSTNAME": state()["hostname"],
            "KEY": key.with_suffix(".pub").read_text().strip(),
        }
        for name in ("preseed.cfg", "late.sh"):
            text = string.Template((HERE / name).read_text()).substitute(subs)
            (stage / name).write_text(text)
        (stage / "late.sh").chmod(0o755)
        names = "\n".join(["preseed.cfg", "late.sh"]) + "\n"
        packed = subprocess.run(
            ["cpio", "-o", "-H", "newc", "--quiet"],
            input=names.encode(),
            cwd=stage,
            check=True,
            capture_output=True,
        ).stdout
        gz = subprocess.run(["gzip", "-9"], input=packed, check=True, capture_output=True).stdout
        combined = stage / "initrd.gz"
        combined.write_bytes(initrd.read_bytes() + gz)
        for disk, size in (("root.qcow2", "root_size"), ("data.qcow2", "data_size")):
            run([tool("qemu-img"), "create", "-q", "-f", "qcow2", str(path(disk)), state()[size]],
                env=prog_env())
        append = (
            f"auto=true priority=critical file=/preseed.cfg hostname={state()['hostname']} "
            "domain=example.org "
            "net.ifnames=0 console=ttyS0,115200n8"
        )
        cmd = qemu_cmd(
            [
                "-kernel", str(kernel), "-initrd", str(combined), "-append", append,
                "-cdrom", str(iso), "-no-reboot",
            ]
        )
        cmd.remove("-daemonize")
        started = time.monotonic()
        say("installing Debian 13 (emulated, this is the slow part); serial log: "
            f"{path('serial.log')}")
        proc = subprocess.Popen(cmd, env=prog_env())
        path("qemu.pid").write_text(str(proc.pid))
        try:
            code = proc.wait()
        except BaseException:
            proc.send_signal(signal.SIGTERM)
            raise
        finally:
            path("qemu.pid").unlink(missing_ok=True)
        if code != 0:
            raise SystemExit(f"trial-host: the installer's machine ended with status {code}")
        save_state(install_seconds=round(time.monotonic() - started))


def boot() -> None:
    if pid_alive():
        return
    path("serial.log").write_text("")
    path("serial1.log").write_text("")
    started = time.monotonic()
    run(qemu_cmd([]), env=prog_env())
    write_ssh_config()
    while time.monotonic() - started < 1800:
        # QEMU accepts the forwarded connection before the guest listens: the banner can hang.
        try:
            probe = subprocess.run(
                [*ssh_base(), "-o", "ConnectTimeout=5", "true"], capture_output=True, timeout=60
            )
        except subprocess.TimeoutExpired:
            continue
        if probe.returncode == 0:
            seconds = round(time.monotonic() - started)
            save_state(last_boot_to_ssh_seconds=seconds)
            say(f"ssh login after {seconds} s")
            return
        time.sleep(3)
    raise SystemExit(f"trial-host: no ssh login within 30 minutes; see {path('serial.log')}")


def monitor(command: str) -> None:
    with socket.socket(socket.AF_UNIX) as sock:
        sock.connect(str(path("monitor.sock")))
        sock.sendall(command.encode() + b"\n")
        time.sleep(0.5)


def stop() -> None:
    pid = pid_alive()
    if not pid:
        return
    monitor("system_powerdown")
    for _ in range(300):
        time.sleep(1)
        if not pid_alive():
            path("qemu.pid").unlink(missing_ok=True)
            return
    say("no clean power-off in five minutes; ending the machine's process by its pid")
    os.kill(pid, signal.SIGTERM)
    time.sleep(2)
    path("qemu.pid").unlink(missing_ok=True)


def snapshot_disks(action: str, name: str) -> None:
    flag = {"snapshot": "-c", "restore": "-a"}[action]
    for disk in ("root.qcow2", "data.qcow2"):
        if action == "snapshot":
            # A name taken again replaces the old snapshot; none of that name is no error.
            subprocess.run([tool("qemu-img"), "snapshot", "-d", name, str(path(disk))],
                           env=prog_env(), capture_output=True)
        run([tool("qemu-img"), "snapshot", flag, name, str(path(disk))], env=prog_env())
    snapshot_variables(action, name)


def snapshot_variables(action: str, name: str) -> None:
    """The variable store holds what the guest enrolled: a disk returned alone would disagree."""
    if path("ovmf_vars.fd").exists():
        kept = path(f"ovmf_vars.{name}.fd")
        if action == "snapshot":
            shutil.copyfile(path("ovmf_vars.fd"), kept)
        else:
            shutil.copyfile(kept, path("ovmf_vars.fd"))


def reshape() -> None:
    """Make the installed system the shape of Debian's cloud image (reshape.sh), then reboot."""
    key = path("id_ed25519.pub").read_text().strip()
    template = string.Template((HERE / "reshape.sh").read_text())
    script = template.safe_substitute(KEY=key, HOSTNAME=state()["hostname"])
    run([*ssh_base(), "sh", "-s"], input=script, text=True)
    stop()
    boot()
    run([*ssh_base(), "sh", "-s"], input=(HERE / "reshape-kernel.sh").read_text(), text=True)
    stop()
    boot()


def reshape_ubuntu() -> None:
    """The first boot is done; the file a provider adds goes in and the boot is done again."""
    run([*ssh_base(), "sh", "-s"], input=(HERE / "reshape-ubuntu.sh").read_text(), text=True)
    stop()
    boot()


def cmd_up(args: argparse.Namespace) -> None:
    if args.uefi and args.os not in UBUNTU:
        raise SystemExit("trial-host: --uefi is for the Ubuntu machines (Debian's installer is "
                         "preseeded for a BIOS machine)")
    ensure_programs()
    VM.mkdir(parents=True, exist_ok=True)
    if not path("root.qcow2").exists():
        save_state(hostname=args.hostname, data_size=args.data_size, root_size=args.root_size,
                   os=args.os, uefi=args.uefi)
        try:
            if args.os in UBUNTU:
                if args.uefi:
                    make_firmware(args.secure_boot)
                install_ubuntu()
                boot()
                reshape_ubuntu()
            else:
                install_system()
                boot()
                reshape()
        except BaseException:
            stop()
            for name in ("root.qcow2", "ovmf_code.fd", "ovmf_vars.fd"):
                path(name).unlink(missing_ok=True)
            raise
        stop()
        snapshot_disks("snapshot", "fresh")
        say(f"snapshot `fresh` taken: the system in the shape of {args.os}'s cloud image")
    boot()
    say(f"ready: `{shlex.join([sys.argv[0], 'ssh'])}` or ssh -F {path('ssh_config')} trial-host")


def cmd_ssh(args: argparse.Namespace) -> None:
    os.execvp("ssh", [*ssh_base(), *args.command])


def cmd_stop(_: argparse.Namespace) -> None:
    stop()
    say("stopped")


def cmd_snapshot(args: argparse.Namespace) -> None:
    ensure_programs()
    was_up = pid_alive() is not None
    stop()
    snapshot_disks("snapshot", args.name)
    say(f"snapshot `{args.name}` taken")
    if was_up:
        boot()


def cmd_restore(args: argparse.Namespace) -> None:
    ensure_programs()
    stop()
    snapshot_disks("restore", args.name)
    say(f"restored `{args.name}`")
    boot()


def cmd_destroy(_: argparse.Namespace) -> None:
    stop()
    if VM.exists():
        shutil.rmtree(VM)
    say("destroyed: the machine's directory is gone")


def cmd_status(_: argparse.Namespace) -> None:
    pid = pid_alive()
    print(json.dumps({"running": bool(pid), "pid": pid, "ssh_port": SSH_PORT} | state(), indent=2))


# --- the site and the store of a trial run ------------------------------------------------
#
# A run needs a site checkout that is clean and on `main`, and a store. Both are made here, by
# this code, as throwaway repositories under the trial state: no remote that leads anywhere
# (the store's has none of its own), nothing pushed from them, and no repository outside the
# state directory is written. What the store's init and the runs write into the site (the
# public halves) is committed here, with a subject that names what wrote it.

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_AUTHOR_NAME": "trial-host",
    "GIT_AUTHOR_EMAIL": "trial-host@example.org",
    "GIT_COMMITTER_NAME": "trial-host",
    "GIT_COMMITTER_EMAIL": "trial-host@example.org",
}
GIT_OPTS = ["-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]


def in_state(target: Path, root: Path) -> Path:
    """The real path of `target`, refused unless it lies strictly under `root` inside HOME."""
    real = target.resolve()
    if not real.is_relative_to(HOME.resolve()) or not real.is_relative_to(root.resolve()):
        raise SystemExit(f"trial-host: {target} is not under {root}; nothing was written there")
    if real == root.resolve():
        raise SystemExit(f"trial-host: {target} is {root} itself; name a repository below it")
    return real


def git(repo: Path, *args: str, root: Path = SITE, **kw) -> subprocess.CompletedProcess:
    repo = in_state(repo, root)
    return run(["git", "-C", str(repo), *GIT_OPTS, *args], env=os.environ | GIT_ENV, **kw)


def site_state() -> dict:
    """Which site a run uses; kept beside the site, so that `destroy` of the machine keeps it."""
    try:
        return json.loads((SITE / "state.json").read_text())
    except FileNotFoundError:
        return {}


def site_repo() -> Path:
    name = site_state().get("site_repo")
    if not name:
        raise SystemExit("trial-host: no site yet; make one with `site --from REPO`")
    return Path(name)


def site_dir() -> Path:
    return site_repo() / site_state()["site_dir"]


def commit_site(subject: str) -> None:
    """Commit what the repository holds changed, if anything; the subject says what wrote it."""
    repo = site_repo()
    git(repo, "add", "-A")
    if git(repo, "status", "--porcelain", capture_output=True, text=True).stdout.strip():
        git(repo, "commit", "-q", "-m", subject)
        say(f"committed in the trial site: {subject}")


def cmd_site(args: argparse.Namespace) -> None:
    """A new repository on `main` holding the tree of one commit of a site repository."""
    source = Path(args.source).resolve()
    sha = run(["git", "-C", str(source), "rev-parse", "--verify", f"{args.commit}^{{commit}}"],
              capture_output=True, text=True).stdout.strip()
    target = in_state(SITE / args.name, SITE)
    if target.exists():
        # The store binds to this repository's root commit: replacing it strands every secret
        # the earlier runs made, and the public halves committed in it are gone with it.
        raise SystemExit(f"trial-host: {target} exists; make another with --name, or remove it "
                         "yourself where its store is thrown away too")
    target.mkdir(parents=True)
    git(target, "init", "-q", "-b", "main")
    tree = subprocess.run(["git", "-C", str(source), "archive", "--format=tar", sha],
                          check=True, capture_output=True).stdout
    with tempfile.TemporaryFile() as fh:
        fh.write(tree)
        fh.seek(0)
        with tarfile.open(fileobj=fh) as tar:
            tar.extractall(target, filter="data")
    if not (target / args.site_dir / "site.yml").exists():
        raise SystemExit(f"trial-host: the tree at {sha} has no {args.site_dir}/site.yml")
    (SITE / "state.json").write_text(
        json.dumps({"site_repo": str(target), "site_dir": args.site_dir, "site_commit": sha})
    )
    git(target, "add", "-A")
    git(target, "commit", "-q", "-m", f"trial site: the tree of commit {sha}")
    say(f"site made from commit {sha}; site directory {target / args.site_dir}")


def write_shim() -> None:
    SHIM.mkdir(parents=True, exist_ok=True)
    shim = SHIM / "ssh"
    text = string.Template((HERE / "ssh-shim.sh").read_text()).safe_substitute(
        ADDRESS=TRIAL_ADDRESS, PORT=str(SSH_PORT)
    )
    shim.write_text(text)
    shim.chmod(0o755)


def product_env() -> dict:
    write_shim()
    bin_dir = Path(os.environ.get("TRIAL_HOST_FUNDAMENT_BIN", HOME / "bin"))
    return os.environ | {"PATH": f"{SHIM}:{bin_dir}:{os.environ['PATH']}"}


def fundament(*args: str, capture: bool = False) -> subprocess.CompletedProcess:
    """The installed product on the trial site: `fundament --other-release CMD --site D ...`."""
    cmd = ["fundament", "--other-release", args[0], "--site", str(site_dir()), *args[1:]]
    return subprocess.run(cmd, env=product_env(), capture_output=capture, text=True)


def cmd_fundament(args: argparse.Namespace) -> None:
    """Run the product on the trial site, then commit what it wrote into the site."""
    commit_site("trial: left in the site before the run")
    result = fundament(*args.args)
    commit_site(f"trial: public halves written by `fundament {' '.join(args.args[:3])}`")
    raise SystemExit(result.returncode)


def cmd_store(args: argparse.Namespace) -> None:
    """A throwaway store, with a bare remote of its own under the trial state, and the
    generate slots a run on the trial machine reads before its phase 0 makes the rest."""
    if not STORE_REMOTE.exists():
        run(["git", "init", "-q", "--bare", "-b", "main", str(in_state(STORE_REMOTE, HOME))],
            env=os.environ | GIT_ENV)
    first = fundament("secret", "init-store", "--remote", str(STORE_REMOTE))
    if first.returncode not in (0, 2):
        raise SystemExit(first.returncode)
    listing = fundament("secret", "slots", capture=True).stdout.splitlines()
    for line in listing:
        ref, *fields = line.split()
        gate = next((f[5:] for f in fields if f.startswith("gate=")), "")
        if gate == "generate" and any(ref.startswith(p) for p in args.prefix):
            if fundament("secret", "exists", ref).returncode == 0:
                continue
            # The site's tree carries the halves of the real store; this store makes its own.
            public = next((f[7:] for f in fields if f.startswith("public=")), "")
            if public and Path(public).exists():
                in_state(Path(public), SITE).unlink()
            if fundament("secret", "init", ref).returncode != 0:
                raise SystemExit(f"trial-host: `secret init {ref}` failed")
    commit_site("trial: the real store's public halves replaced by those `secret init` wrote")


def cmd_inject_key(_: argparse.Namespace) -> None:
    """What the provider's order does: the site's automation key becomes root's on the machine."""
    half = (site_dir() / "public/site/automation-key.pub").read_text().strip()
    script = (
        f"grep -qxF {shlex.quote(half)} /root/.ssh/authorized_keys || "
        f"echo {shlex.quote(half)} >> /root/.ssh/authorized_keys\n"
    )
    run([*ssh_base(), "sh", "-s"], input=script, text=True)
    say("the site's automation key is root's on the machine")


def cmd_guest_proxy(_: argparse.Namespace) -> None:
    """The proxy for what a play fetches inside the machine's containers, as late.sh does for
    the machine: its guests have no route but the machine's NAT, and the one forward out of it is
    the proxy, so without these lines a guest's apt waits until ssh gives up."""
    lines = "".join(f"{var}=http://{PROXY_ADDR}/\n"
                    for var in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"))
    lines += "no_proxy=localhost,127.0.0.1\n"
    apt = f'Acquire::http::Proxy "http://{PROXY_ADDR}/";\nAcquire::https::Proxy "http://{PROXY_ADDR}/";\n'
    listing = run([*ssh_base(), "pct list"], capture_output=True, text=True).stdout.splitlines()[1:]
    for row in listing:
        vmid, status = row.split()[:2]
        if status != "running":
            say(f"container {vmid} is {status}: left alone")
            continue
        script = (
            "grep -q '^http_proxy=' /etc/environment || "
            f"printf %s {shlex.quote(lines)} >> /etc/environment\n"
            f"printf %s {shlex.quote(apt)} > /etc/apt/apt.conf.d/90trial-proxy\n"
        )
        run([*ssh_base(), f"pct exec {vmid} -- sh -s"], input=script, text=True)
        say(f"container {vmid}: the egress proxy is its apt's and its environment's")


def cmd_ldap_client(args: argparse.Namespace) -> None:
    """A throwaway directory client certificate and key per host, for a stop slot a run
    reads and a site's provider issues: made by openssl for this run, never printed."""
    for host in args.hosts:
        ref = f"host/{host}/ldap-client"
        if fundament("secret", "exists", ref).returncode == 0:
            continue
        with tempfile.TemporaryDirectory(prefix="ldap-", dir=HOME) as tmp:
            key, cert = Path(tmp) / "key.pem", Path(tmp) / "cert.pem"
            run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                 "-nodes", "-days", "2", "-subj", f"/CN={host}.example.org",
                 "-keyout", str(key), "-out", str(cert)], capture_output=True)
            record = Path(tmp) / "record.json"
            record.write_text(
                json.dumps({"certificate": cert.read_text(), "key": key.read_text()})
            )
            put = fundament("secret", "put", ref, "--from-file", str(record), capture=True)
            if put.returncode != 0:
                raise SystemExit(f"trial-host: put {ref} failed: {put.stderr.strip()[:200]}")
        say(f"{ref}: a throwaway certificate and key are in the store")


def cmd_install_product(_: argparse.Namespace) -> None:
    """The product of this checkout as a uv tool under the trial state, and nowhere else: both
    uv's tool directory and its bin directory are set, so the account's own installed tool and
    ~/.local/bin are never touched."""
    root = HERE.parent.parent
    tools, bins = HOME / "uv-tools", HOME / "bin"
    run(["make", "-C", str(root), "wheels"], stdout=subprocess.DEVNULL)
    dist = root / "dist"
    interpreter = (root / ".python-version").read_text().strip()
    env = os.environ | {"UV_TOOL_DIR": str(tools), "UV_TOOL_BIN_DIR": str(bins)}
    run(["uv", "tool", "install", "--force", "--reinstall", "--python", interpreter,
         "--no-python-downloads", "--find-links", str(dist),
         "--constraints", str(dist / "constraints.txt"),
         "--with", str(next(dist.glob("fundament_intake-*.whl"))),
         "--with", str(next(dist.glob("fundament_iso-*.whl"))),
         f"{next(dist.glob('fundament_cli-*.whl'))}[docs]"], env=env)
    say(f"installed: {bins / 'fundament'}")


# --- the filtering proxy, one process per connection ---------------------------------------


def dial(host: str, port: int) -> socket.socket:
    """IPv4 only: the host has no IPv6 route out, and each refused AAAA costs a second."""
    last: OSError | None = None
    # Three connections to one name at once (a vendor installer's parallel git fetches) were
    # refused now and then: try again before the guest sees a 502.
    for attempt in range(3):
        try:
            for *_, addr in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
                try:
                    return socket.create_connection(addr, timeout=30)
                except OSError as err:
                    last = err
        except OSError as err:
            last = err
        time.sleep(1 + attempt)
    raise last or OSError(f"no address for {host}")


def allowed(host: str, port: int, allow: list[str]) -> bool:
    host = host.lower().rstrip(".")
    return port in (80, 443) and any(
        host == a or (a.startswith(".") and host.endswith(a)) or host == a.lstrip(".")
        for a in allow
    )


class Proxy(BaseHTTPRequestHandler):
    """Speaks HTTP proxy on stdin and stdout; QEMU starts one per guest connection."""

    protocol_version = "HTTP/1.1"
    log_file = Path()
    allow: list[str] = []

    def setup(self) -> None:
        self.rfile = os.fdopen(0, "rb", closefd=False)
        self.wfile = os.fdopen(1, "wb", buffering=0, closefd=False)

    def finish(self) -> None:
        pass

    def log_message(self, *_: object) -> None:
        pass

    def note(self, verdict: str, what: str) -> None:
        with self.log_file.open("a") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} {verdict} {what}\n")

    def refuse(self, what: str) -> None:
        self.note("DENY", what)
        self.send_error(403, "not on the allow list")
        self.close_connection = True

    def do_CONNECT(self) -> None:
        host, _, port = self.path.rpartition(":")
        if not allowed(host, int(port or 0), self.allow):
            return self.refuse(f"CONNECT {self.path}")
        self.note("ALLOW", f"CONNECT {self.path}")
        try:
            upstream = dial(host, int(port))
        except OSError as err:
            self.note("FAIL", f"CONNECT {self.path}: {err}")
            self.send_error(502)
            self.close_connection = True
            return
        self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        with upstream:
            while True:
                ready, _, _ = select.select([0, upstream], [], [])
                if 0 in ready:
                    data = os.read(0, 65536)
                    if not data:
                        break
                    upstream.sendall(data)
                if upstream in ready:
                    data = upstream.recv(65536)
                    if not data:
                        break
                    self.wfile.write(data)
        self.close_connection = True

    def forward(self) -> None:
        url = urlsplit(self.path)
        host, port = url.hostname or "", url.port or 80
        if url.scheme != "http" or not allowed(host, port, self.allow):
            return self.refuse(f"{self.command} {self.path}")
        self.note("ALLOW", f"{self.command} {self.path}")
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        skip = {"proxy-connection", "connection", "keep-alive", "te", "upgrade"}
        headers = {k: v for k, v in self.headers.items() if k.lower() not in skip}
        conn = http_client.HTTPConnection(host, port, timeout=60)
        try:
            conn.sock = dial(host, port)
            conn.request(
                self.command, (url.path or "/") + (f"?{url.query}" if url.query else ""),
                body, headers | {"Connection": "close"},
            )
            resp = conn.getresponse()
        except OSError as err:
            self.note("FAIL", f"CONNECT {self.path}: {err}")
            self.send_error(502)
            self.close_connection = True
            return
        self.send_response_only(resp.status, resp.reason)
        known = resp.getheader("Content-Length") is not None or self.command == "HEAD"
        for key, value in resp.getheaders():
            if key.lower() not in {"connection", "transfer-encoding", "keep-alive"}:
                self.send_header(key, value)
        self.send_header("Connection", "keep-alive" if known else "close")
        self.end_headers()
        if self.command != "HEAD":
            while chunk := resp.read(65536):
                self.wfile.write(chunk)
        conn.close()
        self.close_connection = not known

    do_GET = do_HEAD = do_POST = forward


def cmd_proxy_stdio(args: argparse.Namespace) -> None:
    Proxy.log_file = Path(args.log)
    text = Path(args.allow).read_text().splitlines()
    lines = (line.split("#")[0].strip().lower() for line in text)
    Proxy.allow = [line for line in lines if line]
    try:
        Proxy(None, ("guest", 0), None)  # type: ignore[arg-type]
    except (BrokenPipeError, ConnectionResetError):
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(required=True, dest="cmd")
    up = sub.add_parser("up", help="make the machine if there is none, start it, wait for ssh")
    up.add_argument("--root-size", default=ROOT_SIZE_DEFAULT, help="the system disk (sparse)")
    up.add_argument("--data-size", default=DATA_SIZE_DEFAULT,
                    help="the second disk, the data volume a host has (when it is made)")
    up.add_argument("--os", default=OS_DEFAULT, choices=(OS_DEFAULT, *UBUNTU),
                    help="the system (when it is made)")
    up.add_argument("--uefi", action="store_true",
                    help="a UEFI machine (OVMF, a variable store of its own); BIOS is the default "
                         "(when it is made)")
    up.add_argument("--secure-boot", default="on", choices=tuple(OVMF_VARS),
                    help="with --uefi: on is Secure Boot enabled with the vendor keys, setup the "
                         "empty variable store (when it is made)")
    up.add_argument("--hostname", default="trial-host",
                    help="the name a provider would set on the machine (when it is made)")
    ssh = sub.add_parser("ssh", help="run a command on the machine, or a shell")
    ssh.add_argument("command", nargs="*")
    sub.add_parser("stop", help="power the machine off cleanly")
    for name, text in (("snapshot", "stop, take a named snapshot of both disks, start"),
                       ("restore", "stop, return both disks to a snapshot, start")):
        one = sub.add_parser(name, help=text)
        one.add_argument("name")
    sub.add_parser("destroy", help="stop the machine and remove its directory")
    sub.add_parser("status", help="print the machine's state and the measured times")
    site = sub.add_parser("site", help="make the trial site: a new repository from a commit")
    site.add_argument("--from", dest="source", required=True, help="the site repository to read")
    site.add_argument("--commit", default="agent/main")
    site.add_argument("--site-dir", default="main", help="the site's directory in the tree")
    site.add_argument("--name", default="site")
    store = sub.add_parser("store", help="make the trial store and fill its generate slots")
    store.add_argument("--prefix", action="append", default=["site/", "account/", "host/"],
                       help="refs to initialise first (repeatable)")
    fund = sub.add_parser("fundament", help="run the product on the trial site, commit its halves")
    fund.add_argument("args", nargs=argparse.REMAINDER)
    ldap = sub.add_parser("ldap-client", help="put throwaway directory client records in the store")
    ldap.add_argument("hosts", nargs="+")
    sub.add_parser("install-product", help="install this checkout's product under the trial state")
    sub.add_parser("guest-proxy", help="give the machine's running containers the egress proxy")
    sub.add_parser("inject-key", help="make the site's automation key root's on the machine")
    stdio = sub.add_parser("proxy-stdio", help=argparse.SUPPRESS)
    stdio.add_argument("log")
    stdio.add_argument("allow")
    args = parser.parse_args()
    handler = {
        "up": cmd_up, "ssh": cmd_ssh, "stop": cmd_stop, "snapshot": cmd_snapshot,
        "restore": cmd_restore, "destroy": cmd_destroy, "status": cmd_status,
        "proxy-stdio": cmd_proxy_stdio, "site": cmd_site, "store": cmd_store,
        "fundament": cmd_fundament, "inject-key": cmd_inject_key, "ldap-client": cmd_ldap_client,
        "install-product": cmd_install_product, "guest-proxy": cmd_guest_proxy,
    }[args.cmd]
    handler(args)


if __name__ == "__main__":
    main()
