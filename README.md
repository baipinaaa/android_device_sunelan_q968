# Android device tree for Sunelan Q968 (`q968` / `YQ5`)

LineageOS 20 (Android 13) device tree for the Sunelan Q968, based on the
Unisoc UMS9620 (`qogirn6pro`) platform and a native Linux 5.15.227 kernel.
This repository is the device tree only and builds **only `vendor_boot.img`**
(no full ROM, `boot.img`, `dtbo.img` or recovery image). The kernel lives
separately in `kernel/sunelan/q968` (declared in `lineage.dependencies`); its
DTB and modules are consumed by `tools/build_vendor_boot.py`. Stock vendor/ODM
images are prepared by the helper script below.

## Hardware summary

| Item | Q968 / YQ5 |
|---|---|
| Product / device / board | `YQ5_10CN_FIH` / `q968` / `YQ5` |
| SoC | Unisoc UMS9620 (`qogirn6pro`), 4x Cortex-A76 + 4x Cortex-A55 |
| Stock Android | Android 13, API 33, build `TP1A.220624.014/10CN_0_480` |
| Display | ST7796S 1-lane MIPI DSI, 320x480, 68x121 mm; PWM backlight + GPIO10; stock `ro.sf.lcd_density=136`, 160 dpi used by this tree |
| Touch | Hynitron `hyn_ts` on I2C3 `@0x15` (GPIO14 reset / GPIO13 IRQ) |
| Fingerprint | Microarray, `microarray_fp` module; stock fingerprint HAL kept |
| Charger / fuel gauge | BQ2560x `@0x6b` (I2C6) + BQ2597x `@0x65`, UMP96xx gauge |
| Flash LED | OCP8137 `@0x63`, GPIO119/112/59 |
| Audio | UMP9620 codec + UCP1301 speaker PA (userspace mixer control) + FSA4480 |
| IMS | Unisoc IMS (`com.spreadtrum.ims`), VoLTE/VoNR in overlay |
| USB | Stock `sys.usb.controller=musb-hdrc.0.auto`; runtime UDC re-check after 5.15 boot |
| Buttons | GPIO volume-down (GPIO50), PMIC volume-up/power, SOS (GPIO127) |

> Note: the stock `vendor/build.prop` value is `sys.usb.controller=musb-hdrc.0.auto`;
> it is a runtime UDC check item after the 5.15 kernel boots (the kernel MUSB
> controller name must match). See `docs/q968-source-baseline.md` for the
> verified hardware and partition baseline extracted from the stock/TWRP
> images.

## Repository layout

- `BoardConfig.mk` — Q968 identity, boot header v4 / offsets / DTB config,
  kernel source and module lists, partition and super layout, A/B + AVB,
  320x480 display and recovery-as-`vendor_boot` flags.
- `device.mk`, `lineage_q968.mk` — LineageOS 20 product definition, props,
  overlays, copy rules for ramdisk/fstab/insmod and vendor/ODM prebuilt
  include (`-include vendor/sunelan/q968/q968-vendor.mk`).
- `rootdir/etc/` — `fstab.YQ5` (AVB flags removed; encryption parameters kept),
  `init.recovery.YQ5.rc`, `init.recovery.common.rc`, `ueventd.YQ5.rc`,
  `prop.default`, `init.insmod.cfg`.
- `overlay/` — minimal Q968-specific LOS/Settings/SystemUI/LineageSDK/Carrier
  overlays (no TCL KeypadParts/keypad config).
- `sepolicy/` — system_ext SELinux policy for the prebuilt stock Unisoc
  vendor/ODM images: `system_ext/public/system_ext_public.te` declares the 83
  Unisoc system_ext public types referenced by the stock vendor policy (so
  the build regenerates `system_ext/etc/selinux/mapping/33.0.cil`), and
  `system_ext/private/` adds the `ims_bridged` init domain transition, its
  `/system_ext/bin/ims_bridged` file context and the IMS/telephony binder
  service contexts. Hooked up through `SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS` /
  `SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS` in `BoardConfig.mk`.
- `dtb.cfg` / `dtbo.cfg` — mkdtboimg v0 tables (`page_size=2048`), base DTB
  id `0x0`, Q968 overlay id `0x2700`.
- `tools/prepare_prebuilt_vendor.py` — stock vendor/ODM EROFS preparation
  (dry-run by default; `--repack` with `mkfs.erofs` writes
  `vendor/sunelan/q968/prebuilt/{vendor,odm}.img` and metadata).
