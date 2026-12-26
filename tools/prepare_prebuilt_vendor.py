#!/usr/bin/env python3
"""Prepare Q968 stock vendor/odm EROFS images for LineageOS 20.

Q968 / YQ5 / UMS9620 Android 13 base. The stock partitions are the source of
truth; this script applies only the verified Q968 changes:

  * vendor/etc/fstab.YQ5: strip AVB policy flags (los vbmeta is generated)
  * vendor/build.prop: disable Unisoc sr/enhance/HDR; keep stock
    sys.usb.controller=musb-hdrc.0.auto (5.15 UDC is a runtime check item)
  * remove the absent face HAL/declaration, KEEP fingerprint HALs
  * vendor/etc/init/charge.rc: hand charging to LineageOS /system/bin/charger
  * vendor/etc/init/hw/init.YQ5.rc: keep torch sysfs writable, no TCL
    keyboard/keypad settings
  * odm: keep stock 136 dpi, target-level 6 and Android 13 precompiled
    sepolicy (LOS20 is Android 13); verify only.

Inputs can be the workspace extraction (`twrp/extract/vendor`, `twrp/extract/odm`)
and/or stock EROFS partition images (`twrp/extract/super/{vendor,odm}_a.img`).
`--dry-run` performs no large copy/repack and verifies via twrp/tools/erofs.py.
`--repack` needs mkfs.erofs (erofs-utils) and writes the images under the
LineageOS workspace's proprietary_vendor_sunelan_q968/prebuilt directory.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

DEVICE_DIR = Path(__file__).resolve().parent.parent
LINEAGE_ROOT = DEVICE_DIR.parent
PROJECT_ROOT = LINEAGE_ROOT.parent
DEFAULT_OUT = LINEAGE_ROOT / "proprietary_vendor_sunelan_q968"
DEFAULT_EXTRACT = PROJECT_ROOT / "twrp/extract"
VENDOR_PARTITION_SIZE = 516657152
ODM_PARTITION_SIZE = 237281280

FACE_FILES = (
    "etc/init/face-default.rc",
    "etc/vintf/manifest/face-default.xml",
    "etc/permissions/android.hardware.biometrics.face.xml",
)

FINGERPRINT_FILES = (
    "etc/init/android.hardware.biometrics.fingerprint@2.1-service.rc",
    "etc/init/vendor-fingerprintmmi-default.rc",
    "etc/permissions/android.hardware.fingerprint.xml",
    "etc/vintf/manifest/android.hardware.biometrics.fingerprint@2.1-service.xml",
    "etc/vintf/manifest/vendor-fingerprintmmi-default.xml",
)

VENDOR_PATCH_FILES = (
    "etc/fstab.YQ5",
    "build.prop",
    "etc/init/charge.rc",
    "etc/init/hw/init.YQ5.rc",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_erofs():
    """Load the workspace's read-only EROFS helper (no pip dependencies)."""
    candidates = [
        Path(os.environ.get("Q968_TWRP_TOOLS", "")) / "erofs.py",
        PROJECT_ROOT / "twrp/tools/erofs.py",
    ]
    for cand in candidates:
        if cand and cand.is_file():
            spec = importlib.util.spec_from_file_location("q968_erofs", cand)
            mod = importlib.util.module_from_spec(spec)
            assert spec.loader is not None
            spec.loader.exec_module(mod)
            return mod
    return None


