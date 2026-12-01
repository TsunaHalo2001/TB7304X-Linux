"""Check the host has what a build step needs, and say exactly what is missing."""
import shutil

from . import container
from .common import CROSS, REPO, die

# tool -> Debian/Ubuntu package, Arch package
TOOLS = {
    # The kernel's compilers come from a container (kernel/Containerfile) unless --no-container
    "kernel-container": {
        "git": ("git", "git"),
    },
    "kernel": {
        "git": ("git", "git"),
        "make": ("make", "make"),
        "flex": ("flex", "flex"),
        "bison": ("bison", "bison"),
        "bc": ("bc", "bc"),
        "dtc": ("device-tree-compiler", "dtc"),
        CROSS + "gcc": ("gcc-aarch64-linux-gnu", "aarch64-linux-gnu-gcc"),
    },
    "rootfs": {
        "debootstrap": ("debootstrap", "debootstrap"),
        "qemu-aarch64-static": ("qemu-user-static", "qemu-user-static"),
        "mke2fs": ("e2fsprogs", "e2fsprogs"),
        "sudo": ("sudo", "sudo"),
        CROSS + "gcc": ("gcc-aarch64-linux-gnu", "aarch64-linux-gnu-gcc"),
    },
    "boot": {},
}
FREE_GB = {"kernel": 8, "rootfs": 4, "boot": 1}


def check(steps, use_container=True):
    missing = {}
    for step in steps:
        tools = TOOLS["kernel-container" if step == "kernel" and use_container else step]
        for tool, pkgs in tools.items():
            if not shutil.which(tool):
                missing[tool] = pkgs
    if "kernel" in steps and use_container and not container.runtime():
        missing["podman (or docker)"] = ("podman", "podman")
    if missing:
        lines = "\n".join(f"  {t}" for t in missing)
        deb = " ".join(sorted({p[0] for p in missing.values()}))
        arch = " ".join(sorted({p[1] for p in missing.values()}))
        die(f"missing tools:\n{lines}\nDebian/Ubuntu: sudo apt install {deb}\nArch: sudo pacman -S {arch}")
    need = sum(FREE_GB[s] for s in steps)
    free = shutil.disk_usage(REPO).free / 2**30
    if free < need:
        die(f"need about {need} GB free here, have {free:.1f} GB")
