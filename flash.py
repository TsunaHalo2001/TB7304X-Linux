#!/usr/bin/env python3
"""Back up the tablet, optionally repartition to full Linux, and write boot.img + userdata.img.

Default: if firmware/ has the 4 Wi-Fi firmware blobs, merges Android's system + cache + userdata
into a single ~14.4 GB userdata (/) partition after backing up the stock GPT.
Use --extract-firmware first on a stock tablet, or --keep-android-layout to leave GPT untouched.
"""
import argparse
import datetime
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from tb7304x import gpt
from tb7304x.common import OUT, REPO, WIFI_FIRMWARE, wifi_firmware_ready

BACKUP_PARTS = ["boot", "lk", "seccfg", "nvdata", "nvram", "proinfo"]
PGPT_READ_BYTES = 33 * gpt.SECTOR  # LBA 0 (PMBR) + LBA 1 (header) + up to 124 entries


def mtk(*args):
    return subprocess.run(["mtk", *(str(a) for a in args)]).returncode


def verify_images():
    sums = OUT / "SHA256SUMS"
    if not sums.exists():
        sys.exit("error: no ROM in out/. Run build.py first.")
    for line in sums.read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((OUT / name).read_bytes()).hexdigest() != digest:
            sys.exit(f"error: out/{name} does not match SHA256SUMS. Rebuild it.")
    if not (OUT / "boot.img").exists() or not (OUT / "userdata.img").exists():
        sys.exit("error: out/ needs both boot.img and userdata.img")


def new_backup_dir():
    backup = REPO / f"backup-{datetime.datetime.now():%Y%m%d-%H%M%S}"
    backup.mkdir()
    return backup


