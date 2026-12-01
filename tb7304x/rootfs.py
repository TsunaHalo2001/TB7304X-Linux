"""Build the Debian root filesystem from the feature folders in rootfs/.

Everything here that touches the filesystem runs as root, through `sudo build.py _rootfs`:
debootstrap needs real ownership and device nodes, and the second stage runs under QEMU.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .common import CROSS, KERNEL_OUT, OUT, REPO, ROOTFS, WIFI_FIRMWARE, die, run, version, wifi_firmware_ready

FEATURES = REPO / "rootfs"
DESKTOP_USER = "tablet"
RELEASE = "bookworm"
MIRROR = "http://deb.debian.org/debian"
BINFMT = "/proc/sys/fs/binfmt_misc"
BINFMT_RULE = (r":tb7304x-aarch64:M::\x7fELF\x02\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x02\x00\xb7\x00"
               r":\xff\xff\xff\xff\xff\xff\xff\x00\xff\xff\xff\xff\xff\xff\xff\xff\xfe\xff\xff\xff"
               r":/usr/bin/qemu-aarch64-static:POC")
MOUNTS = ["proc", "sys", "dev", "dev/pts"]


def features():
    return sorted(p for p in FEATURES.iterdir() if p.is_dir())


def list_file(feature, name):
    f = feature / name
    return f.read_text().split() if f.exists() else []


def mounted_under(path):
    prefix = str(path) + "/"
    with open("/proc/mounts") as f:
        return [line.split()[1] for line in f if line.split()[1].startswith(prefix)]


def unmount_all(path):
    for m in sorted(mounted_under(path), key=len, reverse=True):
        subprocess.run(["umount", "-l", m], check=False)


def chroot(*cmd, **kw):
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "DEBIAN_FRONTEND": "noninteractive",
           "HOME": "/root"}
    return run(["chroot", ROOTFS, *cmd], env=env, **kw)


def bootstrap():
    if ROOTFS.exists():
        unmount_all(ROOTFS)
        if mounted_under(ROOTFS):
            die(f"still mounted under {ROOTFS}; not deleting it")
        shutil.rmtree(ROOTFS)
    packages = sorted({p for f in features() for p in list_file(f, "packages.txt")})
    run(["debootstrap", "--foreign", "--arch=arm64", "--variant=minbase", "--components=main",
         f"--include={','.join(packages)}", RELEASE, ROOTFS, MIRROR])
    shutil.copy("/usr/bin/qemu-aarch64-static", ROOTFS / "usr/bin/")
    chroot("/debootstrap/debootstrap", "--second-stage")


def build_tools():
    for src in (FEATURES / "display/src").glob("*.c"):
        run([CROSS + "gcc", "-O2", "-static", "-nostdlib", "-ffreestanding", "-fno-stack-protector",
             "-o", ROOTFS / "usr/local/sbin" / src.stem, src])


def install(settings):
    (ROOTFS / "etc/apt/sources.list").write_text(
        f"deb {MIRROR} {RELEASE} main\n"
        f"deb {MIRROR} {RELEASE}-updates main\n"
        f"deb http://security.debian.org/debian-security {RELEASE}-security main\n")
    for f in features():
        files = f / "files"
        if files.is_dir():
            run(["cp", "-r", "--no-preserve=ownership", "--remove-destination", f"{files}/.", ROOTFS])
    if (ROOTFS / "usr/local").is_dir():
        for p in (ROOTFS / "usr/local").rglob("__pycache__"):
            shutil.rmtree(p)
    build_tools()
    chroot("glib-compile-schemas", "/usr/share/glib-2.0/schemas")
    for f in features():
        setup = f / "setup.sh"
        if setup.exists():
            shutil.copy(setup, ROOTFS / "tmp/tb7304x-setup.sh")
            chroot("sh", "/tmp/tb7304x-setup.sh")
            (ROOTFS / "tmp/tb7304x-setup.sh").unlink()

    run(["cp", "-r", "--no-preserve=ownership", f"{KERNEL_OUT / 'modules/lib/modules'}/.",
         ROOTFS / "lib/modules"])
    moddir = ROOTFS / "usr/local/lib/mt6625-wifi"
    moddir.mkdir(parents=True, exist_ok=True)
    run(["cp", "--no-preserve=ownership", *(KERNEL_OUT / "wifi-modules").glob("*.ko"), moddir])

    if wifi_firmware_ready():
        fw_dst = ROOTFS / "lib/firmware"
        (fw_dst / "mediatek").mkdir(parents=True, exist_ok=True)
        for name in WIFI_FIRMWARE:
            dst = fw_dst / name
            shutil.copyfile(REPO / "firmware" / name, dst)
            dst.chmod(0o644)
        for link, target in (
            (fw_dst / "WIFI_RAM_CODE", "WIFI_RAM_CODE_6735"),
            (fw_dst / "WIFI_RAM_CODE_SOC", "WIFI_RAM_CODE_6735"),
            (fw_dst / "mediatek/WIFI_RAM_CODE_6735", "../WIFI_RAM_CODE_6735"),
            (fw_dst / "mediatek/WMT_SOC.cfg", "../WMT_SOC.cfg"),
            (ROOTFS / "etc/firmware", "/lib/firmware"),
        ):
            if link.is_symlink() or not link.exists():
                link.unlink(missing_ok=True)
                link.symlink_to(target)
    else:
        print("note: firmware/ not populated; first boot will read Wi-Fi firmware from Android system.")

    (ROOTFS / "etc/tb7304x-release").write_text(f"TB7304X-Linux {version()}\n")
    (ROOTFS / "etc/machine-id").write_text("")
    for key in (ROOTFS / "etc/ssh").glob("ssh_host_*"):
        key.unlink()

    for f in features():
        for unit in list_file(f, "enable.txt"):
            chroot("systemctl", "enable", unit)

    # Phosh runs as UID 1000
    chroot("useradd", "--create-home", "--uid", "1000", "--shell", "/bin/bash",
           "--groups", "sudo,dialout,video,input,render,docker", DESKTOP_USER)
    chroot("chpasswd", input=f"root:{settings['password']}\n{DESKTOP_USER}:{settings['password']}\n".encode())
    if settings.get("ssh_key"):
        ssh = ROOTFS / "root/.ssh"
        ssh.mkdir(mode=0o700, exist_ok=True)
        (ssh / "authorized_keys").write_text(settings["ssh_key"].strip() + "\n")
        (ssh / "authorized_keys").chmod(0o600)
        # Allow password login too: without a touchscreen, losing the key would lock you out
    conf = ROOTFS / "etc/ssh/sshd_config.d/tb7304x.conf"
    conf.write_text("PermitRootLogin yes\n")
    if settings.get("wifi_ssid"):
        wifi_config(settings)

    chroot("apt-get", "clean")
    shutil.rmtree(ROOTFS / "var/lib/apt/lists", ignore_errors=True)
    (ROOTFS / "var/lib/apt/lists/partial").mkdir(parents=True)
    (ROOTFS / "usr/bin/qemu-aarch64-static").unlink()
    for leftover in ("var/log/bootstrap.log", "var/cache/debconf/passwords.dat-old"):
        (ROOTFS / leftover).unlink(missing_ok=True)


def wifi_config(s):
    def checked(v):
        if "\n" in v:
            die("Wi-Fi name and password cannot contain newlines")
        return v
    security = f"[wifi-security]\nkey-mgmt=wpa-psk\npsk={checked(s['wifi_password'])}\n" \
        if s.get("wifi_password") else ""
    conf = ROOTFS / "etc/NetworkManager/system-connections/wifi.nmconnection"
    conf.parent.mkdir(parents=True, exist_ok=True)
    conf.write_text(f"""[connection]
