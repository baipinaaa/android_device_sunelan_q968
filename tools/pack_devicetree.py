#!/usr/bin/env python3
"""Pack Q968 base DTB / overlay DTBO images from dtb.cfg / dtbo.cfg.

This is a local/CI helper around the bundled AOSP mkdtboimg.py (the same
format used by LineageOS `BOARD_DTB_CFG` / `BOARD_DTBO_CFG`). It does not
build the kernel: point --dtb-dir at the kernel build output directory that
contains `sprd/ums9620-q968.dtb` and `sprd/ums9620-q968-overlay.dtbo`.

Outputs (under --out-dir):
  dtb.img    from dtb.cfg    (base DTB table, page_size=2048, version=0)
  dtbo.img   from dtbo.cfg   (overlay table, id=0x2700)
"""

from __future__ import annotations

import argparse
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MCP = ROOT / "tools/third_party/mkdtboimg.py"
DT_TABLE_MAGIC = 0xD7B7AB1E


def parse_cfg(path: Path):
    """Parse the small subset of mkdtboimg cfg_create syntax we use."""
    page_size = None
    version = None
    entries = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if line[0].isspace():
            if not entries:
                m = re.match(r"\s*(page_size|version)\s*=\s*(\d+)\s*$", line)
                if m:
                    if m.group(1) == "page_size":
                        page_size = int(m.group(2))
                    else:
                        version = int(m.group(2))
                    continue
            m = re.match(r"\s*(\w+)\s*=\s*(0x[0-9a-fA-F]+|\d+)\s*$", line)
            if not m or not entries:
                raise SystemExit(f"{path}: cannot parse config line: {raw!r}")
            entries[-1][m.group(1)] = int(m.group(2), 0)
        else:
            entries.append({"filename": line.strip(), "props": {}})
    for e in entries:
        e.update(e.pop("props"))
    if page_size is None or version is None or not entries:
        raise SystemExit(f"{path}: missing page_size/version/entries")
    return {"page_size": page_size, "version": version, "entries": entries}


def parse_image_header(path: Path):
    data = path.read_bytes()[:32]
    if len(data) < 32:
        raise SystemExit(f"{path}: too short")
    magic, total, hdr, esz, cnt, off, pg, ver = struct.unpack(">8I", data)
    if magic != DT_TABLE_MAGIC:
        raise SystemExit(f"{path}: bad dt_table magic 0x{magic:08x}")
    if hdr != 32 or esz != 32:
        raise SystemExit(f"{path}: unexpected header/entry size {hdr}/{esz}")
    table = path.read_bytes()
    ids = []
    for i in range(cnt):
        vals = struct.unpack_from(">8I", table, off + i * esz)
        ids.append({"id": vals[2], "rev": vals[3], "size": vals[0], "offset": vals[1]})
    return {"total_size": total, "header_size": hdr, "entry_size": esz,
            "entry_count": cnt, "entries_offset": off, "page_size": pg,
            "version": ver, "entries": ids, "file_size": len(table)}


def build(cfg_path: Path, dtb_dir: Path, out_img: Path, expected_id=None):
    cfg = parse_cfg(cfg_path)
    for ent in cfg["entries"]:
        if not (dtb_dir / ent["filename"]).is_file():
            raise SystemExit(f"missing input DTB {dtb_dir / ent['filename']}")
    out_img.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(MCP), "cfg_create", str(out_img),
           "--dtb-dir", str(dtb_dir), str(cfg_path)]
    subprocess.run(cmd, check=True)
    hdr = parse_image_header(out_img)
    if hdr["page_size"] != cfg["page_size"] or hdr["version"] != cfg["version"]:
        raise SystemExit(f"{out_img}: header mismatch {hdr}")
    if hdr["total_size"] != hdr["file_size"]:
        raise SystemExit(f"{out_img}: total_size {hdr['total_size']} != file size {hdr['file_size']}")
    if len(hdr["entries"]) != len(cfg["entries"]):
        raise SystemExit(f"{out_img}: entry count mismatch")
    for got, want in zip(hdr["entries"], cfg["entries"]):
        wid = want.get("id", 0)
        if got["id"] != wid:
            raise SystemExit(f"{out_img}: entry id 0x{got['id']:x} != cfg 0x{wid:x}")
        if got["offset"] < hdr["entries_offset"] + hdr["entry_count"] * hdr["entry_size"]:
            raise SystemExit(f"{out_img}: entry offset overlaps table: 0x{got['offset']:x}")
        if got["offset"] + got["size"] > hdr["total_size"]:
            raise SystemExit(f"{out_img}: entry 0x{got['offset']:x}+0x{got['size']:x} past end")
    if expected_id is not None and hdr["entries"][0]["id"] != expected_id:
        raise SystemExit(f"{out_img}: expected id 0x{expected_id:x}")
    return hdr


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dtb-dir", type=Path, required=True,
                    help="kernel build dts output directory containing sprd/")
    ap.add_argument("--out-dir", type=Path, default=ROOT.parent / "out/q968-dt",
                    help="output directory (default Lineageos_work/out/q968-dt)")
    ap.add_argument("--check-only", action="store_true",
                    help="parse configs and verify inputs, do not write images")
    args = ap.parse_args()
    dtb_cfg = ROOT / "dtb.cfg"
    dtbo_cfg = ROOT / "dtbo.cfg"
    print("dtb.cfg :", parse_cfg(dtb_cfg))
    print("dtbo.cfg:", parse_cfg(dtbo_cfg))
    if args.check_only:
        for cfgp in (dtb_cfg, dtbo_cfg):
            for ent in parse_cfg(cfgp)["entries"]:
                p = args.dtb_dir / ent["filename"]
                print(("found " if p.is_file() else "MISSING ") + str(p))
        return 0
    hdr = build(dtb_cfg, args.dtb_dir, args.out_dir / "dtb.img", expected_id=0)
    print("dtb.img :", hdr)
    hdr = build(dtbo_cfg, args.dtb_dir, args.out_dir / "dtbo.img", expected_id=0x2700)
    print("dtbo.img:", hdr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