def backup_gpt(backup):
    pgpt_path = backup / "pgpt.bin"
    sgpt_hdr_path = backup / "sgpt_hdr.bin"
    sgpt_entries_path = backup / "sgpt_entries.bin"
    if mtk("ro", "0", hex(PGPT_READ_BYTES), pgpt_path) != 0:
        sys.exit(f"error: failed to read primary GPT. See {backup}")
    pgpt = pgpt_path.read_bytes()
    phdr = gpt.parse_header(pgpt, gpt.SECTOR)
    alt_lba = phdr["alt_lba"]
    if mtk("ro", hex(alt_lba * gpt.SECTOR), hex(gpt.SECTOR), sgpt_hdr_path) != 0:
        sys.exit(f"error: failed to read secondary GPT header. See {backup}")
    sgpt_hdr = sgpt_hdr_path.read_bytes()
    shdr = gpt.parse_header(sgpt_hdr, 0)
    arr_len = ((shdr["num_parts"] * shdr["entry_size"] + gpt.SECTOR - 1) // gpt.SECTOR) * gpt.SECTOR
    if mtk("ro", hex(shdr["part_lba"] * gpt.SECTOR), hex(arr_len), sgpt_entries_path) != 0:
        sys.exit(f"error: failed to read secondary GPT entries. See {backup}")
    sgpt_entries = sgpt_entries_path.read_bytes()
    (backup / "gpt_meta.json").write_text(json.dumps({
        "alt_lba": alt_lba,
        "part_lba": shdr["part_lba"],
        "arr_len": arr_len,
    }, indent=2) + "\n")
    return pgpt, sgpt_hdr, sgpt_entries, shdr["part_lba"], alt_lba


def write_gpt(pgpt_path, sgpt_entries_path, sgpt_hdr_path, part_lba, alt_lba):
    pgpt_len = pgpt_path.stat().st_size
    entries_len = sgpt_entries_path.stat().st_size
    hdr_len = sgpt_hdr_path.stat().st_size
    if mtk("wo", "0", hex(pgpt_len), pgpt_path) != 0:
        sys.exit("error: failed to write primary GPT")
    if mtk("wo", hex(part_lba * gpt.SECTOR), hex(entries_len), sgpt_entries_path) != 0:
        sys.exit("error: failed to write secondary GPT entries")
    if mtk("wo", hex(alt_lba * gpt.SECTOR), hex(hdr_len), sgpt_hdr_path) != 0:
        sys.exit("error: failed to write secondary GPT header")


def extract_firmware(keep_system_img):
    if not shutil.which("debugfs"):
        sys.exit("error: debugfs not found. Install e2fsprogs.")
    print("\nConnect the tablet in BROM mode: power it off, hold Volume Up + Volume Down, and plug in USB.")
    backup = new_backup_dir()
    sys_img = backup / "system.bin"
    if mtk("r", "system", sys_img) != 0 or not sys_img.exists() or sys_img.stat().st_size == 0:
        sys.exit(f"error: failed to read system partition. See {backup}")

    fw_backup = backup / "firmware"
    fw_repo = REPO / "firmware"
    fw_backup.mkdir()
    fw_repo.mkdir(exist_ok=True)
    for name in WIFI_FIRMWARE:
        dst = fw_backup / name
        r = subprocess.run(["debugfs", "-R", f"dump /vendor/firmware/{name} {dst}", str(sys_img)],
                           capture_output=True, text=True)
        if r.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
            sys.exit(f"error: failed to extract /vendor/firmware/{name} from {sys_img}")
        shutil.copy2(dst, fw_repo / name)

    if not keep_system_img:
        sys_img.unlink()
    print(f"\nExtracted {len(WIFI_FIRMWARE)} Wi-Fi firmware files to {fw_repo} and {fw_backup}.")
    print("Next: run ./build.py to bake them into the ROM, then ./flash.py to repartition and flash.")


def restore_gpt(backup_dir):
    bdir = Path(backup_dir)
    meta = json.loads((bdir / "gpt_meta.json").read_text())
    pgpt_path = bdir / "pgpt.bin"
    sgpt_entries_path = bdir / "sgpt_entries.bin"
    sgpt_hdr_path = bdir / "sgpt_hdr.bin"
    gpt.parse_header(pgpt_path.read_bytes(), gpt.SECTOR)
    gpt.parse_header(sgpt_hdr_path.read_bytes(), 0)
    print(f"This will restore the GPT partition table from {bdir} (userdata/system layout will revert).")
    if input("Type RESTORE to continue: ") != "RESTORE":
        sys.exit("Nothing was changed.")
    print("\nConnect the tablet in BROM mode: power it off, hold Volume Up + Volume Down, and plug in USB.")
    write_gpt(pgpt_path, sgpt_entries_path, sgpt_hdr_path, meta["part_lba"], meta["alt_lba"])
    print("Stock GPT restored.")


def flash_rom(keep_android_layout):
    verify_images()
    repartition = not keep_android_layout and wifi_firmware_ready()
    print(__doc__)
    if not keep_android_layout and not wifi_firmware_ready():
        print("Note: firmware/ is not populated, so Android's system partition will be kept for first boot.")
        print("      Run './flash.py --extract-firmware' first if you want a full-Linux ~14.4 GB layout.\n")
    elif repartition:
        print("Full-Linux mode: Android's system (4.3 GB) and cache (400 MB) will be merged into userdata (/).\n")

    if input("Type ERASE to continue: ") != "ERASE":
        sys.exit("Nothing was changed.")

    print("\nConnect the tablet in BROM mode: power it off, hold Volume Up + Volume Down, and plug in USB.")
    backup = new_backup_dir()
    files = [str(backup / f"{p}.bin") for p in BACKUP_PARTS]
    if mtk("r", ",".join(BACKUP_PARTS), ",".join(files)) != 0 or not all(Path(f).stat().st_size for f in files):
        sys.exit(f"error: backup failed, nothing was written. See {backup}")
    pgpt, sgpt_hdr, sgpt_entries, part_lba, alt_lba = backup_gpt(backup)
    if wifi_firmware_ready():
        fw_bak = backup / "firmware"
        fw_bak.mkdir()
        for name in WIFI_FIRMWARE:
            shutil.copy2(REPO / "firmware" / name, fw_bak / name)
    print(f"Backup saved in {backup}. Keep it: nvdata/nvram hold calibration, and pgpt.bin/sgpt_*.bin restore GPT.")

    if mtk("da", "seccfg", "unlock") != 0:
        print("Unlock reported an error. That is normal if the bootloader is already unlocked; "
              "if it is locked, the tablet will not boot these images.")
        if input("Type CONTINUE to write anyway: ") != "CONTINUE":
            sys.exit("Stopped. Only the unlock was attempted.")

    if repartition:
        pgpt_new, sgpt_hdr_new, sgpt_entries_new, _ = gpt.repartition_full_linux(pgpt, sgpt_hdr, sgpt_entries)
        if pgpt_new is not None:
            p_new = backup / "repartitioned_pgpt.bin"
            s_hdr_new = backup / "repartitioned_sgpt_hdr.bin"
            s_ent_new = backup / "repartitioned_sgpt_entries.bin"
            p_new.write_bytes(pgpt_new)
            s_hdr_new.write_bytes(sgpt_hdr_new)
            s_ent_new.write_bytes(sgpt_entries_new)
            print("Writing full-Linux GPT (merging system + cache + userdata)...")
            write_gpt(p_new, s_ent_new, s_hdr_new, part_lba, alt_lba)
            mtk("e", "system,cache")
        else:
            print("Tablet is already using the full-Linux GPT layout.")

    if mtk("w", "boot,userdata", f"{OUT / 'boot.img'},{OUT / 'userdata.img'}") != 0:
        sys.exit("error: writing failed. Fix the connection and run flash.py again; "
                 f"the original partitions are in {backup}.")
    print("\nDone. Unplug USB, power on, and give it about a minute on the first boot.")
    print("Reconnect USB and log in: ssh root@192.168.42.2 (your computer needs 192.168.42.1/24 on the USB network).")


def main():
    if not shutil.which("mtk"):
        sys.exit("error: mtkclient not found. Run: pip install -r requirements.txt")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--extract-firmware", action="store_true",
                   help="read the 4 Wi-Fi firmware blobs from Android's system partition into firmware/")
    p.add_argument("--keep-system-img", action="store_true",
                   help="with --extract-firmware, keep the 4.3 GB system.bin dump in backup/")
    p.add_argument("--keep-android-layout", action="store_true",
                   help="keep the stock GPT layout (do not merge system + cache into userdata)")
    p.add_argument("--restore-gpt", metavar="BACKUP_DIR",
                   help="restore stock GPT from a backup-<date>/ folder")
    a = p.parse_args()

    if a.extract_firmware:
        extract_firmware(a.keep_system_img)
    elif a.restore_gpt:
        restore_gpt(a.restore_gpt)
    else:
        flash_rom(a.keep_android_layout)


if __name__ == "__main__":
    main()