class Source:
    """Uniform read-only view over extracted root dir or EROFS image."""

    def __init__(self, name: str, root: Path | None, image: Path | None):
        self.name = name
        self.root = root
        self.image = image
        self.fs = None
        self.erofs = None
        if image is not None and image.is_file():
            self.erofs = load_erofs()
            if self.erofs is None:
                raise SystemExit(f"{image}: need twrp/tools/erofs.py for image dry-run")
            self.fs = self.erofs.Erofs(str(image))
        elif root is None or not root.is_dir():
            raise SystemExit(f"{name}: no root dir or EROFS image supplied")

    def close(self):
        if self.fs is not None:
            self.fs.close()

    def _nid(self, rel: str):
        nid = self.fs.root_nid
        for part in rel.strip("/").split("/"):
            entries = self.fs.listdir(nid)
            if part not in entries:
                return None
            nid = entries[part][0]
        return nid

    def image_read(self, rel: str) -> bytes | None:
        if self.fs is None:
            return None
        nid = self._nid(rel)
        if nid is None:
            return None
        info = self.fs.inode(nid)
        if info["mode"] & 0xF000 != 0x8000:
            return None
        return self.fs.read_file(info)

    def read(self, rel: str) -> bytes:
        data = self.image_read(rel)
        if data is not None:
            return data
        if self.root is not None:
            p = self.root / rel
            if p.is_file():
                return p.read_bytes()
        raise FileNotFoundError(f"{self.name}:{rel}")

    def exists(self, rel: str) -> bool:
        if self.root is not None and (self.root / rel).exists():
            return True
        if self.fs is not None:
            try:
                return self._nid(rel) is not None
            except KeyError:
                return False
        return False

    def sha(self, rel: str):
        try:
            return sha256(self.read(rel))
        except FileNotFoundError:
            return None


def fstab_strip_avb(text: str) -> str:
    text = re.sub(r",?avb_keys=[^,\s]+", "", text)
    text = re.sub(r",?avb=[^,\s]+", "", text)
    return text.replace(",,", ",")


def patch_text(rel: str, text: str) -> tuple[str, list[str]]:
    notes = []
    if rel == "etc/fstab.YQ5":
        new = fstab_strip_avb(text)
        if new != text:
            notes.append("stripped avb=/avb_keys= from vendor fstab")
        return new, notes
    if rel == "build.prop":
        new = text
        for src, dst in (
            ("ro.vendor.display.sr=true", "ro.vendor.display.sr=false"),
            ("ro.vendor.displayenhance=true", "ro.vendor.displayenhance=false"),
            ("ro.surface_flinger.has_HDR_display=true", "ro.surface_flinger.has_HDR_display=false"),
        ):
            if src in new:
                new = new.replace(src, dst)
                notes.append(f"{src} -> {dst}")
        if "sys.usb.controller=musb-hdrc.0.auto" in new:
            notes.append("kept sys.usb.controller=musb-hdrc.0.auto (runtime UDC check item)")
        return new, notes
    if rel == "etc/init/charge.rc":
        new = text.replace("    wait_for_prop vendor.all.modules.ready 1\n", "")
        new = new.replace("    start vendor.charge\n", "    class_start charger\n")
        if new != text:
            notes.append("charging handed to LineageOS class charger")
        return new, notes
    if rel == "etc/init/hw/init.YQ5.rc":
        new = text
        if "chmod 0666 /sys/class/leds/torch/brightness" in new and \
           "chown system system /sys/class/leds/torch/brightness" not in new:
            new = new.replace(
                "    chmod 0666 /sys/class/leds/torch/brightness",
                "    chown system system /sys/class/leds/torch/brightness\n"
                "    chmod 0666 /sys/class/leds/torch/brightness",
            )
            notes.append("added torch LED chown (chmod already present)")
        return new, notes
    return text, notes


