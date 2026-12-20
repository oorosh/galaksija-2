#!/usr/bin/env python3
"""Build a 320 KiB FAT12 disk image containing the self-contained web app,
the classic Galaksija software collection in SOFTWARE/, and Galaksija 2.0
software in SOFTWARE 2.0/.

Usage: python3 tools/make_webimg.py
Outputs:
  assets/web.img             (for inspection / external mounting)
  firmware/src/webimg.h      (embedded C array used by the RP2040 USB MSC)
"""
import os
import struct

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
SOFTWARE = os.path.join(ROOT, "assets", "software")
OUT_IMG = os.path.join(ROOT, "assets", "web.img")
OUT_HDR = os.path.join(ROOT, "firmware", "src", "webimg.h")

SECTOR = 512
TOTAL_SECTORS = 640          # 320 KiB
RESERVED = 1
NUM_FATS = 2
ROOT_ENTRIES = 64
ROOT_SECTORS = (ROOT_ENTRIES * 32 + SECTOR - 1) // SECTOR
SPF = 2                      # sectors per FAT (fits ~682 FAT12 entries)
CLUSTER = SECTOR
DATA_START = (RESERVED + NUM_FATS * SPF + ROOT_SECTORS) * SECTOR
CLUSTER_COUNT = TOTAL_SECTORS - (RESERVED + NUM_FATS * SPF + ROOT_SECTORS)

ROOT_FILES = [
    ("INDEX.HTM", os.path.join(WEB, "index.html")),
    ("APP.JS", os.path.join(WEB, "app.js")),
    ("FONTDATA.JS", os.path.join(WEB, "fontdata.js")),
    ("README.TXT", os.path.join(WEB, "README.txt")),
    ("PROGRAMMING.HTML", os.path.join(WEB, "PROGRAMMING.HTML")),
]


def lfn_checksum(short11):
    s = 0
    for b in short11:
        s = (((s & 1) << 7) + (s >> 1) + b) & 0xFF
    return s


def lfn_entries(long_name, short11):
    """Return list of 32-byte LFN directory entries in on-disk order."""
    chk = lfn_checksum(short11)
    chars = [ord(c) for c in long_name]
    # null terminator + padding
    chunks = []
    for i in range(0, len(chars), 13):
        chunks.append(chars[i:i + 13])
    if not chunks:
        chunks = [[]]
    # pad final chunk
    last = chunks[-1]
    if len(last) < 13:
        padded = last + [0]
        while len(padded) < 13:
            padded.append(0xFFFF)
        chunks[-1] = padded
    entries = []
    n = len(chunks)
    for idx in range(n - 1, -1, -1):
        c = chunks[idx]
        e = bytearray(32)
        order = idx + 1
        if idx == n - 1:
            order |= 0x40
        e[0] = order
        for j in range(5):
            struct.pack_into("<H", e, 1 + 2 * j, c[j])
        for j in range(6):
            struct.pack_into("<H", e, 14 + 2 * j, c[5 + j])
        e[11] = 0x0F
        e[12] = 0
        e[13] = chk
        for j in range(2):
            struct.pack_into("<H", e, 28 + 2 * j, c[11 + j])
        entries.append(bytes(e))
    return entries


def short_entry(name11, attr, cluster, size, date=0x0C21):
    e = bytearray(32)
    e[0:11] = name11
    e[11] = attr
    struct.pack_into("<H", e, 22, 0)
    struct.pack_into("<H", e, 24, date)
    struct.pack_into("<H", e, 26, cluster)
    struct.pack_into("<I", e, 28, size)
    return bytes(e)


def is_plain_83(name):
    if name != name.upper():
        return False
    base, dot, ext = name.partition(".")
    if not dot or not (1 <= len(base) <= 8) or not (1 <= len(ext) <= 3):
        return False
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-$~!")
    return all(c in allowed for c in base + ext)


