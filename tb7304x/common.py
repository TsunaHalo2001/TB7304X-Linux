"""Paths and small helpers shared by the build steps."""
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WORK = REPO / "work"
OUT = REPO / "out"
LINUX = WORK / "linux"
KERNEL_OUT = WORK / "kernel-out"   # Image.gz, dtb and staged modules
ROOTFS = WORK / "rootfs"

CROSS = "aarch64-linux-gnu-"
WIFI_FIRMWARE = (
    "WIFI_RAM_CODE_6735",
    "ROMv2_lm_patch_1_0_hdr.bin",
    "ROMv2_lm_patch_1_1_hdr.bin",
    "WMT_SOC.cfg",
)


def wifi_firmware_ready():
    fw = REPO / "firmware"
    return all((fw / name).is_file() and (fw / name).stat().st_size > 0 for name in WIFI_FIRMWARE)


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    kw.setdefault("check", True)
    return subprocess.run([str(c) for c in cmd], **kw)


def die(msg):
    sys.exit(f"error: {msg}")


def version():
    """What this ROM calls itself, from git if this is a clone."""
    r = subprocess.run(["git", "-C", REPO, "describe", "--always", "--dirty", "--tags"],
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else "unversioned"


def nproc():
    return os.cpu_count() or 1