def make_plan(src: Source, kind: str) -> dict:
    """Compute a patch plan without modifying the source."""
    changes: dict[str, bytes | None] = {}
    notes: dict[str, list[str]] = {}
    if kind == "odm":
        checks = {}
        for rel in ("etc/build.prop", "etc/vintf/manifest/manifest_kernel.xml"):
            if src.exists(rel):
                data = src.read(rel).decode("utf-8", "replace")
                if rel.endswith("build.prop"):
                    m = re.search(r"^ro\.sf\.lcd_density=([^\n]+)", data, re.M)
                    checks[rel] = {"density": m.group(1) if m else None}
                    if m and m.group(1) != "136":
                        raise SystemExit(f"odm stock density changed unexpectedly: {m.group(1)}")
                else:
                    m = re.search(r'target-level="(\d+)"', data)
                    checks[rel] = {"target_level": m.group(1) if m else None}
                    if m and m.group(1) != "6":
                        raise SystemExit(f"odm stock target-level changed unexpectedly: {m.group(1)}")
        precompiled = src.exists("etc/selinux/precompiled_sepolicy")
        return {"changes": {}, "notes": {}, "checks": checks,
                "precompiled_sepolicy_kept": precompiled}

    for rel in VENDOR_PATCH_FILES:
        if not src.exists(rel):
            raise SystemExit(f"vendor:{rel} missing in stock source")
        old = src.read(rel)
        new_text, n = patch_text(rel, old.decode("utf-8", "replace"))
        new = new_text.encode("utf-8")
        if n:
            notes[rel] = n
        if new != old:
            changes[rel] = new
    for rel in FACE_FILES:
        if src.exists(rel):
            changes[rel] = None
            notes[rel] = ["removed absent face HAL artifact"]
    for rel in FINGERPRINT_FILES:
        if not src.exists(rel):
            raise SystemExit(f"Q968 fingerprint HAL file missing: vendor:{rel}")
    # Must not remove fingerprint files.
    if any(rel in changes for rel in FINGERPRINT_FILES):
        raise SystemExit("internal error: fingerprint HAL would be removed")
    return {"changes": changes, "notes": notes, "checks": {}}


def collect_meta(src: Source, kind: str, mount: str) -> list[str]:
    """Collect uid/gid/mode/xattr-free fs_config lines from the stock image."""
    if src.fs is None:
        # fall back to filesystem metadata when only extracted roots exist
        out = [f"/ {os.stat(src.root).st_uid} {os.stat(src.root).st_gid} 0755"]
        out.append(f"{mount.lstrip('/')} {os.stat(src.root).st_uid} {os.stat(src.root).st_gid} 0755")
        for dirpath, dirnames, filenames in os.walk(src.root):
            dp = Path(dirpath)
            for name in sorted(dirnames) + sorted(filenames):
                p = dp / name
                rel = "/" + p.relative_to(src.root).as_posix()
                st = p.lstat()
                out.append(f"{mount}{rel} {st.st_uid} {st.st_gid} {st.st_mode & 0o7777:04o}")
        return out
    out = []
    for path, nid, mode, info in src.fs.walk():
        abs_p = mount + path
        if info["mode"] & 0xF000 == 0xA000:
            mode_s = "0777"
        else:
            mode_s = f"{info['mode'] & 0o7777:04o}"
        out.append(f"{abs_p} {info['uid']} {info['gid']} {mode_s}")
    return out


