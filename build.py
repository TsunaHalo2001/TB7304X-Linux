#!/usr/bin/env python3
"""Build a flashable ROM for the Lenovo TB-7304X into out/.

    build.py                   everything
    build.py kernel            only the kernel and Wi-Fi modules
    build.py rootfs boot       only these steps
    build.py --no-container    compile the kernel with the host's tools instead of a Debian 12 container

Asks for the login and Wi-Fi settings when building the rootfs; they can also be given as options.
"""
import argparse
import getpass
import hashlib
import json
import sys
from pathlib import Path

from tb7304x import bootimg, checks, kernel, rootfs
from tb7304x.common import OUT, die

STEPS = ["kernel", "rootfs", "boot"]


def ask_settings(a):
    password = a.root_password
    while not password:
        password = getpass.getpass("Password for the tablet (root and the desktop user): ")
        if password != getpass.getpass("Again: "):
            print("They don't match.")
            password = None
    ssh_key = a.ssh_key.read_text() if a.ssh_key else None
    ssid, wifi_password = a.wifi_ssid, a.wifi_password
    if ssid is None and sys.stdin.isatty():
        ssid = input("Wi-Fi network (empty to set it up later): ").strip()
    if ssid and wifi_password is None:
        wifi_password = getpass.getpass("Wi-Fi password (empty for an open network): ")
    return {"password": password, "ssh_key": ssh_key, "wifi_ssid": ssid,
            "wifi_password": wifi_password}


def write_checksums():
    OUT.mkdir(exist_ok=True)
    lines = []
    for name in ("boot.img", "userdata.img"):
        f = OUT / name
        if f.exists():
            lines.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {name}\n")
    (OUT / "SHA256SUMS").write_text("".join(lines))


def main():
    # Internal: the part of the rootfs step that runs under sudo
    if sys.argv[1:] == ["_rootfs"]:
        rootfs.as_root(json.load(sys.stdin))
        return

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("steps", nargs="*", help="kernel, rootfs, boot; default: all")
    p.add_argument("--root-password", help="prefer the prompt: options show up in the process list")
    p.add_argument("--ssh-key", type=Path, help="public key file to allow root login with")
    p.add_argument("--wifi-ssid")
    p.add_argument("--wifi-password")
    p.add_argument("--no-container", action="store_true",
                   help="compile the kernel with the host's tools; fails with OpenSSL 4")
    a = p.parse_args()
    unknown = set(a.steps) - set(STEPS)
    if unknown:
        p.error(f"unknown step: {', '.join(sorted(unknown))}")
    steps = [s for s in STEPS if s in a.steps] or STEPS

    checks.check(steps, not a.no_container)
    settings = ask_settings(a) if "rootfs" in steps else None

    if "kernel" in steps:
        kernel.main(not a.no_container)
    if "rootfs" in steps:
        rootfs.main(settings)
        print("\nout/userdata.img holds your password and Wi-Fi details: do not share it.\n")
    if "boot" in steps:
        bootimg.main()
    write_checksums()
    print("Done:", ", ".join(f.name for f in sorted(OUT.iterdir())))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        die("interrupted")
