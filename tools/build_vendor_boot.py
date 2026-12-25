#!/usr/bin/env python3
"""Build a LineageOS 20 vendor_boot.img for Sunelan Q968 (YQ5).

This repository only builds the vendor_boot image (no boot/dtbo/full ROM).
Inputs:
  * kernel build output (out_sprd) containing the Q968 DTB and .ko modules
  * device tree files under rootdir/etc and prebuilt/vendor_boot_vbmeta.bin
  * BoardConfig.mk offsets/cmdline/module list/partition size
  * optional recovery root (--recovery-root / --recovery-archive) from a
    full LineageOS build; without it the image is boot-only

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
import tarfile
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
    """Greedy LZ4 block compressor (standard LZ4 block format)."""
    n = len(src)
    out = bytearray()
    if n == 0:
        return bytes(out)
    # Fixed 64K-entry hash table avoids the huge dict/CPU cost on the
    # ~90 MiB recovery ramdisk while producing standard LZ4 blocks.
    table = [-1] * 65536
    anchor = 0
    i = 0
    limit = n - 12
    max_end = n - 5

    def hash4(pos: int) -> int:
        seq = (src[pos] | (src[pos + 1] << 8) |
               (src[pos + 2] << 16) | (src[pos + 3] << 24))
        return ((seq * 2654435761) & 0xFFFFFFFF) >> 16

    while i < limit:
        h = hash4(i)
        cand = table[h]
        table[h] = i
        if cand < 0 or i - cand > 65535 or src[cand:cand + 4] != src[i:i + 4]:
            i += 1
            continue
        max_ml = max_end - i
        if max_ml < 4:
            break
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
        i += ml
        anchor = i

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


def normalize_rel(name: str) -> str:
    parts = []
    for p in name.replace("\\", "/").split("/"):
        if p in ("", ".", ".."):
            continue
        parts.append(p)
    return "/".join(parts)


def load_recovery_archive(path: Path) -> list[tuple[str, int, bytes]]:
    """Load a recovery root tar archive (including xz/gz) with modes/symlinks."""
    entries: list[tuple[str, int, bytes]] = []
    with tarfile.open(path, "r:*") as tf:
        for m in tf.getmembers():
            rel = normalize_rel(m.name)
            if not rel or rel == "TRAILER!!!":
                continue
            # Kernel modules are replaced by the 5.15 artifact module set.
            if rel == "lib/modules" or rel.startswith("lib/modules/"):
                continue
            perm = m.mode & 0o7777
            if m.isdir():
                mode = 0o040000 | (perm or 0o755)
                data = b""
            elif m.issym():
                mode = 0o120000 | (perm or 0o777)
                data = m.linkname.encode("utf-8", "surrogateescape")
            elif m.isfile():
                mode = 0o100000 | (perm or 0o644)
                f = tf.extractfile(m)
                data = f.read() if f is not None else b""
            else:
                continue
            entries.append((rel, mode, data))
    if not entries:
        raise SystemExit(f"recovery archive is empty: {path}")
    return entries


def load_recovery_directory(root: Path) -> list[tuple[str, int, bytes]]:
    """Fallback for an extracted recovery root directory (POSIX hosts)."""
    entries: list[tuple[str, int, bytes]] = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel == "lib/modules" or rel.startswith("lib/modules/"):
            continue
        st = p.lstat()
        perm = st.st_mode & 0o7777
        if p.is_symlink():
            mode = 0o120000 | (perm or 0o777)
            data = p.readlink().as_posix().encode("utf-8", "surrogateescape")
        elif p.is_dir():
            mode = 0o040000 | (perm or 0o755)
            data = b""
        else:
            mode = 0o100000 | (perm or 0o644)
            data = p.read_bytes()
        entries.append((rel, mode, data))
    if not entries:
        raise SystemExit(f"recovery root is empty: {root}")
    return entries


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
    ap.add_argument("--recovery-archive", default=None,
                    help="Optional recovery root tar(.xz) with recovery binaries/theme/first_stage files")
    ap.add_argument("--recovery-root", help="Optional extracted recovery root directory (instead of --recovery-archive)")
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
    vendor_modules = [x for x in board.get("BOARD_VENDOR_KERNEL_MODULES_LOAD", "").split() if x.endswith(".ko")]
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

    def topo_order(start: list[str]) -> list[str]:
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

        for m in start:
            visit(m)
        return order

    existing_boot: list[str] = []
    missing_boot: list[str] = []
    for m in boot_modules:
        if m not in all_ko:
            missing_boot.append(m)
            msg = f"listed boot module missing from kernel output: {m}"
            if allow_missing:
                print("WARN: " + msg, file=sys.stderr)
                continue
            raise SystemExit(msg)
        existing_boot.append(m)
    missing_vendor: list[str] = []
    for m in vendor_modules:
        if m not in all_ko:
            missing_vendor.append(m)
            msg = f"listed vendor module missing from kernel output: {m}"
            if allow_missing:
                print("WARN: " + msg, file=sys.stderr)
            else:
                raise SystemExit(msg)

    boot_order = topo_order(existing_boot)
    all_order = topo_order(sorted(all_ko))

    # Optional recovery root (supplied by full LineageOS builds via
    # --recovery-root out/recovery/root). The lightweight CI build is
    # boot-only and does not include a recovery binary.
    if args.recovery_root:
        recovery_path = Path(args.recovery_root)
        if not recovery_path.is_dir():
            raise SystemExit(f"recovery root directory not found: {recovery_path}")
        recovery_entries = load_recovery_directory(recovery_path)
        recovery_source = str(recovery_path)
        recovery_sha256 = None
    elif args.recovery_archive:
        recovery_path = Path(args.recovery_archive)
        if not recovery_path.is_file():
            raise SystemExit(f"missing recovery archive: {recovery_path}")
        recovery_entries = load_recovery_archive(recovery_path)
        recovery_source = str(recovery_path)
        recovery_sha256 = hashlib.sha256(recovery_path.read_bytes()).hexdigest()
    else:
        recovery_entries = []
        recovery_source = None
        recovery_sha256 = None

    # Build vendor ramdisk files: recovery root first, then device-tree
    # rootdir overrides, then the complete 5.15 module set.
    entries: list[tuple[str, int, bytes]] = []
    for rel, mode, data in recovery_entries:
        if rel == "lib/modules" or rel.startswith("lib/modules/"):
            continue
        entries.append((rel, mode, data))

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
        else:
            print(f"WARN: missing rootdir override {p}", file=sys.stderr)

    # Package every module from the kernel artifact so the full Q968 5.15
    # module set is present; modules.load is the boot closure while
    # modules.load.recovery covers all artifact modules in dependency order.
    for name in all_order:
        add_file(f"lib/modules/{name}", all_ko[name].read_bytes())

    add_file("lib/modules/modules.load", ("\n".join(boot_order) + "\n").encode())
    add_file("lib/modules/modules.load.recovery", ("\n".join(all_order) + "\n").encode())
    dep_lines = []
    for name in all_order:
        ds = " ".join(f"/lib/modules/{d}" for d in deps.get(name, []) if d in all_ko)
        dep_lines.append(f"/lib/modules/{name}: {ds}".rstrip())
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
        "vendor_modules_listed": len(vendor_modules),
        "modules_in_ramdisk": len(all_order),
        "boot_modules_loaded": len(boot_order),
        "modules": all_order,
        "modules_load_boot": boot_order,
        "modules_load_recovery": all_order,
        "recovery_source": recovery_source,
        "recovery_sha256": recovery_sha256,
        "ramdisk_entry_count": len(entries),
        "ramdisk_files": sorted(set(name for name, _, _ in entries)),
    }
    if args.info_json:
        Path(args.info_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.info_json).write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(f"vendor_boot: {out_path} size={len(out)} sha256={info['sha256']}")
    print(f"header: v4 page=4096 kernel_addr=0x{kernel_addr:x} ramdisk_addr=0x{ramdisk_addr:x} "
          f"tags_addr=0x{tags_addr:x} dtb_addr=0x{dtb_addr:x}")
    print(f"ramdisk: lz4={len(lz4)} cpio={len(cpio)} entries={len(entries)} "
          f"modules={len(all_order)} boot_load={len(boot_order)} "
          f"(listed boot={len(boot_modules)} vendor={len(vendor_modules)})")
    print(f"dtb: {len(dtb)} sha256={info['dtb_sha256'][:16]} vbmeta: {len(vbmeta)} content_end={content_end}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
