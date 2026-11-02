"""Write a built autoinstall ISO to a USB stick, after a typed confirmation."""

from __future__ import annotations

import json
import platform
import plistlib
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from .paths import output_dir


def get_removable_drives_macos() -> list[dict]:
    """Get list of removable drives on macOS."""
    result = subprocess.run(
        ["diskutil", "list", "-plist", "external", "physical"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return []

    try:
        plist = plistlib.loads(result.stdout.encode())
    except Exception:
        return []

    drives = []
    for disk_id in plist.get("AllDisksAndPartitions", []):
        device = f"/dev/{disk_id.get('DeviceIdentifier', '')}"
        size_bytes = disk_id.get("Size", 0)
        size_gb = size_bytes / (1024**3)

        info_result = subprocess.run(
            ["diskutil", "info", device],
            capture_output=True,
            text=True,
        )
        name = "Unknown"
        volume_label = ""
        for line in info_result.stdout.splitlines():
            if "Media Name:" in line:
                name = line.split(":", 1)[1].strip()
            elif "Volume Name:" in line:
                volume_label = line.split(":", 1)[1].strip()

        # Also check partitions for volume labels
        for partition in disk_id.get("Partitions", []):
            part_id = partition.get("DeviceIdentifier", "")
            if part_id:
                part_info = subprocess.run(
                    ["diskutil", "info", f"/dev/{part_id}"],
                    capture_output=True,
                    text=True,
                )
                for line in part_info.stdout.splitlines():
                    if "Volume Name:" in line:
                        label = line.split(":", 1)[1].strip()
                        if label and label not in ("Not applicable", ""):
                            volume_label = label
                            break

        raw_device = device.replace("/dev/disk", "/dev/rdisk")

        drives.append({
            "device": device,
            "raw_device": raw_device,
            "name": name,
            "volume_label": volume_label,
            "size_bytes": size_bytes,
            "size_human": f"{size_gb:.1f} GB",
        })

    return drives


def get_removable_drives_linux() -> list[dict]:
    """Get list of removable drives on Linux."""
    result = subprocess.run(
        ["lsblk", "-J", "-o", "NAME,SIZE,RM,TYPE,MOUNTPOINT,MODEL,LABEL"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return []

    try:
        data = json.loads(result.stdout)
    except Exception:
        return []

    drives = []
    for device in data.get("blockdevices", []):
        if device.get("type") != "disk" or device.get("rm") not in ("1", True):
            continue

        name = device.get("model", "Unknown") or "Unknown"
        dev_path = f"/dev/{device.get('name')}"
        size_str = device.get("size", "0")

        # Check partitions for volume labels
        volume_label = ""
        for child in device.get("children", []):
            label = child.get("label", "")
            if label:
                volume_label = label
                break

        drives.append({
            "device": dev_path,
            "raw_device": dev_path,
            "name": name.strip(),
            "volume_label": volume_label,
            "size_bytes": 0,
            "size_human": size_str,
        })

    return drives


def get_removable_drives() -> list[dict]:
    """Get list of removable drives based on OS."""
    system = platform.system()
    if system == "Darwin":
        return get_removable_drives_macos()
    elif system == "Linux":
        return get_removable_drives_linux()
    else:
        print(f"[!] Unsupported OS: {system}")
        return []


def unmount_drive(device: str) -> bool:
    """Unmount all partitions on a drive."""
    system = platform.system()
    if system == "Darwin":
        # First try to unmount normally
        subprocess.run(
            ["diskutil", "unmountDisk", device],
            capture_output=True,
            text=True,
        )
        time.sleep(1)

        # Then force unmount to be sure
        result = subprocess.run(
            ["diskutil", "unmountDisk", "force", device],
            capture_output=True,
            text=True,
        )
        time.sleep(2)  # Give macOS more time to release the device
        return result.returncode == 0
    elif system == "Linux":
        listed = subprocess.run(["lsblk", "-ln", "-o", "MOUNTPOINT", device],
                                capture_output=True, text=True)
        points = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
        results = [subprocess.run(["sudo", "umount", p]).returncode for p in points]
        time.sleep(0.5)
        return listed.returncode == 0 and not any(results)
    return False


def write_iso_to_device(iso_path: Path, device: str) -> bool:
    """Write ISO to device using dd."""
    iso_size = iso_path.stat().st_size

    print(f"[*] Writing {iso_path.name} to {device}...")
    print(f"    ISO size: {iso_size / (1024**3):.2f} GB")
    print()

    # Use dd with status=progress for real-time feedback
    # 1 MiB is more stable than 4 on some USB drives; BSD and GNU spell it differently.
    # Writing a raw device requires root.
    cmd = [
        "sudo", "dd",
        f"if={iso_path}",
        f"of={device}",
        "bs=1m" if platform.system() == "Darwin" else "bs=1M",
        "status=progress",
    ]

    try:
        result = subprocess.run(cmd)
        if result.returncode != 0:
            print("[!] dd failed")
            return False

        print()
        print("[*] Syncing...")
        subprocess.run(["sync"], check=True)
        time.sleep(2)  # Give OS time to flush buffers
        subprocess.run(["sync"], check=True)
        return True

    except Exception as e:
        print(f"[!] Error writing to device: {e}")
        return False


def select_iso() -> Path:
    """Pick among the built images, newest first: a source ISO only installs by hand."""
    target = output_dir()
    images = sorted(target.glob("*.iso"), key=lambda p: p.stat().st_mtime, reverse=True) \
        if target.exists() else []
    if not images:
        print(f"[!] No built ISO in {target}; run `fundament iso build` first.")
        sys.exit(1)
    print(f"Built images in {target}:")
    for i, iso in enumerate(images, 1):
        when = datetime.fromtimestamp(iso.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        print(f"  {i}. {iso.name}  ({when}){' (default)' if i == 1 else ''}")
    while True:
        selection = input("Select ISO number (Enter for default): ").strip()
        if not selection:
            return images[0]
        if selection.isdigit() and 1 <= int(selection) <= len(images):
            return images[int(selection) - 1]
        print(f"[!] Please enter a number between 1 and {len(images)}")


def write_usb(iso: Path | None) -> int:
    if iso is not None:
        iso_path = iso
        if not iso_path.exists():
            print(f"[!] ISO file not found: {iso_path}")
            return 1
    else:
        iso_path = select_iso()

    print(f"[*] Using ISO: {iso_path}")
    print()

    drives = get_removable_drives()

    if not drives:
        print("[!] No removable drives found.")
        print("    Insert a USB drive and try again.")
        sys.exit(1)

    print("Available USB drives:")
    for i, drive in enumerate(drives, 1):
        print(f"  {i}. {drive['device']}  {drive['name']}  {drive['size_human']}")
    while True:
        selection = input("Select drive number (or 'q' to quit): ").strip()
        if selection.lower() == "q":
            print("Cancelled.")
            sys.exit(0)
        if selection.isdigit() and 1 <= int(selection) <= len(drives):
            selected = drives[int(selection) - 1]
            break
        print(f"[!] Please enter a number between 1 and {len(drives)}")

    print()
    print("=" * 60)
    print("WARNING: ALL DATA ON THE FOLLOWING DEVICE WILL BE DESTROYED!")
    print("=" * 60)
    print()
    print(f"  Device: {selected['device']}")
    print(f"  Name:   {selected['name']}")
    print(f"  Size:   {selected['size_human']}")
    print()

    confirm = input("Type 'YES' to confirm: ").strip()
    if confirm != "YES":
        print("Cancelled.")
        sys.exit(0)

    print()
    print(f"[*] Unmounting {selected['device']}...")
    if not unmount_drive(selected['device']):
        print("[!] Failed to unmount drive")
        sys.exit(1)

    # Use raw device on macOS for more reliable writes
    write_device = selected['raw_device']
    if not write_iso_to_device(iso_path, write_device):
        sys.exit(1)

    if platform.system() == "Darwin":
        print("[*] Ejecting drive...")
        subprocess.run(["diskutil", "eject", selected['device']])

    print()
    print("[+] Done! USB drive is ready.")
    print("    Boot from this drive to install Ubuntu with autoinstall.")
    return 0
