#!/usr/bin/env python3
"""Build a LineageOS 20 vendor_boot.img for Sunelan Q968 (YQ5).

This repository only builds the vendor_boot image (no boot/dtbo/full ROM).
Inputs:
  * kernel build output (out_sprd) containing the Q968 DTB and .ko modules
  * device tree files under rootdir/etc and prebuilt/vendor_boot_vbmeta.bin
  * BoardConfig.mk offsets/cmdline/module list/partition size

Output: header v4 vendor_boot image with LZ4-legacy compressed vendor ramdisk,
Q968 base DTB, stock vendor_boot vbmeta blob and AVB footer, padded to the
104,857,600-byte partition size. Pure Python standard library (no local
compiler needed).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = 4096
HEADER_V4_SIZE = 2128
VENDOR_RAMDISK_TYPE_PLATFORM = 1


def align(n: int, a: int = PAGE) -> int:
    return (n + a - 1) // a * a


def parse_make(path: Path) -> dict[str, str]:
    vals: dict[str, str] = {}
    raw = path.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(raw):
        line = raw[i]
        m = re.match(r"^\s*([A-Za-z0-9_]+)\s*(:=|\+=|\?=|=)\s*(.*)$", line)
        if not m:
            i += 1
            continue
        name, op, val = m.group(1), m.group(2), m.group(3)
        parts = [val]
        while parts[-1].rstrip().endswith("\\") and i + 1 < len(raw):
            i += 1
            parts[-1] = parts[-1].rstrip()[:-1]
            parts.append(raw[i].strip())
        value = " ".join(x.strip() for x in parts if x.strip())
        if op == "+=":
            vals[name] = (vals.get(name, "") + " " + value).strip()
        elif op == "?=":
            vals.setdefault(name, value)
        else:
            vals[name] = value
        i += 1
    return vals


def parse_modinfo(ko: Path) -> dict[str, str]:
    """Read .modinfo key=value strings from an ELF64 little-endian module."""
    data = ko.read_bytes()
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return {}
    e_shoff = struct.unpack_from("<Q", data, 0x28)[0]
    e_shentsize = struct.unpack_from("<H", data, 0x3A)[0]
    e_shnum = struct.unpack_from("<H", data, 0x3C)[0]
    e_shstrndx = struct.unpack_from("<H", data, 0x3E)[0]
    if not e_shoff or not e_shnum or e_shstrndx >= e_shnum:
        return {}
    secs = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        if off + 64 > len(data):
            return {}
        sh_name = struct.unpack_from("<I", data, off)[0]
        sh_offset = struct.unpack_from("<Q", data, off + 24)[0]
        sh_size = struct.unpack_from("<Q", data, off + 32)[0]
        secs.append((sh_name, sh_offset, sh_size))
    s_off, s_size = secs[e_shstrndx][1], secs[e_shstrndx][2]
    shstr = data[s_off:s_off + s_size]

    def sec_name(idx: int) -> str:
        if idx >= len(shstr):
            return ""
        end = shstr.find(b"\0", idx)
        if end < 0:
            end = len(shstr)
        return shstr[idx:end].decode("utf-8", "replace")

    for sh_name, sh_offset, sh_size in secs:
        if sec_name(sh_name) != ".modinfo":
            continue
        info: dict[str, str] = {}
        blob = data[sh_offset:sh_offset + sh_size]
        for part in blob.split(b"\0"):
            if b"=" not in part:
                continue
            k, v = part.split(b"=", 1)
            info[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
        return info
    return {}


def lz4_compress_block(src: bytes) -> bytes:
    """Simple greedy LZ4 block compressor (standard LZ4 block format)."""
    n = len(src)
    out = bytearray()
    if n == 0:
        return bytes(out)
    table: dict[bytes, int] = {}
    anchor = 0
    i = 0
    limit = n - 12
    max_literals_end = n - 5
    while i < limit:
        key = src[i:i + 4]
        cand = table.get(key)
        table[key] = i
        if cand is not None and i - cand <= 65535:
            max_ml = max_literals_end - i
            if max_ml >= 4 and src[cand:cand + 4] == key:
                ml = 4
                while ml < max_ml and src[cand + ml] == src[i + ml]:
                    ml += 1
                lit_len = i - anchor
                tok_lit = min(lit_len, 15)
                tok_match = min(ml - 4, 15)
                out.append((tok_lit << 4) | tok_match)
                if lit_len >= 15:
                    rem = lit_len - 15
                    while rem >= 255:
                        out.append(255)
                        rem -= 255
                    out.append(rem)
                out.extend(src[anchor:i])
                off = i - cand
                out.append(off & 0xFF)
                out.append((off >> 8) & 0xFF)
                if ml - 4 >= 15:
                    rem = ml - 4 - 15
                    while rem >= 255:
                        out.append(255)
                        rem -= 255
                    out.append(rem)
                end = i + ml
                j = i + 1
                while j < end and j < limit:
                    table[src[j:j + 4]] = j
                    j += 1
                i = end
                anchor = i
                continue
        i += 1
    lit_len = n - anchor
    tok_lit = min(lit_len, 15)
    out.append(tok_lit << 4)
    if lit_len >= 15:
        rem = lit_len - 15
        while rem >= 255:
            out.append(255)
            rem -= 255
        out.append(rem)
    out.extend(src[anchor:n])
    return bytes(out)


def lz4_legacy_compress(data: bytes, chunk_size: int = 4 * 1024 * 1024) -> bytes:
    out = bytearray(b"\x02\x21\x4c\x18")
    for off in range(0, len(data), chunk_size):
        chunk = data[off:off + chunk_size]
        block = lz4_compress_block(chunk)
        out.extend(struct.pack("<I", len(block)))
        out.extend(block)
    return bytes(out)


def lz4_block_decompress(src: bytes, cap: int) -> bytes:
    dst = bytearray()
    i = 0
    n = len(src)
    while i < n:
        tok = src[i]
        i += 1
        ll = tok >> 4
        if ll == 15:
            while True:
                b = src[i]
                i += 1
                ll += b
                if b != 255:
                    break
        dst.extend(src[i:i + ll])
        i += ll
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8)
        i += 2
        if off == 0:
            raise ValueError("LZ4 offset 0")
        ml = tok & 15
        if ml == 15:
            while True:
                b = src[i]
                i += 1
                ml += b
                if b != 255:
                    break
        ml += 4
        start = len(dst) - off
        if start < 0:
            raise ValueError("LZ4 bad offset")
        for k in range(ml):
            dst.append(dst[start + k])
        if len(dst) > cap:
            raise ValueError("LZ4 cap exceeded")
    return bytes(dst)


def lz4_legacy_decompress(data: bytes) -> bytes:
    if data[:4] != b"\x02\x21\x4c\x18":
        raise ValueError(f"not LZ4 legacy: {data[:4].hex()}")
    out = bytearray()
    o = 4
    while o + 4 <= len(data):
        sz = struct.unpack_from("<I", data, o)[0]
        o += 4
        if sz == 0:
            break
        block = data[o:o + sz]
        if len(block) != sz:
            raise ValueError("truncated LZ4 block")
        out.extend(lz4_block_decompress(block, 1 << 28))
        o += sz
    return bytes(out)


def cpio_newc(entries: list[tuple[str, int, bytes]]) -> bytes:
    """entries: (path, mode, data); mode includes file type bits."""
    # Build directory set from file paths.
    all_entries: dict[str, tuple[int, bytes]] = {}
    for path, mode, data in entries:
        p = path.strip("/")
        parts = p.split("/")
        for k in range(1, len(parts)):
            d = "/".join(parts[:k])
            all_entries.setdefault(d, (0o040755, b""))
        all_entries[p] = (mode, data)
    out = bytearray()
    ino = 1
    for name in sorted(all_entries):
        mode, data = all_entries[name]
        is_dir = (mode & 0o170000) == 0o040000
        name_b = name.encode("utf-8") + b"\0"
        fields = [
            ino, mode, 0, 0, 2 if is_dir else 1, 0, len(data),
            0, 0, 0, 0, len(name_b), 0,
        ]
        hdr = b"070701" + b"".join(f"{x:08x}".encode() for x in fields)
        out.extend(hdr)
        out.extend(name_b)
        while len(out) % 4:
            out.append(0)
        out.extend(data)
        while len(out) % 4:
            out.append(0)
        ino += 1
    # TRAILER
    fields = [0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 11, 0]
    out.extend(b"070701" + b"".join(f"{x:08x}".encode() for x in fields))
    out.extend(b"TRAILER!!!\0")
    while len(out) % 4:
        out.append(0)
    return bytes(out)


def resolve_kernel_root(path: Path) -> Path:
    if (path / "out_sprd").is_dir():
        path = path / "out_sprd"
    dtb = path / "arch/arm64/boot/dts/sprd/ums9620-q968.dtb"
    if not dtb.is_file():
        found = list(path.rglob("ums9620-q968.dtb"))
        if not found:
            raise SystemExit(f"ums9620-q968.dtb not found under {path}")
        dtb = found[0]
        path = dtb.parents[5]
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kernel-out", required=True, help="Kernel out_sprd directory or artifact root containing out_sprd")
    ap.add_argument("--output", default=str(ROOT / "out/vendor_boot.img"))
    ap.add_argument("--vbmeta", default=str(ROOT / "prebuilt/vendor_boot_vbmeta.bin"))
    ap.add_argument("--dtb", help="Override DTB path (default <kernel-out>/arch/arm64/boot/dts/sprd/ums9620-q968.dtb)")
    ap.add_argument("--part-size", type=int, default=None)
    ap.add_argument("--info-json", default=None)
    args = ap.parse_args()

    board_path = ROOT / "BoardConfig.mk"
    board = parse_make(board_path)
    part_size = args.part_size or int(board.get("BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE", "104857600"), 0)
    base = int(board.get("BOARD_KERNEL_BASE", "0"), 0)
    kernel_addr = base + int(board.get("BOARD_KERNEL_OFFSET", "0x8000"), 0)
    ramdisk_addr = base + int(board.get("BOARD_RAMDISK_OFFSET", "0x05400000"), 0)
    tags_addr = base + int(board.get("BOARD_TAGS_OFFSET", "0x100"), 0)
    dtb_addr = base + int(board.get("BOARD_DTB_OFFSET", "0x01f00000"), 0)
    cmdline = board.get("BOARD_KERNEL_CMDLINE", "console=ttyS1,115200n8 buildvariant=user")

    kernel_root = resolve_kernel_root(Path(args.kernel_out))
    dtb_path = Path(args.dtb) if args.dtb else kernel_root / "arch/arm64/boot/dts/sprd/ums9620-q968.dtb"
    if not dtb_path.is_file():
        raise SystemExit(f"DTB not found: {dtb_path}")
    dtb = dtb_path.read_bytes()

    all_ko: dict[str, Path] = {}
    for p in sorted(kernel_root.rglob("*.ko")):
        if p.name in all_ko:
            raise SystemExit(f"duplicate module filename: {p} and {all_ko[p.name]}")
        all_ko[p.name] = p
    if not all_ko:
        raise SystemExit(f"no .ko modules under {kernel_root}")

    boot_modules = [x for x in board.get("BOOT_KERNEL_MODULES", "").split() if x.endswith(".ko")]
    if not boot_modules:
        raise SystemExit("BOOT_KERNEL_MODULES is empty or not parsed")
    allow_missing = board.get("BOARD_KERNEL_MODULES_LOAD_ALLOW_MISSING", "") == "true"

    deps: dict[str, list[str]] = {}
    for name, p in all_ko.items():
        info = parse_modinfo(p)
        dep_names = []
        for d in (info.get("depends", "") or "").split(","):
            d = d.strip()
            if not d:
                continue
            cand = d + ".ko"
            if cand not in all_ko:
                alt = d.replace("-", "_") + ".ko"
                if alt in all_ko:
                    cand = alt
                else:
                    cand = None
            if cand:
                dep_names.append(cand)
            else:
                print(f"WARN: {name} depends on missing module {d}", file=sys.stderr)
        deps[name] = dep_names

    order: list[str] = []
    visited: set[str] = set()
    visiting: set[str] = set()

    def visit(name: str) -> None:
        if name in visited or name in visiting:
            return
        visiting.add(name)
        for d in deps.get(name, []):
            if d in all_ko:
                visit(d)
        visiting.discard(name)
        visited.add(name)
        order.append(name)

    for m in boot_modules:
        if m not in all_ko:
            msg = f"listed boot module missing from kernel output: {m}"
            if allow_missing:
                print("WARN: " + msg, file=sys.stderr)
                continue
            raise SystemExit(msg)
        visit(m)

    # Build vendor ramdisk files.
    entries: list[tuple[str, int, bytes]] = []

    def add_file(rel: str, data: bytes, mode: int = 0o100644) -> None:
        entries.append((rel, mode, data))

    rootdir = ROOT / "rootdir/etc"
    fstab = rootdir / "fstab.YQ5"
    if not fstab.is_file():
        raise SystemExit(f"missing {fstab}")
    add_file("first_stage_ramdisk/fstab.YQ5", fstab.read_bytes())
    for name in ("init.recovery.YQ5.rc", "init.recovery.common.rc", "ueventd.YQ5.rc", "prop.default"):
        p = rootdir / name
        if p.is_file():
            add_file(name, p.read_bytes())
        elif name in ("init.recovery.YQ5.rc", "prop.default"):
            raise SystemExit(f"missing {p}")

    for name in order:
        add_file(f"lib/modules/{name}", all_ko[name].read_bytes())

    load_txt = ("\n".join(order) + "\n").encode()
    add_file("lib/modules/modules.load", load_txt)
    add_file("lib/modules/modules.load.recovery", load_txt)
    dep_lines = []
    for name in order:
        ds = " ".join(d for d in deps.get(name, []) if d in visited)
        dep_lines.append(f"{name}: {ds}".rstrip())
    add_file("lib/modules/modules.dep", ("\n".join(dep_lines) + "\n").encode())

    cpio = cpio_newc(entries)
    lz4 = lz4_legacy_compress(cpio)
    if lz4_legacy_decompress(lz4) != cpio:
        raise SystemExit("internal LZ4 self-test failed")

    vbmeta_path = Path(args.vbmeta)
    if not vbmeta_path.is_file():
        raise SystemExit(f"missing vbmeta blob: {vbmeta_path}")
    vbmeta = vbmeta_path.read_bytes()
    if vbmeta[:4] != b"AVB0":
        raise SystemExit(f"vbmeta blob is not AVB0: {vbmeta[:4]!r}")

    hdr = bytearray(HEADER_V4_SIZE)
    hdr[0:8] = b"VNDRBOOT"
    struct.pack_into("<IIIII", hdr, 8, 4, PAGE, kernel_addr, ramdisk_addr, len(lz4))
    cmd_b = cmdline.encode("ascii")
    if len(cmd_b) >= 2048:
        raise SystemExit("cmdline too long")
    hdr[28:28 + len(cmd_b)] = cmd_b
    struct.pack_into("<I", hdr, 2076, tags_addr)
    struct.pack_into("<II", hdr, 2096, HEADER_V4_SIZE, len(dtb))
    struct.pack_into("<Q", hdr, 2104, dtb_addr)
    struct.pack_into("<IIII", hdr, 2112, 108, 1, 108, 0)

    vr_off = PAGE
    dtb_off = align(vr_off + len(lz4))
    table_off = align(dtb_off + len(dtb))
    content_end = align(table_off + 108)
    if content_end + len(vbmeta) + 64 > part_size:
        raise SystemExit(f"content {content_end}+vbmeta {len(vbmeta)} exceeds partition {part_size}")

    out = bytearray(part_size)
    out[0:HEADER_V4_SIZE] = hdr
    out[vr_off:vr_off + len(lz4)] = lz4
    out[dtb_off:dtb_off + len(dtb)] = dtb
    entry = bytearray(108)
    struct.pack_into("<III", entry, 0, len(lz4), 0, VENDOR_RAMDISK_TYPE_PLATFORM)
    out[table_off:table_off + 108] = entry
    out[content_end:content_end + len(vbmeta)] = vbmeta
    foot = bytearray(64)
    foot[0:4] = b"AVBf"
    struct.pack_into(">II", foot, 4, 1, 0)
    struct.pack_into(">QQQ", foot, 12, content_end, content_end, len(vbmeta))
    out[part_size - 64:part_size] = foot

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(out)

    # Self-check header/layout and re-decompress ramdisk.
    assert out[:8] == b"VNDRBOOT"
    assert out[vr_off:vr_off + len(lz4)] == lz4
    assert out[dtb_off:dtb_off + len(dtb)] == dtb
    assert lz4_legacy_decompress(bytes(out[vr_off:vr_off + len(lz4)])) == cpio
    assert out[content_end:content_end + len(vbmeta)] == vbmeta
    assert out[-64:] == foot

    info = {
        "output": str(out_path),
        "size": len(out),
        "sha256": hashlib.sha256(out).hexdigest(),
        "header_version": 4,
        "page_size": PAGE,
        "kernel_addr": f"0x{kernel_addr:x}",
        "ramdisk_addr": f"0x{ramdisk_addr:x}",
        "tags_addr": f"0x{tags_addr:x}",
        "dtb_addr": f"0x{dtb_addr:x}",
        "cmdline": cmdline,
        "vendor_ramdisk_size": len(lz4),
        "vendor_ramdisk_cpio_size": len(cpio),
        "dtb_size": len(dtb),
        "dtb_sha256": hashlib.sha256(dtb).hexdigest(),
        "content_end": content_end,
        "vbmeta_size": len(vbmeta),
        "vbmeta_sha256": hashlib.sha256(vbmeta).hexdigest(),
        "modules_listed": len(boot_modules),
        "modules_in_ramdisk": len(order),
        "modules": order,
        "ramdisk_files": sorted(name for name, _, _ in entries),
    }
    if args.info_json:
        Path(args.info_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.info_json).write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(f"vendor_boot: {out_path} size={len(out)} sha256={info['sha256']}")
    print(f"header: v4 page=4096 kernel_addr=0x{kernel_addr:x} ramdisk_addr=0x{ramdisk_addr:x} "
          f"tags_addr=0x{tags_addr:x} dtb_addr=0x{dtb_addr:x}")
    print(f"ramdisk: lz4={len(lz4)} cpio={len(cpio)} files={len(entries)} modules={len(order)} (listed={len(boot_modules)})")
    print(f"dtb: {len(dtb)} sha256={info['dtb_sha256'][:16]} vbmeta: {len(vbmeta)} content_end={content_end}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