- `tools/validate_device_tree.py` — offline static checker (stdlib only).
- `tools/build_vendor_boot.py` — pure-Python vendor_boot v4 builder:
  overlays the device-tree `rootdir/etc/*` files, packages the complete Q968
  5.15 kernel module set (213 modules) with dependency-ordered
  `modules.load`/`modules.load.recovery`, builds the vendor ramdisk
  (LZ4 legacy), embeds the Q968 DTB and stock
  `prebuilt/vendor_boot_vbmeta.bin`, appends the AVB footer and pads to
  104,857,600 bytes. A recovery root can be merged with `--recovery-root`
  (or `--recovery-archive`); the default CI build is boot-only and contains
  no recovery binary.
- `recovery/` — device-private LineageOS recovery resources
  (`res/images/{fastbootd,font,logo_image,logo_image_switch}.png`) and
  configuration notes. LineageOS recovery itself is produced by a full
  LineageOS 20 build (`BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT := true`),
  not by this lightweight vendor_boot workflow.
- `prebuilt/kernel/q968-boot-kernel-bundle.tar.xz` — DTB + all 213 kernel
  modules from the 5.15 kernel CI artifact.
- `prebuilt/kernel/README.md` — provenance, hashes and extraction notes for
  the prebuilt kernel input.
- `tools/pack_devicetree.py` + `tools/third_party/` — optional DTB/DTBO local
  pack helper around vendored AOSP `mkdtboimg.py` / `mkbootimg.py`.
- `ksu-compat/` — placeholder checklist for KernelSU/BakaSU userspace ABI
  verification; not built or installed yet.
- `docs/q968-source-baseline.md` — stock/TWRP hashes and hardware baseline.
- `.github/workflows/validate.yml` — static validation on push/PR and optional
  manual DTB bundle packaging.
- `.github/workflows/build-vendor-boot.yml` — builds and uploads only
  `vendor_boot.img` (+ info JSON and sha256) on push to `lineage-20` or manual
  dispatch. It downloads the kernel repo's CI artifact when a
  `KERNEL_REPO_TOKEN` secret is configured, otherwise builds/caches the kernel
  outputs from `baipinaaa/android_kernel_sunelan_q968@main`.

## Requirements

- LineageOS 20 source tree (Android 13, API 33).
- Kernel repository `baipinaaa/android_kernel_sunelan_q968` (branch `main`)
  checked out at `kernel/sunelan/q968`; it provides `q968_defconfig`,
  `arch/arm64/boot/dts/sprd/ums9620-q968.dts` (+ overlay), the module lists
  in `tools/modules/` and the 5.15 DTB/DTBO sources.
- Stock Q968 dumps (`twrp/extract/vendor`, `twrp/extract/odm`,
  `twrp/extract/super/{vendor,odm}_a.img`, `twrp/extract/vendor_ramdisk`) or
  existing extracted roots for the prebuilt vendor/ODM preparation.
- Linux host with `erofs-utils` (`mkfs.erofs`) only for `--repack`; building
  is not done on Windows in this workspace.

## Local validation (no compile)

From this device-tree directory:

```bash
python3 -m py_compile tools/validate_device_tree.py tools/pack_devicetree.py \
  tools/prepare_prebuilt_vendor.py tools/third_party/mkdtboimg.py tools/third_party/mkbootimg.py
python3 tools/validate_device_tree.py
```

`--dry-run` vendor preparation (default; no large copies, writes only the
report under `Lineageos_work/proprietary_vendor_sunelan_q968/metadata/`):

```bash
python3 tools/prepare_prebuilt_vendor.py --dry-run
```

In this workspace the script defaults to `twrp/extract/...` inputs and
`Lineageos_work/proprietary_vendor_sunelan_q968` output. In a full LineageOS
tree the vendor repository is checked out at `vendor/sunelan/q968` to match
the device tree includes; pass explicit paths:

```bash
python3 device/sunelan/q968/tools/prepare_prebuilt_vendor.py --dry-run \
  --vendor-root /path/to/twrp/extract/vendor \
  --odm-root /path/to/twrp/extract/odm \
  --vendor-img /path/to/twrp/extract/super/vendor_a.img \
  --odm-img /path/to/twrp/extract/super/odm_a.img \
  --file-contexts-dir /path/to/twrp/extract/vendor_ramdisk \
  --out-dir vendor/sunelan/q968
```

`--repack` (Linux + `mkfs.erofs`; writes ~750 MB of output and uses a
workspace cache dir) performs the same patches then generates
`vendor/sunelan/q968/prebuilt/vendor.img`, `odm.img`,
`metadata/{vendor,odm}_{fs_config,file_contexts}.txt`,
`BoardConfigVendor.mk` and `q968-vendor.mk`. It refuses to proceed if the
output exceeds the stock partition sizes (`516657152` / `237281280` bytes)
and verifies the generated images with the same EROFS reader.

## Build vendor_boot only

This repository intentionally does **not** run `lunch`/`mka bacon` or build a
full LineageOS ROM, `boot.img`, `dtbo.img` or recovery image. Build the
vendor_boot image from an existing kernel output directory:

