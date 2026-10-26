"""Address arithmetic: an address is (segment, index), the network is the site's binding."""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable

IPv4 = ipaddress.IPv4Address
IPv6 = ipaddress.IPv6Address


def host_address(network: ipaddress.IPv4Network, index: int, where: str) -> IPv4:
    """The address `index` places above the network address. Index 1 is the
    first host address; 0 is the network address and the last index the
    broadcast, both refused."""
    if isinstance(index, bool) or not isinstance(index, int):
        raise ValueError(f"{where}: index {index!r} is not an integer")
    if index < 1:
        raise ValueError(f"{where}: index {index} is the network address of {network}")
    if index >= network.num_addresses - 1:
        raise ValueError(f"{where}: index {index} is at or past the broadcast of {network}")
    return network.network_address + index


def hex_octet_address6(address: IPv4, network6: ipaddress.IPv6Network, where: str) -> IPv6:
    """The IPv6 address beside an IPv4 one: the last IPv4 octet written as the
    hex digits of the interface id (.66 is ::66). The rule needs a network of
    /24 or longer, or two indices share an octet; the loader checks that."""
    octet = int(str(address).rsplit(".", 1)[1])
    result = network6.network_address + int(str(octet), 16)
    if result not in network6:
        raise ValueError(f"{where}: ::{octet} is outside {network6}")
    return result


def interface_address6(network6: ipaddress.IPv6Network, interface_id: str, where: str) -> IPv6:
    """An explicit interface id (`::a`) on the IPv6 network."""
    try:
        iid = int(ipaddress.IPv6Address(interface_id))
    except ValueError as exc:
        raise ValueError(f"{where}: ipv6 {interface_id!r} is not an interface id like ::a") from exc
    if iid < 1 or iid >= network6.num_addresses:
        raise ValueError(f"{where}: ipv6 {interface_id} is outside {network6}")
    return network6.network_address + iid


def pool_ranges(network: ipaddress.IPv4Network, gaps: Iterable[int]) -> list[tuple[str, str]]:
    """Every host index of the network but the gaps, as (first, last) ranges;
    adjacent gaps merge, so a pool may be several ranges."""
    gaps = set(gaps)
    last = network.num_addresses - 2
    ranges, start = [], None
    for index in range(1, last + 2):
        inside = index <= last and index not in gaps
        if inside and start is None:
            start = index
        elif not inside and start is not None:
            ranges.append((str(network.network_address + start),
                           str(network.network_address + index - 1)))
            start = None
    return ranges
