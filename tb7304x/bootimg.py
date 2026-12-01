"""Create the Android v0 boot image LK loads: kernel + DTB, and a small initramfs."""
import gzip
import hashlib
import io
import shutil
import struct

from .common import KERNEL_OUT, OUT, REPO, ROOTFS, die

PAGE = 2048
KERNEL_ADDR = 0x40080000
RAMDISK_ADDR = 0x44000000
TAGS_ADDR = 0x4e000000
BOARD = b"1650022837"       # as in the stock image
# LK keeps only about the first 100 characters
CMDLINE = b"bootopt=64S3,32N2,64N2 console=tty0 console=ttyMT0,921600n1 net.ifnames=0 biosdevname=0 panic=0"


def cpio_entry(name, mode, data=b"", rmajor=0, rminor=0):
    name = name.encode() + b"\0"
    head = b"070701" + b"".join(b"%08X" % v for v in (
        0, mode, 0, 0, 1, 0, len(data), 0, 0, rmajor, rminor, len(name), 0))
    out = head + name
    out += b"\0" * (-len(out) % 4) + data
    return out + b"\0" * (-len(out) % 4)


def initramfs():
    busybox = ROOTFS / "bin/busybox"
    if not busybox.exists():
        die("build the rootfs first: build.py rootfs")
    arc = io.BytesIO()
    for d in ("bin", "dev", "proc", "sys", "mnt", "mnt/root"):
        arc.write(cpio_entry(d, 0o040755))
    arc.write(cpio_entry("dev/console", 0o020600, rmajor=5, rminor=1))
    arc.write(cpio_entry("init", 0o100755, (REPO / "initramfs/init").read_bytes()))
    arc.write(cpio_entry("bin/busybox", 0o100755, busybox.read_bytes()))
    arc.write(cpio_entry("TRAILER!!!", 0))
    return gzip.compress(arc.getvalue(), 9, mtime=0)


def pad(data):
    return data + b"\0" * (-len(data) % PAGE)


def main():
    kernel = (KERNEL_OUT / "Image.gz").read_bytes() + (KERNEL_OUT / "tb7304x.dtb").read_bytes()
    ramdisk = initramfs()
    sha = hashlib.sha1()
    for part in (kernel, ramdisk, b""):
        sha.update(part)
        sha.update(struct.pack("<I", len(part)))
    head = struct.pack("<8s10I16s512s32s", b"ANDROID!", len(kernel), KERNEL_ADDR, len(ramdisk),
                       RAMDISK_ADDR, 0, 0, TAGS_ADDR, PAGE, 0, 0, BOARD, CMDLINE,
                       sha.digest().ljust(32, b"\0"))
    OUT.mkdir(exist_ok=True)
    (OUT / "boot.img").write_bytes(pad(head) + pad(kernel) + pad(ramdisk))