```bash
# Use the committed DTB + all 213 kernel modules bundle, or point to a kernel out_sprd
mkdir -p kernel-out
tar -xJf prebuilt/kernel/q968-boot-kernel-bundle.tar.xz -C kernel-out
python3 tools/build_vendor_boot.py \
  --kernel-out kernel-out \
  --output out/vendor_boot.img \
  --info-json out/vendor_boot_info.json
(cd out && sha256sum vendor_boot.img > vendor_boot.img.sha256)
```

`--kernel-out` may be the kernel `out_sprd` directory or a parent directory
containing `out_sprd` (for example an unpacked kernel CI artifact). The
script reads `BoardConfig.mk` for header v4 offsets/cmdline, partition size and
module lists; it overlays the device-tree `rootdir/etc/*` files, packages all
213 modules from the kernel output, resolves `.modinfo` dependencies, writes
the boot closure to `modules.load` and the full dependency-ordered set to
`modules.load.recovery`, and embeds `prebuilt/vendor_boot_vbmeta.bin`. The
image built by this workflow is boot-only; pass `--recovery-root
out/recovery/root` (or `--recovery-archive <tar>`) to merge a recovery root
from a full LineageOS build.

LineageOS recovery is configured in this device tree
(`BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT`, `TARGET_RECOVERY_FSTAB`,
`TARGET_RECOVERY_PIXEL_FORMAT`, `TARGET_RECOVERY_UI_SCREEN_WIDTH`,
`recovery/res/images`, OTA/bootcontrol packages in `device.mk` and the
`init.recovery.YQ5.rc` boot/late-init hooks) and is generated only by a full
LineageOS 20 build on a Linux host/CI with the full source tree. The TWRP
prebuilt recovery root was removed from this repository.

On GitHub Actions, `.github/workflows/build-vendor-boot.yml` runs on pushes to
`lineage-20` (and `workflow_dispatch`) and uploads only
`q968-vendor_boot-<sha>` (`vendor_boot.img`, `vendor_boot_info.json`,
`vendor_boot.img.sha256`). The device repository never compiles a kernel: it
uses the committed `prebuilt/kernel/q968-boot-kernel-bundle.tar.xz` (DTB + 213
modules) by default. If the optional `KERNEL_REPO_TOKEN` secret is set,
it instead downloads the latest successful `baipinaaa/android_kernel_sunelan_q968`
CI artifact (or the `kernel_run_id` input) and falls back to the bundle on
failure. The resulting `vendor_boot.img` must be checked against
`twrp/stock/SHA256SUMS.txt`, `twrp/logs/S1-1_avb.md` and
`twrp/logs/S1-2_recovery_boot.md` before any flashing.

The validate workflow (`.github/workflows/validate.yml`) runs only static
checks on hosted Ubuntu. Optionally, a manual `workflow_dispatch` can pass a
URL to a DTB bundle and cache it to run `tools/pack_devicetree.py`.

## Known open items

- First 5.15 Android boot / full ROM build is still to be validated on real
  hardware; this repo only builds `vendor_boot.img`. Do not flash without a
  verified backup and rollback plan.
- `tools/prepare_prebuilt_vendor.py --repack` has not yet been run here
  (only `--dry-run` was verified against image/extract hashes).
- UCP1301 speaker PA, camera userspace HAL/firmware (`gc02m1`/`gc05a2`),
  GSP/GPU and TEE VINTF/SELinux compatibility with the 5.15 vendor ABI need
  runtime verification; see `ksu-compat/q968_ksu_compat.md` (placeholder).
- `sepolicy/system_ext/` covers the stock vendor policy's system_ext type
  references and the IMS bridge transition; the other Unisoc system_ext
  services referenced by the stock policy (fsmgr, remotedisplay, minidumpd,
  ylog, aprd, etc.) are not shipped in `vendor/sunelan/q968` yet and have no
  device rules. Full-ROM boot/`dmesg`/`avc: denied` verification is still
  required on hardware.
- USB UDC controller name (`musb-hdrc.0.auto`) and slab/PHY MUSB behavior
  must be confirmed after 5.15 boots; see `docs/q968-source-baseline.md` and
  the kernel doc `Documentation/q968/5.15-port.md`.
- Stock `ro.sf.lcd_density=136` vs 160 dpi in this tree is intentional for
  now; adjust with the UI/theme after first boot if needed.
- LineageOS recovery (recovery-as-`vendor_boot`) is configured in this tree
  (`recovery/res/images`, `BoardConfig.mk` recovery flags, OTA/bootcontrol
  packages in `device.mk`, `init.recovery.YQ5.rc` hooks) but has not been
  built or booted yet: it requires a full LineageOS 20 build on a Linux host
  or CI with the full source tree. The lightweight GitHub Actions workflow
  produces a boot-only `vendor_boot.img` without a recovery binary.