def build_configs(out_dir: Path, vendor_size: int, odm_size: int, sizes_from_stock: bool):
    out_dir.mkdir(parents=True, exist_ok=True)
    board = f"""# Auto-generated by tools/prepare_prebuilt_vendor.py -- Q968 stock EROFS prebuilt
BOARD_PREBUILT_VENDORIMAGE := vendor/sunelan/q968/prebuilt/vendor.img
BOARD_PREBUILT_ODMIMAGE := vendor/sunelan/q968/prebuilt/odm.img
BOARD_VENDORIMAGE_PARTITION_SIZE := {vendor_size}
BOARD_ODMIMAGE_PARTITION_SIZE := {odm_size}
"""
    (out_dir / "BoardConfigVendor.mk").write_text(board, encoding="utf-8")
    vendor_mk = """# Auto-generated by tools/prepare_prebuilt_vendor.py
# The vendor and odm images are supplied as prebuilt images (see
# BoardConfigVendor.mk); no vendor source tree is built by Soong.
PRODUCT_PACKAGES +=
"""
    (out_dir / "q968-vendor.mk").write_text(vendor_mk, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vendor-root", type=Path, default=DEFAULT_EXTRACT / "vendor")
    ap.add_argument("--odm-root", type=Path, default=DEFAULT_EXTRACT / "odm")
    ap.add_argument("--vendor-img", type=Path, default=DEFAULT_EXTRACT / "super/vendor_a.img")
    ap.add_argument("--odm-img", type=Path, default=DEFAULT_EXTRACT / "super/odm_a.img")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--work-dir", type=Path, default=LINEAGE_ROOT / ".cache/prebuilt-vendor")
    ap.add_argument("--file-contexts-dir", type=Path, default=DEFAULT_EXTRACT / "vendor_ramdisk")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--repack", action="store_true", help="extract/patch/repack with mkfs.erofs")
    ap.add_argument("--skip-image-crosscheck", action="store_true")
    args = ap.parse_args()
    if args.dry_run and args.repack:
        ap.error("--dry-run and --repack are mutually exclusive")
    if not args.dry_run and not args.repack:
        args.dry_run = True  # safe default: never accidentally repack 700MB

    vendor = Source("vendor", args.vendor_root, args.vendor_img if args.vendor_img.is_file() else None)
    odm = Source("odm", args.odm_root, args.odm_img if args.odm_img.is_file() else None)

    # Cross-check EROFS image against extracted tree when both exist.
    cross = {}
    if not args.skip_image_crosscheck and vendor.fs is not None and vendor.root is not None:
        for rel in VENDOR_PATCH_FILES:
            image_data = vendor.image_read(rel)
            root_file = vendor.root / rel
            if image_data is not None and root_file.is_file():
                cross[f"vendor:{rel}"] = (sha256(image_data) == sha256(root_file.read_bytes()))
        if not all(cross.values()):
            bad = [k for k, v in cross.items() if not v]
            print("WARNING: image/extract mismatch for", ", ".join(bad), file=sys.stderr)

    vendor_plan = make_plan(vendor, "vendor")
    odm_plan = make_plan(odm, "odm")

    report = {
        "tool": "tools/prepare_prebuilt_vendor.py",
        "mode": "dry-run" if args.dry_run else "repack",
        "sources": {
            "vendor_root": str(args.vendor_root),
            "vendor_img": str(args.vendor_img) if args.vendor_img.is_file() else None,
            "odm_root": str(args.odm_root),
            "odm_img": str(args.odm_img) if args.odm_img.is_file() else None,
        },
        "vendor": {
            "changes": [
                {"path": p, "action": "delete" if b is None else "modify",
                 "old_sha256": vendor.sha(p),
                 "new_sha256": None if b is None else sha256(b)}
                for p, b in sorted(vendor_plan["changes"].items())
            ],
            "notes": vendor_plan["notes"],
            "fingerprint_hals_kept": [rel for rel in FINGERPRINT_FILES if vendor.exists(rel)],
        },
        "odm": {
            "changes": [],
            "notes": odm_plan["notes"],
            "checks": odm_plan["checks"],
            "precompiled_sepolicy_kept": odm_plan.get("precompiled_sepolicy_kept", False),
        },
        "image_extract_crosscheck": cross,
    }

    if args.dry_run:
        # Verify expected post-patch text in memory without touching source or
        # copying the 700MB trees.
        vchanged = vendor_plan["changes"]
        for rel in VENDOR_PATCH_FILES:
            new = vchanged.get(rel, vendor.read(rel))
            txt = new.decode("utf-8", "replace")
            if rel == "etc/fstab.YQ5":
                assert "avb=" not in txt and "avb_keys=" not in txt
            if rel == "build.prop":
                assert "ro.vendor.display.sr=false" in txt
                assert "ro.vendor.displayenhance=false" in txt
                assert "ro.surface_flinger.has_HDR_display=false" in txt
                assert "sys.usb.controller=musb-hdrc.0.auto" in txt
            if rel == "etc/init/charge.rc":
                assert "wait_for_prop vendor.all.modules.ready" not in txt
                assert "class_start charger" in txt
            if rel == "etc/init/hw/init.YQ5.rc":
                assert "chmod 0666 /sys/class/leds/torch/brightness" in txt
        for rel in FINGERPRINT_FILES:
            assert rel not in vchanged, rel
        meta_dir = args.out_dir / "metadata"
        meta_dir.mkdir(parents=True, exist_ok=True)
        report_path = meta_dir / "prepare_prebuilt_vendor.dryrun.json"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        print(f"dry-run report: {report_path}")
        vendor.close(); odm.close()
        return 0

    # ---- actual repack path (run on Linux with erofs-utils) ----
    mkfs = os.environ.get("MKFS_EROFS") or shutil.which("mkfs.erofs")
    if not mkfs:
        raise SystemExit("mkfs.erofs not found; install erofs-utils or set MKFS_EROFS")
    erofs_mod = load_erofs()
    if erofs_mod is None:
        raise SystemExit("twrp/tools/erofs.py is required for verification")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "prebuilt").mkdir(parents=True, exist_ok=True)
    (args.out_dir / "metadata").mkdir(parents=True, exist_ok=True)
    out_info = {}
    for kind, src, plan in (("vendor", vendor, vendor_plan), ("odm", odm, odm_plan)):
        work = args.work_dir / kind
        if work.exists():
            shutil.rmtree(work)
        if src.fs is not None:
            print(f"extracting {kind} EROFS image -> {work} (pure Python, may take a while)")
            erofs_mod.extract(str(src.image), str(work))
        else:
            print(f"copying {kind} extracted root -> {work}")
            shutil.copytree(src.root, work, symlinks=True)
        # apply patch plan on the working copy
        for rel, new in plan["changes"].items():
            dst = work / rel
            if new is None:
                if dst.exists():
                    dst.unlink()
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(new)
        # metadata/fs_config from the original source, contexts from stock ramdisk
        fs_config = args.out_dir / "metadata" / f"{kind}_fs_config.txt"
        fs_config.write_text("\n".join(collect_meta(src, kind, f"/{kind}")) + "\n", encoding="utf-8")
        fc_src = args.file_contexts_dir / f"{kind}_file_contexts"
        if not fc_src.is_file():
            raise SystemExit(f"missing stock {fc_src}")
        fc_dst = args.out_dir / "metadata" / f"{kind}_file_contexts"
        shutil.copy2(fc_src, fc_dst)
        out_img = args.out_dir / "prebuilt" / f"{kind}.img"
        if out_img.exists():
            out_img.unlink()
        cmd = [
            mkfs, "-zlz4hc,9", "-T", "1230768000", f"--mount-point=/{kind}",
            f"--fs-config-file={fs_config}", f"--file-contexts={fc_dst}",
            str(out_img), str(work),
        ]
        print("+", " ".join(cmd))
        subprocess.run(cmd, check=True)
        limit = VENDOR_PARTITION_SIZE if kind == "vendor" else ODM_PARTITION_SIZE
        size = out_img.stat().st_size
        if size > limit:
            raise SystemExit(f"{out_img} is {size} bytes > partition size {limit}")
        # verify output with the same read-only parser used on stock images
        check = erofs_mod.Erofs(str(out_img))
        for rel in VENDOR_PATCH_FILES if kind == "vendor" else ():
            data = check.read_file(check.inode(check.listdir(check.root_nid)["etc"][0])) if False else None
        def read_path(p):
            nid = check.root_nid
            for part in p.split("/"):
                nid = check.listdir(nid)[part][0]
            return check.read_file(check.inode(nid))
        if kind == "vendor":
            assert b"avb=" not in read_path("etc/fstab.YQ5")
            for rel in FINGERPRINT_FILES:
                read_path(rel)  # must exist
        else:
            assert b"ro.sf.lcd_density=136" in read_path("etc/build.prop")
        check.close()
        out_info[kind] = {"image": str(out_img), "size": size, "sha256": sha256(out_img.read_bytes())}
    vendor_sz = VENDOR_PARTITION_SIZE if args.vendor_img.is_file() else (out_info["vendor"]["size"])
    odm_sz = ODM_PARTITION_SIZE if args.odm_img.is_file() else out_info["odm"]["size"]
    build_configs(args.out_dir, VENDOR_PARTITION_SIZE, ODM_PARTITION_SIZE, True)
    report["outputs"] = out_info
    report["mode"] = "repack"
    (args.out_dir / "metadata" / "prepare_prebuilt_vendor.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8")
    vendor.close(); odm.close()
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
