"""`fundament iso build` and `fundament iso usb`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fundament_cli.programs import own_tool_refusal
from fundament_secrets.errors import SettingsError
from fundament_secrets.site import add_site_option, site_directory

from .build import LAYOUTS, BuildError, build
from .usb import write_usb


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament iso", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("build", help="build the site's autoinstall ISO")
    make.add_argument("--layout", choices=sorted(LAYOUTS), default="bare-metal",
                      help="bare-metal (LUKS, LVM) or vm (plain ext4)")
    make.add_argument("--keyboard", default="us", help="the keyboard layout")
    make.add_argument("--release", help="the Ubuntu release of the medium, as 26.04; without "
                      "it the site's only one, else that of its default_os")
    stick = sub.add_parser("usb", help="write a built ISO to a USB stick")
    stick.add_argument("iso", type=Path, nargs="?", help="the image; none lists the built ones")
    add_site_option(parser, make)
    args = parser.parse_args(argv)
    if args.command == "usb":
        if args.site is not None:
            parser.error("usb takes no site")
        return write_usb(args.iso)
    if refusal := own_tool_refusal():  # `build` opens the store; `usb` above does not
        print(f"fundament iso: build: refused: {refusal}", file=sys.stderr)
        return 2
    try:
        site = site_directory(args.site)
    except SettingsError as exc:
        parser.error(str(exc))
    try:
        build(site, args.layout, args.keyboard, args.release)
    except BuildError as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return 1
    return 0
