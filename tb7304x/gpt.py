"""Parse, validate, and repartition the TB-7304X eMMC GPT table."""
import struct
import zlib

SECTOR = 512
HDR_FMT = "<8sIIIIQQQQ16sQIII"
HDR_SIZE = struct.calcsize(HDR_FMT)
ENTRY_FMT = "<16s16sQQQ72s"
PLACEHOLDER_SECTORS = 2048  # 1 MiB placeholder for shrunk system and cache partitions


def parse_header(buf, offset=0):
    sig, rev, hsize, crc, res, my_lba, alt_lba, first_lba, last_lba, disk_guid, part_lba, num_parts, entry_size, part_crc = \
        struct.unpack_from(HDR_FMT, buf, offset)
    if sig != b"EFI PART":
        raise ValueError(f"invalid GPT signature: {sig!r}")
    if hsize < HDR_SIZE or offset + hsize > len(buf):
        raise ValueError(f"invalid GPT header size: {hsize}")
    hdr_copy = bytearray(buf[offset:offset + hsize])
    hdr_copy[16:20] = b"\x00\x00\x00\x00"
    if (zlib.crc32(hdr_copy) & 0xFFFFFFFF) != crc:
        raise ValueError("GPT header CRC32 mismatch")
    return {
        "rev": rev, "hsize": hsize, "res": res,
        "my_lba": my_lba, "alt_lba": alt_lba,
        "first_lba": first_lba, "last_lba": last_lba,
        "disk_guid": disk_guid, "part_lba": part_lba,
        "num_parts": num_parts, "entry_size": entry_size,
        "part_crc": part_crc,
    }


def build_header(hdr, part_crc):
    raw = bytearray(SECTOR)
    struct.pack_into(
        HDR_FMT, raw, 0,
        b"EFI PART", hdr["rev"], hdr["hsize"], 0, hdr["res"],
        hdr["my_lba"], hdr["alt_lba"], hdr["first_lba"], hdr["last_lba"],
        hdr["disk_guid"], hdr["part_lba"], hdr["num_parts"], hdr["entry_size"],
        part_crc,
    )
    crc = zlib.crc32(raw[:hdr["hsize"]]) & 0xFFFFFFFF
    struct.pack_into("<I", raw, 16, crc)
    return bytes(raw)


def parse_entries(buf, num_parts, entry_size):
    entries = []
    for i in range(num_parts):
        off = i * entry_size
        if off + struct.calcsize(ENTRY_FMT) > len(buf):
            raise ValueError("GPT entries buffer truncated")
        ptype, pguid, start, end, attrs, raw_name = struct.unpack_from(ENTRY_FMT, buf, off)
        name = raw_name.decode("utf-16-le").rstrip("\x00")
        entries.append({
            "ptype": ptype, "pguid": pguid,
            "start": start, "end": end,
            "attrs": attrs, "name": name,
            "raw_name": raw_name,
        })
    return entries


def build_entries(entries, entry_size):
    out = bytearray(len(entries) * entry_size)
    for i, e in enumerate(entries):
        struct.pack_into(
            ENTRY_FMT, out, i * entry_size,
            e["ptype"], e["pguid"], e["start"], e["end"], e["attrs"], e["raw_name"],
        )
    return bytes(out)