id=wifi
type=wifi
interface-name=mt6625_0
autoconnect=true

[wifi]
ssid={checked(s['wifi_ssid'])}

{security}
[ipv4]
method=auto

[ipv6]
method=auto
""")
    conf.chmod(0o600)


def make_image():
    OUT.mkdir(exist_ok=True)
    img = OUT / "userdata.img"
    used = int(subprocess.run(["du", "-sb", ROOTFS], capture_output=True, text=True,
                              check=True).stdout.split()[0])
    size_mb = int(used * 1.25 / 2**20) + 256
    img.unlink(missing_ok=True)
    run(["mke2fs", "-q", "-t", "ext4", "-b", "4096", "-L", "userdata", "-d", ROOTFS, img, f"{size_mb}M"])


def as_root(settings):
    """Entry point of the part that runs under sudo."""
    if os.geteuid() != 0:
        die("this step must run as root")
    registered = False
    if not any(Path(BINFMT, n).exists() for n in ("qemu-aarch64", "aarch64", "tb7304x-aarch64")):
        Path(BINFMT, "register").write_text(BINFMT_RULE)
        registered = True
    try:
        bootstrap()
        for m, typ, src in (("proc", "proc", "proc"), ("sys", "sysfs", "sys")):
            run(["mount", "-t", typ, src, ROOTFS / m])
        run(["mount", "--bind", "/dev", ROOTFS / "dev"])
        run(["mount", "--bind", "/dev/pts", ROOTFS / "dev/pts"])
        (ROOTFS / "etc/resolv.conf").write_text("nameserver 1.1.1.1\n")
        install(settings)
    finally:
        unmount_all(ROOTFS)
        if registered:
            Path(BINFMT, "tb7304x-aarch64").write_text("-1")
    make_image()
    uid, gid = int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"])
    os.chown(OUT, uid, gid)
    os.chown(OUT / "userdata.img", uid, gid)


def main(settings):
    if not (KERNEL_OUT / "modules").is_dir():
        die("build the kernel first: build.py kernel")
    # The password goes over a pipe so it never appears in a process list or a file
    run(["sudo", sys.executable, REPO / "build.py", "_rootfs"], input=json.dumps(settings).encode())
