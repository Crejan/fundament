"""`fundament iso build` and `fundament iso usb`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .build import LAYOUTS, BuildError, build
from .usb import write_usb


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament iso", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("build", help="build the site's autoinstall ISO")
    make.add_argument("--site", type=Path, required=True, help="the site directory")
    make.add_argument("--layout", choices=sorted(LAYOUTS), default="bare-metal",
                      help="bare-metal (LUKS, LVM) or vm (plain ext4)")
    make.add_argument("--keyboard", default="us", help="the keyboard layout")
    stick = sub.add_parser("usb", help="write a built ISO to a USB stick")
    stick.add_argument("iso", type=Path, nargs="?", help="the image; none lists the built ones")
    args = parser.parse_args(argv)
    if args.command == "usb":
        return write_usb(args.iso)
    try:
        build(args.site, args.layout, args.keyboard)
    except BuildError as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return 1
    return 0