def main():
    img = bytearray(TOTAL_SECTORS * SECTOR)

    # --- Boot sector ---
    bs = img[0:SECTOR]
    bs[0:3] = b"\xEB\x3C\x90"
    bs[3:11] = b"GALAKS2 "
    struct.pack_into(
        "<HBHBHHBHHHII", bs, 11,
        SECTOR, 1, RESERVED, NUM_FATS, ROOT_ENTRIES, TOTAL_SECTORS,
        0xF8, SPF, 18, 2, 0, 0,
    )
    bs[36] = 0x80
    bs[37] = 0
    bs[38] = 0x29
    struct.pack_into("<I", bs, 39, 0x19860562)
    bs[43:54] = b"GALAKSIJA2 ".ljust(11, b" ")
    bs[54:62] = b"FAT12   "
    bs[510:512] = b"\x55\xAA"
    img[0:SECTOR] = bs

    fat = bytearray(SPF * SECTOR)

    def set_fat(c, v):
        off = c + c // 2
        cur = fat[off] | (fat[off + 1] << 8)
        if c & 1:
            cur = (cur & 0x000F) | ((v & 0x0FFF) << 4)
        else:
            cur = (cur & 0xF000) | (v & 0x0FFF)
        fat[off] = cur & 0xFF
        fat[off + 1] = (cur >> 8) & 0xFF

    def alloc_chain(contents_blocks, chain_clusters=None):
        """Allocate clusters for data blocks; returns first cluster."""
        nonlocal next_cluster
        if chain_clusters is None:
            chain_clusters = max(1, (len(contents_blocks) + CLUSTER - 1) // CLUSTER)
        start = next_cluster
        if start + chain_clusters > CLUSTER_COUNT + 2:
            raise SystemExit("disk image too small")
        for i in range(chain_clusters):
            c = start + i
            set_fat(c, c + 1 if i < chain_clusters - 1 else 0xFFF)
            chunk = contents_blocks[i * CLUSTER:(i + 1) * CLUSTER]
            if chunk:
                off = DATA_START + (c - 2) * CLUSTER
                img[off:off + len(chunk)] = chunk
        next_cluster += chain_clusters
        return start

    set_fat(0, 0xFF8)
    set_fat(1, 0xFFF)
    next_cluster = 2

    # --- Root files ---
    root_entries = bytearray()
    # volume label entry
    root_entries += short_entry(b"GALAKSIJA2 ", 0x08, 0, 0)

    root_file_info = []
    root_short_idx = 0
    for fat_name, src in ROOT_FILES:
        data = open(src, "rb").read()
        start = alloc_chain(data)
        base, _, ext = fat_name.partition(".")
        if is_plain_83(fat_name):
            name11 = (base.upper().ljust(8)[:8] + ext.upper().ljust(3)[:3]).encode()
            lfn = []
        else:
            root_short_idx += 1
            clean = "".join(c if c.upper() in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" else "_"
                            for c in base.upper()) or "FILE"
            short_base = clean[:5].ljust(5, "_") + "~%02X" % root_short_idx
            short_ext = (ext.upper()[:3] if ext else "TXT").ljust(3)
            name11 = (short_base.upper().ljust(8)[:8] + short_ext[:3]).encode()
            lfn = lfn_entries(fat_name, name11)
        root_entries += b"".join(lfn)
        root_entries += short_entry(name11, 0x20, start, len(data))
        root_file_info.append((fat_name, len(data)))

    # --- FAT directories (SOFTWARE/ and SOFTWARE 2.0/) ---
    def build_dir(files):
        entries = bytearray()
        entries += short_entry(b".          ", 0x10, 0, 0)
        entries += short_entry(b"..         ", 0x10, 0, 0)
        items = []
        short_used = set()
        for idx, (fname, data) in enumerate(files):
            base, _, ext = fname.partition(".")
            if is_plain_83(fname):
                short_base, short_ext = base, ext
            else:
                # unique 8.3 alias: 5-char base + ~ + 2 hex digits (fits 8 chars)
                clean = "".join(c if c.upper() in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" else "_"
                                for c in base.upper()) or "PROG"
                short_base = clean[:5].ljust(5, "_") + "~%02X" % ((idx + 1) & 0xFF)
                short_ext = (ext.upper()[:3] if ext else "GTP").ljust(3)
            name11 = (short_base.upper().ljust(8)[:8] + short_ext.upper().ljust(3)[:3]).encode()
            if name11 in short_used:
                raise SystemExit("duplicate short name " + repr(name11))
            short_used.add(name11)
            lfn = lfn_entries(fname, name11) if fname != fname.upper() or not is_plain_83(fname) else []
            items.append((fname, data, name11, lfn))
            entries += b"".join(lfn)
            # placeholder short entry fixed later once cluster allocated
            entries += short_entry(name11, 0x20, 0, len(data))

        dir_clusters = max(1, (len(entries) + CLUSTER - 1) // CLUSTER)
        dir_start = alloc_chain(bytes(entries), chain_clusters=dir_clusters)
        struct.pack_into("<H", entries, 26, dir_start)
        struct.pack_into("<H", entries, 32 + 26, 0)

        pos = 64  # after . and ..
        for fname, data, name11, lfn in items:
            start = alloc_chain(data)
            pos += sum(len(x) for x in lfn)  # short entry follows its LFN entries
            struct.pack_into("<H", entries, pos + 26, start)
            pos += 32

        for i in range(dir_clusters):
            c = dir_start + i
            chunk = entries[i * CLUSTER:(i + 1) * CLUSTER]
            off = DATA_START + (c - 2) * CLUSTER
            img[off:off + len(chunk)] = chunk
        return dir_start, len(items)

    sw_names = sorted(f for f in os.listdir(SOFTWARE) if f.lower().endswith((".gtp", ".tap")))
    sw_files = [(f, open(os.path.join(SOFTWARE, f), "rb").read()) for f in sw_names]
    sw_dir, sw_count = build_dir(sw_files)

    # Galaksija 2.0-only software: colour and YM2149 sound programs.
    sw20_names = ["AYTEST.GTP", "BitmapDemo.gtp", "FlappyBird2.gtp",
                  "JetpackJoyride.gtp", "JumpingJack2.gtp", "TetrisPlus2.gtp"]
    sw20_files = [(f, open(os.path.join(SOFTWARE, f), "rb").read()) for f in sw20_names]
    sw20_dir, sw20_count = build_dir(sw20_files)

    # Add both directory entries to root.
    root_entries += short_entry(b"SOFTWARE   ", 0x10, sw_dir, 0)
    sw20_short = b"SOFTW~1    "
    root_entries += b"".join(lfn_entries("SOFTWARE 2.0", sw20_short))
    root_entries += short_entry(sw20_short, 0x10, sw20_dir, 0)

    # --- FAT copies and root directory ---
    for i in range(NUM_FATS):
        off = (RESERVED + i * SPF) * SECTOR
        img[off:off + len(fat)] = fat
    root_off = (RESERVED + NUM_FATS * SPF) * SECTOR
    img[root_off:root_off + min(len(root_entries), ROOT_SECTORS * SECTOR)] = root_entries[:ROOT_SECTORS * SECTOR]

    os.makedirs(os.path.dirname(OUT_IMG), exist_ok=True)
    with open(OUT_IMG, "wb") as f:
        f.write(img)

    # C header (16 bytes per line)
    lines = [
        "// Generated by tools/make_webimg.py - do not edit by hand.",
        "// 320 KiB read-only FAT12 image: web app + SOFTWARE collection.",
        "#ifndef GAL_WEBIMG_H",
        "#define GAL_WEBIMG_H",
        "#define WEB_DISK_SIZE %d" % len(img),
        "static const unsigned char WEB_DISK_IMG[WEB_DISK_SIZE] = {",
    ]
    for i in range(0, len(img), 16):
        lines.append("  " + ",".join(str(b) for b in img[i:i + 16]) + ",")
    lines.append("};")
    lines.append("#endif")
    with open(OUT_HDR, "w") as f:
        f.write("\n".join(lines) + "\n")

    print("wrote", OUT_IMG, len(img), "bytes;",
          "root files:", [n for n, _ in root_file_info],
          "software files:", sw_count, "2.0 files:", sw20_count)


if __name__ == "__main__":
    main()
