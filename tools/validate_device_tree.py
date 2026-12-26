#!/usr/bin/env python3
"""Static validation for the Sunelan Q968 LineageOS 20 device tree.

Runs offline with only the Python standard library. In a full LineageOS
checkout the optional kernel/stock checks activate when those workspace
directories are present (e.g. ../../android_kernel_sunelan_q968 or ../../twrp).
In the standalone device-tree repository only the tree-local checks run.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import tarfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINEAGE_ROOT = ROOT.parent
PROJECT_ROOT = LINEAGE_ROOT.parent

FAILS: list[str] = []
WARNS: list[str] = []
PASSES = 0


def ok(cond: bool, msg: str) -> bool:
    global PASSES
    if cond:
        PASSES += 1
        return True
    FAILS.append(msg)
    return False


def warn(msg: str) -> None:
    WARNS.append(msg)


def parse_make(path: Path) -> dict[str, str]:
    """Parse simple GNU make assignments including backslash continuations."""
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


def parse_cfg(path: Path):
    page_size = version = None
    entries: list[dict] = []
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
                raise ValueError(f"bad cfg line: {raw!r}")
            entries[-1][m.group(1)] = int(m.group(2), 0)
        else:
            entries.append({"filename": line.strip()})
    return page_size, version, entries


def find_existing(paths):
    for p in paths:
        if p and p.is_file():
            return p
    return None


def check_required_files():
    required = [
        ".gitignore", "Android.bp", "Android.mk", "AndroidProducts.mk",
        "BoardConfig.mk", "device.mk", "lineage_q968.mk", "dtb.cfg", "dtbo.cfg",
        "lineage.dependencies", "README.md", "docs/q968-source-baseline.md",
        "keylayout/gpio-keys.kl", "rootdir/etc/fstab.YQ5",
        "rootdir/etc/init.insmod.cfg", "rootdir/etc/init.recovery.YQ5.rc",
        "rootdir/etc/init.recovery.common.rc", "rootdir/etc/ueventd.YQ5.rc",
        "rootdir/etc/prop.default", "prebuilt/vendor_boot_vbmeta.bin",
        "prebuilt/kernel/q968-boot-kernel-bundle.tar.xz",
        "prebuilt/kernel/README.md",
        "recovery/README.md",
        "recovery/res/images/fastbootd.png",
        "recovery/res/images/font.png",
        "recovery/res/images/logo_image.png",
        "recovery/res/images/logo_image_switch.png",
        "overlay/frameworks/base/core/res/res/values/config.xml",
        "overlay/frameworks/base/packages/SystemUI/res/values/dimens.xml",
        "overlay/frameworks/base/packages/overlays/NavigationBarModeGesturalOverlay/res/values/dimens.xml",
        "overlay/lineage-sdk/lineage/res/res/values/config.xml",
        "overlay/packages/apps/CarrierConfig/res/xml/vendor.xml",
        "tools/prepare_prebuilt_vendor.py", "tools/pack_devicetree.py",
        "tools/validate_device_tree.py", "tools/build_vendor_boot.py",
        "tools/third_party/mkdtboimg.py",
        "tools/third_party/mkbootimg.py", "tools/third_party/THIRD_PARTY_NOTICES.md",
        "ksu-compat/README.md", "ksu-compat/q968_ksu_compat.md",
        ".github/workflows/validate.yml",
        ".github/workflows/build-vendor-boot.yml",
    ]
    for rel in required:
        ok((ROOT / rel).is_file(), f"missing required file: {rel}")
    for rel in ("tools/third_party/mkdtboimg.py", "tools/third_party/mkbootimg.py"):
        p = ROOT / rel
        if p.is_file():
            txt = p.read_text(encoding="utf-8", errors="replace")
            ok("Apache License" in txt and "Copyright" in txt,
               f"{rel}: missing Apache license/copyright header")


def check_boardconfig():
    p = ROOT / "BoardConfig.mk"
    text = p.read_text(encoding="utf-8")
    b = parse_make(p)
    expected = {
        "TARGET_ARCH": "arm64",
        "TARGET_ARCH_VARIANT": "armv8-2a-dotprod",
        "TARGET_BOARD_PLATFORM": "ums9620",
        "TARGET_BOOTLOADER_BOARD_NAME": "YQ5",
        "BOARD_BOOT_HEADER_VERSION": "4",
        "BOARD_KERNEL_PAGESIZE": "4096",
        "BOARD_KERNEL_BASE": "0x00000000",
        "BOARD_KERNEL_OFFSET": "0x00008000",
        "BOARD_RAMDISK_OFFSET": "0x05400000",
        "BOARD_TAGS_OFFSET": "0x00000100",
        "BOARD_DTB_OFFSET": "0x01f00000",
        "BOARD_KERNEL_CMDLINE": "console=ttyS1,115200n8 buildvariant=user",
        "BOARD_KERNEL_IMAGE_NAME": "Image",
        "BOARD_RAMDISK_USE_LZ4": "true",
        "BOARD_KERNEL_SEPARATED_DTBO": "true",
        "BOARD_INCLUDE_DTB_IN_BOOTIMG": "true",
        "TARGET_KERNEL_SOURCE": "kernel/sunelan/q968",
        "TARGET_KERNEL_CONFIG": "q968_defconfig",
        # LineageOS 20 ships clang-r450784d in prebuilts/clang/host/linux-x86
        "TARGET_KERNEL_CLANG_VERSION": "r450784d",
        "TARGET_KERNEL_DTB": "sprd/ums9620-q968.dtb sprd/ums9620-q968-overlay.dtbo",
        "BOARD_BOOTIMAGE_PARTITION_SIZE": "67108864",
        "BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE": "104857600",
        "BOARD_DTBOIMG_PARTITION_SIZE": "8388608",
        "BOARD_INIT_BOOT_IMAGE_PARTITION_SIZE": "8388608",
        "BOARD_METADATAIMAGE_PARTITION_SIZE": "67108864",
        "BOARD_SUPER_PARTITION_SIZE": "5872025600",
        "BOARD_SUPER_PARTITION_GROUPS": "group_unisoc",
        "BOARD_GROUP_UNISOC_SIZE": "5867831296",
        "BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE": "erofs",
        "BOARD_SYSTEM_EXTIMAGE_FILE_SYSTEM_TYPE": "erofs",
        "BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE": "erofs",
        "BOARD_ODMIMAGE_FILE_SYSTEM_TYPE": "erofs",
        "BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE": "erofs",
        "BOARD_VENDOR_DLKMIMAGE_FILE_SYSTEM_TYPE": "erofs",
        "BOARD_USERDATAIMAGE_FILE_SYSTEM_TYPE": "f2fs",
        "BOARD_CACHEIMAGE_FILE_SYSTEM_TYPE": "f2fs",
        "BOARD_METADATAIMAGE_FILE_SYSTEM_TYPE": "f2fs",
        "AB_OTA_UPDATER": "true",
        "BOARD_AVB_ENABLE": "true",
        "TARGET_SCREEN_WIDTH": "320",
        "TARGET_SCREEN_HEIGHT": "480",
        "TARGET_SCREEN_DENSITY": "160",
        "BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT": "true",
        "TARGET_RECOVERY_FSTAB": "$(DEVICE_PATH)/rootdir/etc/fstab.YQ5",
        "TARGET_RECOVERY_PIXEL_FORMAT": "RGBX_8888",
        "TARGET_RECOVERY_UI_SCREEN_WIDTH": "320",
    }
    for k, v in expected.items():
        ok(b.get(k) == v, f"BoardConfig {k}={b.get(k)!r}, expected {v!r}")
    ok("--flags 3" in b.get("BOARD_AVB_MAKE_VBMETA_IMAGE_ARGS", ""),
       "BOARD_AVB_MAKE_VBMETA_IMAGE_ARGS must contain --flags 3")
    ok(b.get("BOARD_DTB_CFG") == "$(DEVICE_PATH)/dtb.cfg",
       "BOARD_DTB_CFG not set to $(DEVICE_PATH)/dtb.cfg")
    ok(b.get("BOARD_DTBO_CFG") == "$(DEVICE_PATH)/dtbo.cfg",
       "BOARD_DTBO_CFG not set to $(DEVICE_PATH)/dtbo.cfg")
    flags = b.get("TARGET_KERNEL_ADDITIONAL_FLAGS", "")
    for tok in ("BSP_BUILD_DT_OVERLAY=y", "BSP_BUILD_ANDROID_OS=y",
                "BSP_BUILD_FAMILY=qogirn6pro", "CONFIG_DTB_ORIGINAL=y",
                "DTC_FLAGS=-@", "KCFLAGS=", "-Wno-error"):
        ok(tok in flags, f"TARGET_KERNEL_ADDITIONAL_FLAGS missing {tok}")
    # Product variables are readonly in BoardConfig.mk (Android make error).
    bad_prod = [ln.strip() for ln in text.splitlines()
                if re.match(r"^\s*PRODUCT_[A-Z0-9_]+", ln)]
    ok(not bad_prod, f"PRODUCT_* assignments in BoardConfig.mk: {bad_prod}")
    for tok in ("BOARD_BOOT_HEADER_VERSION", "BOARD_KERNEL_BASE", "BOARD_KERNEL_OFFSET",
                "BOARD_RAMDISK_OFFSET", "BOARD_TAGS_OFFSET", "BOARD_DTB_OFFSET",
                "BOARD_GROUP_UNISOC_SIZE", "BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT"):
        ok(tok in text, f"BoardConfig missing {tok}")
    return b


def check_modules(b):
    boot = [x for x in b.get("BOOT_KERNEL_MODULES", "").split() if x.endswith(".ko")]
    vendor = [x for x in b.get("BOARD_VENDOR_KERNEL_MODULES_LOAD", "").split() if x.endswith(".ko")]
    expected_boot = 77
    expected_vendor = 136
    ok(len(boot) == expected_boot, f"BOOT_KERNEL_MODULES count {len(boot)} != {expected_boot}")
    ok(len(vendor) == expected_vendor, f"BOARD_VENDOR_KERNEL_MODULES_LOAD count {len(vendor)} != {expected_vendor}")
    ok(len(set(boot)) == len(boot), "duplicate entries in BOOT_KERNEL_MODULES")
    ok(len(set(vendor)) == len(vendor), "duplicate entries in BOARD_VENDOR_KERNEL_MODULES_LOAD")
    ok(len(set(boot) & set(vendor)) == 0, "overlap between boot and vendor kernel module lists")
    artifact_modules = sorted(set(boot) | set(vendor))
    ok(len(artifact_modules) == 213, f"Q968 module set {len(artifact_modules)} != 213")
    # Kernel bundle must contain the DTB and the complete 213-module set.
    bundle = ROOT / "prebuilt/kernel/q968-boot-kernel-bundle.tar.xz"
    if bundle.is_file():
        try:
            with tarfile.open(bundle, "r:xz") as tf:
                names = tf.getnames()
            bundle_mods = sorted(Path(n).name for n in names if n.endswith(".ko"))
            ok(bundle_mods == artifact_modules,
               f"kernel bundle modules differ from BoardConfig (bundle={len(bundle_mods)}, expected={len(artifact_modules)})")
            ok("out_sprd/arch/arm64/boot/dts/sprd/ums9620-q968.dtb" in names,
               "kernel bundle missing ums9620-q968.dtb")
        except (tarfile.TarError, OSError, EOFError) as e:
            ok(False, f"cannot read kernel bundle {bundle}: {e}")
    # TWRP prebuilt recovery root was removed; recovery comes from the
    # LineageOS build. Verify the device-private recovery resources exist.
    ok(not (ROOT / "prebuilt/recovery").exists(),
       "prebuilt/recovery must not exist (TWRP prebuilt recovery removed)")
    for img in ("fastbootd.png", "font.png", "logo_image.png", "logo_image_switch.png"):
        p = ROOT / "recovery/res/images" / img
        ok(p.is_file() and p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n",
           f"recovery/res/images/{img} missing or not a PNG")
    for name, lst, rel in (
        ("boot", boot, "tools/modules/q968-boot.modules"),
        ("vendor", vendor, "tools/modules/q968-vendor.modules"),
    ):
        kpath = LINEAGE_ROOT / "android_kernel_sunelan_q968" / rel
        if kpath.is_file():
            k_lines = [x.strip() for x in kpath.read_text(encoding="utf-8").splitlines()
                       if x.strip() and not x.strip().startswith("#")]
            ok(lst == k_lines, f"{name} module list differs from {kpath}")
        else:
            warn(f"kernel module list not found for cross-check: {kpath}")
    ok("hynitron_ts.ko" in boot, "hynitron_ts.ko missing from boot modules")
    ok("musb_hdrc.ko" in boot and "musb_sprd.ko" in boot, "MUSB modules missing")
    ok("seth.ko" in vendor and "microarray_fp.ko" in vendor, "vendor-only modules missing")
    ok("edt-ft5x06.ko" not in boot, "TCL-only edt-ft5x06 module leaked into Q968 list")
    return boot, vendor


def check_products(b):
    mk_text = (ROOT / "lineage_q968.mk").read_text(encoding="utf-8")
    lq = parse_make(ROOT / "lineage_q968.mk")
    for k, v in {
        "PRODUCT_DEVICE": "q968",
        "PRODUCT_NAME": "lineage_q968",
        "PRODUCT_BRAND": "Sunelan",
        "PRODUCT_MODEL": "Q968",
        "PRODUCT_MANUFACTURER": "FIH",
    }.items():
        ok(lq.get(k) == v, f"lineage_q968.mk {k}={lq.get(k)!r}, expected {v!r}")
    for tok in ("core_64_bit.mk", "full_base_telephony.mk",
                "vendor/lineage/config/common_full_phone.mk",
                "device/sunelan/q968/device.mk"):
        ok(tok in mk_text, f"lineage_q968.mk missing inherit {tok}")
    ok("T508N" not in mk_text and "t508n" not in mk_text.lower(),
       "TCL T508N leftovers in lineage_q968.mk")
    dev = (ROOT / "device.mk").read_text(encoding="utf-8")
    for tok in ("launch_with_vendor_ramdisk.mk", "PRODUCT_USE_DYNAMIC_PARTITIONS := true",
                "PRODUCT_SHIPPING_API_LEVEL := 33", "ro.sf.lcd_density=160",
                "persist.dbg.ims_volte_enable=1", "ro.sys.fw.bg_apps_limit=20",
                "fstab.YQ5", "init.recovery.YQ5.rc", "init.recovery.common.rc",
                "ueventd.YQ5.rc", "prop.default", "init.insmod.cfg",
                "AB_OTA_POSTINSTALL_CONFIG", "otapreopt_script",
                "android.hardware.boot-service.default_recovery",
                "checkpoint_gc", "update_engine", "update_engine_sideload",
                "update_verifier",
                "DEVICE_PACKAGE_OVERLAYS", "-include vendor/sunelan/q968/q968-vendor.mk"):
        ok(tok in dev, f"device.mk missing {tok!r}")
    ok("T508N" not in dev and "t508n" not in dev.lower(), "TCL leftovers in device.mk")
    ok("BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT" in (ROOT / "BoardConfig.mk").read_text(encoding="utf-8"),
       "vendor_boot recovery move flag missing")
    ap = (ROOT / "AndroidProducts.mk").read_text(encoding="utf-8")
    ok("lineage_q968.mk" in ap and "lineage_q968-userdebug" in ap, "AndroidProducts.mk incomplete")
    bp = (ROOT / "Android.bp").read_text(encoding="utf-8")
    ok("soong_namespace" in bp, "Android.bp missing soong_namespace")
    dep = json.loads((ROOT / "lineage.dependencies").read_text(encoding="utf-8"))
    ok(dep and dep[0].get("target_path") == b.get("TARGET_KERNEL_SOURCE"),
       f"lineage.dependencies target_path {dep} != {b.get('TARGET_KERNEL_SOURCE')}")
    ok(dep[0].get("repository", "").endswith("android_kernel_sunelan_q968"),
       "lineage.dependencies repository unexpected")


def check_cfgs():
    ps, ver, entries = parse_cfg(ROOT / "dtb.cfg")
    ok(ps == 2048 and ver == 0, f"dtb.cfg page_size/version = {ps}/{ver}")
    ok(len(entries) == 1 and entries[0]["filename"] == "sprd/ums9620-q968.dtb"
       and entries[0].get("id") == 0, f"dtb.cfg entries {entries}")
    ps, ver, entries = parse_cfg(ROOT / "dtbo.cfg")
    ok(ps == 2048 and ver == 0, f"dtbo.cfg page_size/version = {ps}/{ver}")
    ok(len(entries) == 1 and entries[0]["filename"] == "sprd/ums9620-q968-overlay.dtbo"
       and entries[0].get("id") == 0x2700, f"dtbo.cfg entries {entries}")


def check_rootdir():
    fstab = (ROOT / "rootdir/etc/fstab.YQ5").read_text(encoding="utf-8")
    ok("avb=" not in fstab and "avb_keys=" not in fstab, "fstab.YQ5 still contains avb flags")
    mountpoints = set()
    for line in fstab.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            mountpoints.add(parts[1])
    for mp in ("/system", "/system_ext", "/vendor", "/odm", "/product", "/vendor_dlkm",
               "/metadata", "/data", "/cache", "/mnt/vendor", "/misc"):
        ok(mp in mountpoints, f"fstab.YQ5 missing mount point {mp}")
    ok("fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized" in fstab,
       "fstab.YQ5 userdata FBE v2 parameters changed")
    ok("keydirectory=/metadata/vold/metadata_encryption" in fstab,
       "fstab.YQ5 metadata encryption keydirectory missing")
    ok("erofs" in fstab and "logical" in fstab, "fstab.YQ5 logical EROFS rows missing")
    init = (ROOT / "rootdir/etc/init.recovery.YQ5.rc").read_text(encoding="utf-8")
    for tok in ("import /init.recovery.common.rc", "setprop sys.usb.controller musb-hdrc.0.auto",
                "setprop sys.usb.configfs 1", "setprop sys.usb.config adb",
                "class_start early_hal", "start vendor.boot-default",
                "mkdir /metadata/ota 0750 root system",
                "mkdir /metadata/ota/snapshots 0750 root system",
                "sys.usb.ffs.ready=1", "write /config/usb_gadget/g1/UDC ${sys.usb.controller}",
                "setprop sys.usb.state adb"):
        ok(tok in init, f"init.recovery.YQ5.rc missing {tok!r}")
    ok("sys.usb.controller" in init and "musb-hdrc.0.auto" in init,
       "init.recovery.YQ5.rc wrong USB controller")
    insmod = (ROOT / "rootdir/etc/init.insmod.cfg").read_text(encoding="utf-8")
    ok("modprobe|*" in insmod and "setprop|vendor.all.modules.ready" in insmod,
       "init.insmod.cfg missing stock modprobe/ready lines")
    kl = (ROOT / "keylayout/gpio-keys.kl").read_text(encoding="utf-8")
    for tok in ("key 114", "key 115", "key 116", "key 212", "key 148", "0x210"):
        ok(tok in kl, f"gpio-keys.kl missing {tok}")


def check_overlays():
    ns = "http://www.w3.org/2005/Android/2010"
    files = sorted(ROOT.glob("overlay/**/*.xml"))
    ok(len(files) == 5, f"expected 5 overlay XML files, got {len(files)}")
    texts = {}
    for f in files:
        try:
            tree = ET.parse(f)
        except ET.ParseError as e:
            ok(False, f"overlay XML parse error in {f}: {e}")
            continue
        ok(True, f"overlay XML well-formed: {f.relative_to(ROOT)}")
        texts[f.relative_to(ROOT).as_posix()] = f.read_text(encoding="utf-8")
        for elem in tree.iter():
            for attr in ("name", "value"):
                v = elem.attrib.get(attr)
                if v and "TCL" in v or (v and "KeypadParts" in v):
                    ok(False, f"TCL leftover {v!r} in {f}")
    all_txt = "\n".join(texts.values())
    for tok in ("config_navBarInteractionMode", ">2<",
                "config_ims_mmtel_package", "com.spreadtrum.ims",
                "config_unplugTurnsOnScreen", ">true<",
                "config_supportAutoRotation", "navigation_home_handle_width", "0dp",
                "navigation_bar_gesture_height", "32dp",
                "config_deviceKeyHandlerLibs", "LineageParts.apk",
                "5g_nr_ssrsrp_thresholds_int_array", "-120", "-110", "-100", "-90"):
        ok(tok in all_txt, f"overlay missing expected config {tok!r}")
    stripped_overlay = "\n".join(re.sub(r"<!--.*?-->", "", t, flags=re.S) for t in texts.values())
    ok("KeypadParts" not in stripped_overlay, "overlay still references KeypadParts")
    ok("T508N" not in stripped_overlay and "t508n" not in stripped_overlay.lower(), "overlay has TCL strings")


def check_optional_local(b):
    # Stock vendor_boot header / partition sizes (when the workspace forensics
    # directory is available).
    vb = find_existing([LINEAGE_ROOT / "twrp/stock/vendor_boot_a.bin",
                        PROJECT_ROOT / "twrp/stock/vendor_boot_a.bin"])
    if vb:
        hdr = vb.read_bytes()[:4096]
        ok(hdr[:8] == b"VNDRBOOT", "stock vendor_boot magic")
        ver, ps = struct.unpack_from("<II", hdr, 8)
        kaddr, raddr, vrsize = struct.unpack_from("<III", hdr, 16)
        cmd = hdr[28:28 + 2048].split(b"\0", 1)[0].decode()
        tags = struct.unpack_from("<I", hdr, 2076)[0]
        hsize, dtbsize = struct.unpack_from("<II", hdr, 2096)
        dtbaddr = struct.unpack_from("<Q", hdr, 2104)[0]
        ok(ver == 4 and ps == 4096 and hsize == 2128, "stock vendor_boot header v4/4096/2128")
        ok(cmd == b.get("BOARD_KERNEL_CMDLINE"), f"stock vendor_boot cmdline mismatch: {cmd!r}")
        base = int(b["BOARD_KERNEL_BASE"], 0)
        ok(base + int(b["BOARD_KERNEL_OFFSET"], 0) == kaddr, "kernel load address mismatch")
        ok(base + int(b["BOARD_RAMDISK_OFFSET"], 0) == raddr, "ramdisk load address mismatch")
        ok(base + int(b["BOARD_TAGS_OFFSET"], 0) == tags, "tags address mismatch")
        ok(base + int(b["BOARD_DTB_OFFSET"], 0) == dtbaddr, "DTB address mismatch")
        ok(dtbsize > 0 and vrsize > 0, "stock vendor_boot sizes zero")
        ok(vb.stat().st_size == int(b["BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE"]),
           "vendor_boot partition size differs from stock file")
    else:
        warn("stock vendor_boot_a.bin not present; skipped header cross-check")
    boot = find_existing([PROJECT_ROOT / "boot_a.bin", LINEAGE_ROOT / "twrp/stock/boot_a.bin"])
    if boot:
        hdr = boot.read_bytes()[:4096]
        ok(hdr[:8] == b"ANDROID!", "stock boot magic")
        ks, rs, osver, hsize = struct.unpack_from("<IIII", hdr, 8)
        hv, sigsz = struct.unpack_from("<I", hdr, 40)[0], struct.unpack_from("<I", hdr, 1580)[0]
        ok(ks > 0 and rs > 0, "stock boot kernel/ramdisk sizes")
        ok(hv == 4 and hsize == 1584 and sigsz in (0, 4096), "stock boot header v4 fields")
        ok(boot.stat().st_size == int(b["BOARD_BOOTIMAGE_PARTITION_SIZE"]),
           "boot partition size differs from stock file")
    else:
        warn("stock boot_a.bin not present; skipped boot header cross-check")
    # Kernel source / DTB / defconfig existence.
    kroot = LINEAGE_ROOT / "android_kernel_sunelan_q968"
    if kroot.is_dir():
        ok((kroot / "arch/arm64/configs" / b["TARGET_KERNEL_CONFIG"]).is_file(),
           "kernel defconfig missing")
        for f in ("ums9620-q968.dts", "ums9620-q968-overlay.dts"):
            ok((kroot / "arch/arm64/boot/dts/sprd" / f).is_file(), f"kernel DTS missing: {f}")
        mk = (kroot / "arch/arm64/boot/dts/sprd/Makefile").read_text(encoding="utf-8", errors="replace")
        ok("ums9620-q968.dtb" in mk and "ums9620-q968-overlay.dtbo" in mk,
           "kernel dts Makefile missing q968 targets")
    else:
        warn("kernel source repo not present; skipped kernel cross-checks")
    # Prebuilt vendor images are produced under Lineageos_work/vendor/...
    for rel in ("prebuilt/vendor.img", "prebuilt/odm.img"):
        p = LINEAGE_ROOT / "proprietary_vendor_sunelan_q968" / rel
        if not p.is_file():
            warn(f"prebuilt not generated yet: {p} (run tools/prepare_prebuilt_vendor.py)")
    # Local dry-run report, if generated
    rep = LINEAGE_ROOT / "proprietary_vendor_sunelan_q968/metadata/prepare_prebuilt_vendor.dryrun.json"
    if rep.is_file():
        r = json.loads(rep.read_text(encoding="utf-8"))
        ok(r.get("mode") == "dry-run", "prebuilt dry-run report mode")
        ok(any(c["path"] == "etc/fstab.YQ5" for c in r.get("vendor", {}).get("changes", [])),
           "prebuilt dry-run did not patch vendor fstab.YQ5")
        ok(all(r.get("image_extract_crosscheck", {}).values()),
           "prebuilt dry-run image/extract crosscheck failed")


def check_sepolicy(b):
    pub_te = ROOT / "sepolicy/system_ext/public/system_ext_public.te"
    ok(pub_te.is_file(), "missing sepolicy/system_ext/public/system_ext_public.te")
    ok(b.get("SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS", "").endswith("$(DEVICE_PATH)/sepolicy/system_ext/public"),
       "SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS not set to $(DEVICE_PATH)/sepolicy/system_ext/public")
    ok(b.get("SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS", "").endswith("$(DEVICE_PATH)/sepolicy/system_ext/private"),
       "SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS not set to $(DEVICE_PATH)/sepolicy/system_ext/private")
    if pub_te.is_file():
        text = pub_te.read_text(encoding="utf-8")
        declared = set(re.findall(r"^type\s+(\w+)\s*,", text, re.M))
        ok("ims_bridged" in declared and "ims_bridged_exec" in declared,
           "system_ext_public.te missing ims_bridged/ims_bridged_exec")
        ok(len(declared) == 83, f"system_ext_public.te declares {len(declared)} types, expected 83")
        # Cross-check against the stock mapping when a stock dump is present.
        stock_map = PROJECT_ROOT / "twrp/extract/system_ext/etc/selinux/mapping/33.0.cil"
        if stock_map.is_file():
            m = re.findall(r"\(typeattributeset\s+(\w+)_33_0\s+\(\w+\)\)",
                           stock_map.read_text(encoding="utf-8"))
            missing = sorted(set(m) - declared)
            ok(not missing, f"system_ext_public.te missing stock public types: {missing}")
    priv = ROOT / "sepolicy/system_ext/private"
    te = priv / "ims_bridged.te"
    ok(te.is_file() and "init_daemon_domain(ims_bridged)" in te.read_text(encoding="utf-8"),
       "missing ims_bridged init_daemon_domain")
    fc = priv / "file_contexts"
    ok(fc.is_file() and re.search(r"^/system_ext/bin/ims_bridged\s+u:object_r:ims_bridged_exec:s0$",
                                  fc.read_text(encoding="utf-8"), re.M) is not None,
       "missing /system_ext/bin/ims_bridged file_context")
    sc = priv / "service_contexts"
    ok(sc.is_file() and "ims_ex" in sc.read_text(encoding="utf-8"),
       "missing IMS binder service contexts")
    pc = priv / "property_contexts"
    ok(pc.is_file() and "persist.dbg.ims_volte_enable" in pc.read_text(encoding="utf-8"),
       "missing persist.dbg.ims_volte_enable property context")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    check_required_files()
    b = check_boardconfig()
    check_modules(b)
    check_products(b)
    check_cfgs()
    check_rootdir()
    check_sepolicy(b)
    check_overlays()
    check_optional_local(b)
    print(f"PASS={PASSES} FAILS={len(FAILS)} WARNS={len(WARNS)}")
    for w in WARNS:
        print("WARN:", w)
    for f in FAILS:
        print("FAIL:", f)
    if FAILS:
        print("RESULT: FAIL")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
