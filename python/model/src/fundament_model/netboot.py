"""What the boot service and the BMC actions derive: the MACs a machine network-boots from,
the machines that may land on the boot service, the installer media and the consoles
(enroll/pxe-and-autoinstall.md 3.2, enroll/bmc.md). Pure queries over a loaded site."""

from __future__ import annotations

import re

from .entities import BMC_INTERFACE, MANAGED, Host, Image, Interface, Service, Site
from .errors import ModelError
from .hostnet import in_use
from .query import endpoint_segments, expand_classes, providers
from .resolve import host_addresses, site_addresses

_UART = re.compile(r"ttyS([0-9]+)(?:,.*)?")
# Installers come up with the board's own UART speed; a console row may state another.
_DEFAULT_SPEED = "115200n8"
# The release names the medium's directory on the boot service, and the user-data compares it.
_UBUNTU_RELEASE = re.compile(r"[0-9]{2}\.[0-9]{2}")


def provided(site: Site, host: str, type_name: str) -> list[Service]:
    """The services of a type the host provides."""
    return [s for s in site.services.values()
            if s.type == type_name and host in providers(site, s.name)]


def _pxe_segments(site: Site) -> set[str]:
    addrs = site_addresses(site)
    out: set[str] = set()
    for svc in site.services.values():
        if svc.type != "pxe":
            continue
        for ep in svc.endpoints:
            for host in providers(site, svc.name):
                out.update(endpoint_segments(addrs, ep, host))
    return out


def _physical(table: dict[str, Interface], iface: Interface) -> list[Interface]:
    """An attachment's interface down to what carries a MAC: a bond with its members, a vlan's
    parent, a bridge's ports."""
    if iface.type == "vlan" and iface.parent in table:
        return _physical(table, table[iface.parent])
    if iface.type == "bridge":
        ports = [i for i in table.values() if i.bridge == iface.name]
        return [p for port in ports for p in _physical(table, port)]
    return [iface, *(table[m] for m in iface.members if m in table)]


def _guests(site: Site, h: Host) -> bool:
    cat = site.catalogue
    return any(cat.classes[c].guests for c in expand_classes(cat, h.classes) if c in cat.classes)


def boot_set(site: Site, host: str) -> list[str]:
    """The MACs the boot service knows a host by, lowercase, in interface order: the uplink
    (the flagged interface, else the one on a booting segment) with a bond's members; on a
    hypervisor every OS port in use, or every OS port where its network is not managed. A
    swapped add-in card changes nothing; the BMC's NIC never boots the host."""
    h = site.hosts[host]
    addrs = host_addresses(site_addresses(site), host)
    booting = _pxe_segments(site)
    table = {i.name: i for i in h.interfaces or ()}
    macs = [a.mac for a in addrs if not table and a.segment in booting and a.mac]
    uplinks = [i for i in table.values() if i.uplink]
    if not uplinks:
        uplinks = [table[a.interface] for a in addrs
                   if a.segment in booting and a.interface in table]
    macs += [i.mac for u in uplinks for i in _physical(table, u) if i.mac]
    if _guests(site, h):
        used = in_use(h, site_addresses(site)) if h.network_managed else set(table)
        macs += [i.mac for i in table.values() if i.mac and i.name in used
                 and i.name != BMC_INTERFACE and i.type == "ethernet"]
    return list(dict.fromkeys(m.lower() for m in macs if m))


def boot_hosts(site: Site) -> list[str]:
    """The machines that may land on the boot service."""
    return sorted(
        name for name, h in site.hosts.items()
        if h.kind == "machine" and not h.parked
        and MANAGED in expand_classes(site.catalogue, h.classes))


def known_macs(site: Site) -> dict[str, str]:
    """MAC -> host over the machines; one MAC on two hosts is an error naming both."""
    known: dict[str, str] = {}
    problems = []
    for host in boot_hosts(site):
        for mac in boot_set(site, host):
            other = known.setdefault(mac, host)
            if other != host:
                problems.append(f"MAC {mac} is {other} and {host}")
    if problems:
        raise ModelError(problems)
    return dict(sorted(known.items()))


def uncovered(site: Site, exempt: list[str]) -> list[str]:
    """The machines with no known MAC, minus the exempt: a known machine that would rescue."""
    have = set(known_macs(site).values())
    return [h for h in boot_hosts(site) if h not in have and h not in exempt]