def repartition_full_linux(pgpt_bytes, sgpt_hdr_bytes, sgpt_entries_bytes):
    """Shrink system (p20) and cache (p21) to 1 MiB placeholders and expand userdata (p22).

    Returns (pgpt_new, sgpt_hdr_new, sgpt_entries_new, userdata_start_lba),
    or (None, None, None, userdata_start_lba) if already repartitioned.
    """
    phdr = parse_header(pgpt_bytes, SECTOR)
    shdr = parse_header(sgpt_hdr_bytes, 0)
    if phdr["my_lba"] != 1 or phdr["part_lba"] != 2:
        raise ValueError(f"unexpected primary GPT layout: my_lba={phdr['my_lba']} part_lba={phdr['part_lba']}")
    if shdr["my_lba"] != phdr["alt_lba"] or shdr["alt_lba"] != 1:
        raise ValueError(f"secondary GPT mismatch: my_lba={shdr['my_lba']} alt_lba={shdr['alt_lba']}")
    if (phdr["num_parts"], phdr["entry_size"], phdr["part_crc"]) != \
       (shdr["num_parts"], shdr["entry_size"], shdr["part_crc"]):
        raise ValueError("primary and secondary GPT metadata do not match")

    arr_len = phdr["num_parts"] * phdr["entry_size"]
    arr_off = phdr["part_lba"] * SECTOR
    pgpt_arr = pgpt_bytes[arr_off:arr_off + arr_len]
    if len(pgpt_arr) != arr_len or len(sgpt_entries_bytes) < arr_len:
        raise ValueError("GPT partition entry array truncated")
    sgpt_arr = sgpt_entries_bytes[:arr_len]
    if pgpt_arr != sgpt_arr:
        raise ValueError("primary and secondary GPT partition arrays differ")
    if (zlib.crc32(pgpt_arr) & 0xFFFFFFFF) != phdr["part_crc"]:
        raise ValueError("GPT partition array CRC32 mismatch")

    entries = parse_entries(pgpt_arr, phdr["num_parts"], phdr["entry_size"])
    if len(entries) < 22:
        raise ValueError(f"expected at least 22 GPT entries, got {len(entries)}")
    p_sys, p_cache, p_user = entries[19], entries[20], entries[21]
    if (p_sys["name"], p_cache["name"], p_user["name"]) != ("system", "cache", "userdata"):
        raise ValueError(f"unexpected p20..p22 names: {p_sys['name']}, {p_cache['name']}, {p_user['name']}")

    if (p_sys["end"] - p_sys["start"] + 1) <= PLACEHOLDER_SECTORS and \
       (p_cache["end"] - p_cache["start"] + 1) <= PLACEHOLDER_SECTORS:
        return None, None, None, p_user["start"]

    if p_sys["end"] + 1 != p_cache["start"] or p_cache["end"] + 1 != p_user["start"]:
        raise ValueError("system, cache, and userdata are not contiguous")
    if p_sys["start"] < phdr["first_lba"] or p_user["end"] > phdr["last_lba"]:
        raise ValueError("partition bounds outside usable LBA range")
    if p_user["end"] < p_sys["start"] + 2 * PLACEHOLDER_SECTORS:
        raise ValueError("not enough space to repartition")

    sys_start = p_sys["start"]
    p_sys["end"] = sys_start + PLACEHOLDER_SECTORS - 1
    p_cache["start"] = sys_start + PLACEHOLDER_SECTORS
    p_cache["end"] = sys_start + 2 * PLACEHOLDER_SECTORS - 1
    p_user["start"] = sys_start + 2 * PLACEHOLDER_SECTORS

    # Verify non-overlapping, ordered bounds across all active entries
    active = [e for e in entries if e["ptype"] != b"\x00" * 16]
    for i, e in enumerate(active):
        if e["start"] < phdr["first_lba"] or e["end"] > phdr["last_lba"] or e["start"] > e["end"]:
            raise ValueError(f"invalid bounds on {e['name']}")
        if i > 0 and active[i - 1]["end"] >= e["start"]:
            raise ValueError(f"overlap between {active[i - 1]['name']} and {e['name']}")

    new_arr = build_entries(entries, phdr["entry_size"])
    new_crc = zlib.crc32(new_arr) & 0xFFFFFFFF
    pgpt_hdr_new = build_header(phdr, new_crc)
    sgpt_hdr_new = build_header(shdr, new_crc)
    pgpt_new = pgpt_bytes[:SECTOR] + pgpt_hdr_new + new_arr + pgpt_bytes[arr_off + arr_len:]
    sgpt_entries_new = new_arr + sgpt_entries_bytes[arr_len:]

    # Self-verify generated headers and entries
    parse_header(pgpt_new, SECTOR)
    parse_header(sgpt_hdr_new, 0)
    return pgpt_new, sgpt_hdr_new, sgpt_entries_new, p_user["start"]
