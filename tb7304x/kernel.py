"""Fetch the pinned kernel, apply our patches and build it."""
import hashlib
import shutil
import subprocess

from . import container
from .common import CROSS, KERNEL_OUT, LINUX, REPO, die, nproc, run

KERNEL = REPO / "kernel"
PATCHES = KERNEL / "patches"
DTB = "arch/arm64/boot/dts/mediatek/mt8735-lenovo-tb7304x.dtb"
# Kept apart from /lib/modules because they must load in this exact order (see mt6625-wifi)
WIFI_MODULES = {
    "btif": "drivers/misc/mediatek/btif/common/btif.ko",
    "mtk_stp_wmt_soc": "drivers/misc/mediatek/connectivity/common/conn_soc/mtk_stp_wmt_soc.ko",
    "mtk_wmt_wifi_soc": "drivers/misc/mediatek/connectivity/common/conn_soc/mtk_wmt_wifi_soc.ko",
    "wlan_gen2": "drivers/misc/mediatek/connectivity/wlan/gen2/wlan_gen2.ko",
    "mt6625_bt": "drivers/misc/mediatek/connectivity/common/conn_soc/mt6625_bt.ko",
}


def base():
    return dict(line.split("=", 1) for line in (KERNEL / "base.txt").read_text().split())


def series():
    return [line.strip() for line in (PATCHES / "series").read_text().splitlines() if line.strip()]


def patches_id():
    h = hashlib.sha256()
    for name in series():
        h.update((PATCHES / name).read_bytes())
    return h.hexdigest()


def fetch():
    if (LINUX / ".git").exists():
        return
    b = base()
    LINUX.parent.mkdir(parents=True, exist_ok=True)
    run(["git", "clone", "--depth=1", "--single-branch", "--branch", b["branch"], b["url"], LINUX])
    head = subprocess.run(["git", "-C", LINUX, "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()
    if head != b["commit"]:
        # The branch moved upstream: ask for the pinned commit itself
        run(["git", "-C", LINUX, "fetch", "--depth=1", "origin", b["commit"]])
        run(["git", "-C", LINUX, "checkout", "--quiet", b["commit"]])


def apply_patches():
    stamp = LINUX / ".git/tb7304x-patches"
    wanted = patches_id()
    if stamp.exists():
        if stamp.read_text().strip() == wanted:
            return
        die(f"kernel/patches changed since {LINUX} was patched. Export your work there with "
            "tools/export_patches.py, or delete work/linux to start clean.")
    for name in series():
        run(["git", "-C", LINUX, "apply", "--whitespace=nowarn", PATCHES / name])
    stamp.write_text(wanted + "\n")


def build(use_container=True):
    # WLAN_SINGLE_MODULE=0: wlan_gen2 must not embed the WMT glue the other modules provide.
    # MODPOST_WARN: mtk_wmt_detect has an unresolved symbol. It is built but never installed or loaded.
    # The toolchain runs in a Debian 12 container unless asked otherwise (see kernel/Containerfile)
    inside = container.prepare() if use_container else []
    make = inside + ["make", "-C", LINUX, "ARCH=arm64", f"CROSS_COMPILE={CROSS}", f"-j{nproc()}",
                     "WLAN_SINGLE_MODULE=0", "KBUILD_MODPOST_WARN=1"]
    shutil.copy(KERNEL / "tb7304x_defconfig", LINUX / ".config")
    run(make + ["olddefconfig"])
    run(make + ["Image.gz", "modules", "mediatek/mt8735-lenovo-tb7304x.dtb"])
    # Module.symvers from the kernel build carries the btif/WMT exports
    run(make + ["M=drivers/misc/mediatek/btif", "modules"])
    run(make + ["M=drivers/misc/mediatek/connectivity", "modules"])

    if KERNEL_OUT.exists():
        shutil.rmtree(KERNEL_OUT)
    wifi = KERNEL_OUT / "wifi-modules"
    wifi.mkdir(parents=True)
    shutil.copy(LINUX / "arch/arm64/boot/Image.gz", KERNEL_OUT)
    shutil.copy(LINUX / DTB, KERNEL_OUT / "tb7304x.dtb")
    run(make + [f"INSTALL_MOD_PATH={KERNEL_OUT / 'modules'}", "INSTALL_MOD_STRIP=1", "modules_install"])
    for tree in (KERNEL_OUT / "modules/lib/modules").glob("*"):
        shutil.rmtree(tree / "kernel/drivers/misc/mediatek", ignore_errors=True)
        for link in ("build", "source"):
            (tree / link).unlink(missing_ok=True)
    for name, path in WIFI_MODULES.items():
        dst = wifi / f"{name}.ko"
        shutil.copy(LINUX / path, dst)
        run(inside + [CROSS + "strip", "--strip-debug", dst])


def main(use_container=True):
    fetch()
    apply_patches()
    build(use_container)