def _isos(site: Site, family: str | None = None, variant: str | None = None) -> list[Image]:
    defs = site.catalogue.os_definitions
    return [i for i in site.virt.images.values() if i.kind == "iso" and i.os in defs and i.version
            and (family is None or defs[i.os].family == family)
            and (variant is None or defs[i.os].variant == variant)]


def medium_release(site: Site, image: Image) -> str:
    return site.catalogue.os_definitions[image.os].release


def installer_media(site: Site) -> list[Image]:
    """The autoinstall media, oldest release first: the iso images of family ubuntu, one per
    release."""
    releases: dict[str, list[Image]] = {}
    for image in _isos(site, family="ubuntu"):
        releases.setdefault(medium_release(site, image), []).append(image)
    problems = []
    for release, images in sorted(releases.items()):
        names = ", ".join(sorted(i.name for i in images))
        if not _UBUNTU_RELEASE.fullmatch(release):
            problems.append(f"images {names}: the OS states release {release!r}; the boot "
                            "service takes an Ubuntu release as YY.MM")
        if len(images) > 1:
            problems.append(f"images {names}: the boot service serves one medium per Ubuntu "
                            f"release; keep one for {release}")
    if problems:
        raise ModelError(problems)
    return [releases[r][0] for r in sorted(releases)]


def default_medium(site: Site) -> Image | None:
    """The medium meant where nothing names one: the only one, else that of the site's
    `default_os`."""
    media = installer_media(site)
    if len(media) == 1:
        return media[0]
    return next((m for m in media if m.os == site.info.default_os), None)


def hypervisor_image(site: Site) -> Image | None:
    """The hypervisor installer's medium: the one iso image of an OS of variant proxmox."""
    found = _isos(site, variant="proxmox")
    if len(found) > 1:
        raise ModelError([f"images {', '.join(sorted(i.name for i in found))}: the boot service "
                          "serves one release of the hypervisor installer; keep one"])
    return found[0] if found else None


def installable(site: Site, hosts: list[str]) -> dict[str, str]:
    """Host -> the release of the medium that installs it: a machine's medium follows its
    `os`."""
    media = {m.os: medium_release(site, m) for m in installer_media(site)}
    return {h: media[site.hosts[h].os] for h in hosts if site.hosts[h].os in media}


def _serial_consoles(site: Site) -> list[str]:
    consoles: set[str] = set()
    for host in boot_hosts(site):
        hw = site.catalogue.hardware.get(site.hosts[host].hardware or "")
        if hw is not None:
            consoles.update(c for c in hw.consoles if _UART.fullmatch(c))
    return sorted(consoles)


def kernel_consoles(site: Site) -> str:
    """One menu boots every board, so it names every board's UART, tty0 first; the last
    becomes /dev/console and takes input, all get output."""
    args = ["console=tty0"]
    for console in _serial_consoles(site):
        args.append(f"console={console}" if "," in console
                    else f"console={console},{_DEFAULT_SPEED}")
    return " ".join(args)


def serial_units(site: Site) -> list[str]:
    """The GRUB serial units of every board's UART: GRUB drives only the ones it is told."""
    found = {int(_UART.fullmatch(c)[1]) for c in _serial_consoles(site)}
    return [str(u) for u in sorted(found)]


def served_address(site: Site, host: str, svc: Service) -> str | None:
    """The bare address GRUB, iPXE and HTTP Boot name: never a CIDR."""
    addrs = site_addresses(site)
    http = next((e for e in svc.endpoints if e.name == "http"), None)
    if http is None:
        return None
    segments = endpoint_segments(addrs, http, host)
    return next((a.address for a in host_addresses(addrs, host) if a.segment in segments), None)


def served_networks(site: Site, host: str, svc: Service) -> list[str]:
    """The network address of each segment proxy-DHCP answers on."""
    addrs = site_addresses(site)
    http = next((e for e in svc.endpoints if e.name == "http"), None)
    if http is None:
        return []
    return [str(site.segments[s].prefix.network_address)
            for s in endpoint_segments(addrs, http, host) if site.segments[s].prefix is not None]


def bmc_redfish(site: Site, host: str) -> bool:
    """A host whose BMC speaks Redfish and holds an address; an AMT board is set at its own
    setup screen."""
    hw = site.catalogue.hardware.get(site.hosts[host].hardware or "")
    return bool(hw and hw.bmc and hw.bmc.get("protocol") == "redfish"
                and bmc_address(site, host))


def bmc_address(site: Site, host: str) -> str | None:
    """The address of the host's attachment on its BMC interface."""
    return next((a.address for a in site_addresses(site)
                 if a.owner == host and a.interface == BMC_INTERFACE and not a.retired), None)
