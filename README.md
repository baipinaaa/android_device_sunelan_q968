# Android device tree for Sunelan Q968 (`q968` / `YQ5`)

LineageOS 20 (Android 13) device tree for the Sunelan Q968, based on the
Unisoc UMS9620 (`qogirn6pro`) platform and a native Linux 5.15.227 kernel.
This repository is the device tree only; the kernel lives separately in
`kernel/sunelan/q968` (declared in `lineage.dependencies`), and stock
vendor/ODM images are repacked by the helper script below.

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
  `init.recovery.YQ5.rc`, `init.insmod.cfg`.
- `overlay/` — minimal Q968-specific LOS/Settings/SystemUI/LineageSDK/Carrier
  overlays (no TCL KeypadParts/keypad config).
- `dtb.cfg` / `dtbo.cfg` — mkdtboimg v0 tables (`page_size=2048`), base DTB
  id `0x0`, Q968 overlay id `0x2700`.
- `tools/prepare_prebuilt_vendor.py` — stock vendor/ODM EROFS preparation
  (dry-run by default; `--repack` with `mkfs.erofs` writes
  `vendor/sunelan/q968/prebuilt/{vendor,odm}.img` and metadata).
- `tools/validate_device_tree.py` — offline static checker (stdlib only).
- `tools/pack_devicetree.py` + `tools/third_party/` — optional DTB/DTBO local
  pack helper around vendored AOSP `mkdtboimg.py` / `mkbootimg.py`.
- `ksu-compat/` — placeholder checklist for KernelSU/BakaSU userspace ABI
  verification; not built or installed yet.
- `docs/q968-source-baseline.md` — stock/TWRP hashes and hardware baseline.
- `.github/workflows/validate.yml` — static validation on push/PR and optional
  manual DTB bundle packaging (no full ROM build on GitHub-hosted runners).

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
report under `Lineageos_work/vendor/sunelan/q968/metadata/`):

```bash
python3 tools/prepare_prebuilt_vendor.py --dry-run
```

In this workspace the script defaults to `twrp/extract/...` inputs and
`Lineageos_work/vendor/sunelan/q968` output. In a full LineageOS tree pass
explicit paths:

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

## LineageOS 20 build (Linux environment)

Place the device tree at `device/sunelan/q968`, the kernel repo at
`kernel/sunelan/q968`, generate the vendor/ODM prebuilt images, then:

```bash
source build/envsetup.sh
lunch lineage_q968-userdebug
m bootimage vendorbootimage dtboimage
# Full ROM: mka bacon (only after kernel + vendor prebuilt are ready)
```

The first full build is intentionally not run on Windows or on free
GitHub-hosted runners. The resulting `boot.img` / `vendor_boot.img` /
`dtbo.img` must be checked against the stock headers/hashes in
`twrp/stock/SHA256SUMS.txt`, `twrp/logs/S1-1_avb.md` and
`twrp/logs/S1-2_recovery_boot.md` before any flashing.

The validate workflow (`.github/workflows/validate.yml`) runs only static
checks on hosted Ubuntu. Optionally, a manual `workflow_dispatch` can pass a
URL to a DTB bundle and cache it to run `tools/pack_devicetree.py`; it never
builds a ROM and does not need or store a PAT.

## Known open items

- First Linux LineageOS 20 build and first 5.15 Android boot are still to be
  validated on real hardware; do not flash without a verified backup and
  rollback plan.
- `tools/prepare_prebuilt_vendor.py --repack` has not yet been run here
  (only `--dry-run` was verified against image/extract hashes).
- UCP1301 speaker PA, camera userspace HAL/firmware (`gc02m1`/`gc05a2`),
  GSP/GPU and TEE VINTF/SELinux compatibility with the 5.15 vendor ABI need
  runtime verification; see `ksu-compat/q968_ksu_compat.md` (placeholder).
- USB UDC controller name (`musb-hdrc.0.auto`) and slab/PHY MUSB behavior
  must be confirmed after 5.15 boots; see `docs/q968-source-baseline.md` and
  the kernel doc `Documentation/q968/5.15-port.md`.
- Stock `ro.sf.lcd_density=136` vs 160 dpi in this tree is intentional for
  now; adjust with the UI/theme after first boot if needed.
