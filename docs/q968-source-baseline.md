# Q968 LineageOS 20 device-tree source baseline

This document inventories the verified Q968 (`YQ5` / Unisoc UMS9620 / `qogirn6pro`)
material in this workspace that the LineageOS 20 device tree is derived from.
The TWRP tree and the stock firmware dumps are the hardware baseline; the TCL OT5
device tree is only a directory / LOS product-configuration template.

## 1. Hardware identity (verified from stock dumps and TWRP runtime)

| Item | Value |
|---|---|
| Product / device | Sunelan Q968 / `YQ5` / `YQ5_10CN_FIH` |
| SoC / platform | Unisoc UMS9620 (`qogirn6pro`), 4x Cortex-A76 + 4x Cortex-A55 |
| Stock Android | Android 13, build `TP1A.220624.014/10CN_0_480`, API 33 |
| Bootloader | Unisoc U-Boot, A/B slots, boot image header v4, page 4096 |
| Display | ST7796S 1-lane MIPI, 320x480, 68x121 mm, GPIO10 backlight |
| Touch | Hynitron `hyn_ts`, I2C3 `@0x15` |
| Fingerprint | Microarray fingerprint, `microarray_fp` |
| Charger / gauge | BQ2560x `@0x6b` (I2C6), BQ2597x `@0x65`, UMP96xx fuel gauge |
| Flash | OCP8137 `@0x63`, GPIO119/GPIO112/GPIO59 |
| Audio | UMP9620 codec + UCP1301 speaker PA hook + FSA4480 |
| Modem | 5G NR SA VoLTE / IMS (`com.spreadtrum.ims`) |
| USB | Stock 5.4 `sys.usb.controller=musb-hdrc.0.auto`; runtime re-check required on 5.15 |

## 2. Boot / partition baseline (stock firmware)

| File | SHA-256 |
|---|---|
| `boot_a.bin` (64 MiB stock boot_a; also used by the 5.15 packer) | `f794be131c30fd3c667ae2151de3aa635c2086cbe77c9353d4b218ecdcebb35c` |
| `twrp/extract/super/vendor_a.img` (492.7 MiB stock vendor_a) | `48e5c92cc62b0e12326584bf65c1e778a4d796ec660173493f7e1447407dead3` |
| `twrp/extract/super/odm_a.img` (226.3 MiB stock odm_a) | `ff015599a6b0e85901be1f7e9f8cd37ef07450c9dbc858e698f6cdd4ae3b1ebf` |

- `twrp/stock/SHA256SUMS.txt` contains the hashes of the remaining stock
  partition images (`vendor_boot_a.bin`, `dtb_a.bin`, `dtbo_a.bin`,
  `vbmeta_*`, `uboot_a.bin`, `misc.bin`, ...).
- `twrp/stock/vendor_boot_a.bin` is 104857600 bytes; the packing script
  `twrp/build/pack_vendor_boot.py` checks its v4 header (page 4096,
  header size 2128, DTB 160163 bytes, 1x108-byte table entry, embedded
  vbmeta 2240 bytes) and the AVB footer.
- Dynamic super layout (`twrp/logs/S1-3_stock_config.md`):
  `BOARD_SUPER_PARTITION_SIZE := 5872025600`,
  group `group_unisoc` size `5867831296`, logical partitions
  `system system_ext vendor odm product vendor_dlkm` (all EROFS).
- `BOOT_KERNEL_MODULES` = 77 modules and `BOARD_VENDOR_KERNEL_MODULES_LOAD`
  = 136 modules (disjoint union = all 213 modules from the 5.15 kernel
  artifact), taken from the 5.15 kernel tree module lists below; the exact
  lists are embedded in `BoardConfig.mk` and compared by
  `tools/validate_device_tree.py`.

## 3. Reusable TWRP device-tree material

| File | SHA-256 | Use in LOS20 tree |
|---|---|---|
| `twrp/device/sunelan/q968/BoardConfig.mk` | `f41d7950a38e605322c6d93265193c2a4269378c3ce9c22d81053153aa464e5a` | Partition/header/display baseline |
| `twrp/device/sunelan/q968/device.mk` | `9f5b1402a75d969931172ea34d5105535636a3d517f85fd258bcb3cef70b4400` | fstab/init copy conventions |
| `twrp/device/sunelan/q968/recovery.fstab` | `34af0f441dcbaf6d9683483df1945cbad10a01e6fe6a237f0a723ba1c0f9a9fe` | fstab entries (AVB flags documented) |
| `twrp/device/sunelan/q968/twrp.flags` | `10b0d1f812c3b9ddecc738585e48163a4b193d092a1842d4009c7f98b8411c26` | TWRP-only, not shipped in LOS |
| `twrp/device/sunelan/q968/recovery/root/init.recovery.YQ5.rc` | `8b8cb212b529c89022640723d014881a2410348bf60a46f024fdf7c798dd1d76` | recovery init / USB configfs baseline |
| `twrp/device/sunelan/q968/recovery/root/ueventd.YQ5.rc` | `0b0a82d611fc3dde35a3f4feca022e01d44eb0652a8f4f5889262f8226198d12` | ueventd additions reference |
| `twrp/device/sunelan/q968/recovery/root/prop.default` | `67828b4cbe78baada54a2d65a44c75b3497e5c38c8adfd79bb92a5423433f7bf` | verified recovery props |
| `twrp/extract/vendor_ramdisk/first_stage_ramdisk/fstab.YQ5` | `cc47692a5d140451aa0ef5e1a9a0f1e71215b29b0c5e100b705d4815abb16a28` | first-stage fstab baseline (AVB flags happen here) |

Additional verified material:

- `twrp/device/sunelan/q968/prebuilt/vendor/`: stock TEE / KeyMint /
  Gatekeeper binaries and libs used by TWRP (`vendor-prebuilt.mk`,
  `vendor-prebuilt.sha256`).
- `twrp/device/sunelan/q968/prebuilt/dtb` (160163 bytes) and
  `prebuilt/vendor_boot_vbmeta.bin` (2240 bytes) were extracted from the
  stock `vendor_boot_a.bin`.
- `twrp/extract/vendor_ramdisk/` is the unpacked stock vendor_boot ramdisk
  (677 entries): `first_stage_ramdisk/fstab.YQ5`, `ueventd.YQ5.rc`,
  `init.recovery.common.rc`, `prop.default`, file_contexts and policy.
- `twrp/extract/vendor/` (492.7 MiB) and `twrp/extract/odm/` (226.3 MiB)
  are unpacked stock EROFS partitions. They provide `vendor/etc/fstab.YQ5`,
  `vendor/build.prop`, VINTF manifests, init rc files and HAL binaries.
- `twrp/extract/vendor/` key properties: `ro.sf.lcd_density=136`,
  `ro.vendor.display.sr=true`, `ro.vendor.displayenhance=true`,
  `ro.surface_flinger.has_HDR_display=true`,
  `sys.usb.controller=musb-hdrc.0.auto` (note: separate `ro.product.ab_ota_partitions`
  includes non-Android partitions; LOS `AB_OTA_PARTITIONS` uses the 15
  Android images listed in `BoardConfig.mk`).
- `twrp/extract/odm/lib{,64}` contains the stock camera sensor userspace HALs
  (`libsensor_gc05a2_yq5.so`, `libsensor_gc02m1_yq5.so`, ...), i.e. camera
  sensors are userspace libraries, not kernel modules.
- `twrp/logs/S1-1_avb.md` (AVB chain / vbmeta), `S1-2_recovery_boot.md`
  (LK / recovery-as-vendor_boot), `S1-3_stock_config.md` (fstab / VINTF /
  sepolicy), `S1-4_display_touch.md` (display/touch), `S1-5_encryption.md`
  (FBE / metadata), `S1-6_kernel_config.md` (5.4 config vs 5.15).

## 4. Kernel repository baseline

- Repository: `Lineageos_work/android_kernel_sunelan_q968` (branch `main`,
  Linux 5.15.227 LTS, `q968_defconfig`, Q968 native DTS/DTBO, 213 modules).
- `tools/modules/q968-boot.modules` (77 lines, 77 modules) SHA-256
  `4711fac647b75ce3f4dad36a720cadbcb2d43c7787787e40e496c269732fd6de`.
- `tools/modules/q968-vendor.modules` (136 lines, 136 modules) SHA-256
  `2af77311c1a8bbdc0537a1ad17fa7a6413374b46c07819e3404a33424de56c73`.
- `tools/build_q968.sh` defines the kernel make flags mirrored in
  `TARGET_KERNEL_ADDITIONAL_FLAGS` (`BSP_BUILD_*`, `CONFIG_DTB_ORIGINAL=y`,
  `DTC_FLAGS_*=-@`, `KCFLAGS`).
- `tools/dtb.cfg` / `tools/dtbo.cfg`: `page_size=2048`, `version=0`, base
  `sprd/ums9620-q968.dtb` id `0x0`, overlay
  `sprd/ums9620-q968-overlay.dtbo` id `0x2700`. The device tree copies are
  byte-identical.
- `Documentation/q968/5.15-port.md` (SHA-256
  `343f60f35971452d7af126df47e895fc407ac9dbbb44624278b4d0db43de0e84`)
  records the hardware differences, module split, UCP1301 hook status and
  §5.3 device-tree conventions.
- Latest delivered kernel artifact:
  `Lineageos_work/delivery/q968-5.15-kernel-e4f3dd94b/` (Image, DTBs, 213
  modules, `SHA256SUMS`).

## 5. Reference template (not Q968 hardware truth)

`TCL_Reference/android_device_tcl_ot5` (branch `lineage-20`, commit
`379f7c5`) supplies the LOS device-tree layout: `BoardConfig.mk`, `device.mk`,
`lineage_t508n.mk`, `lineage.dependencies`, overlay structure, standalone
build script, `prepare_prebuilt_vendor.py` and the KernelSU userspace shim
build system. TCL-specific paths (`device/tcl/t508n`, `kernel/tcl/ums9620`,
`vendor/tcl/t508n`, `25100000.dwc3`, KeypadParts, physical keypad, FT6336U,
ST7365P, TCL partition differences) are intentionally **not** copied.

## 6. Recovery

The Q968 device tree no longer ships a prebuilt TWRP recovery root. Recovery
is configured the LineageOS way: `BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT
:= true`, `TARGET_RECOVERY_FSTAB`, `TARGET_RECOVERY_PIXEL_FORMAT` and
`TARGET_RECOVERY_UI_SCREEN_WIDTH` in `BoardConfig.mk`, device-private
resources in `recovery/res/images/` (fastbootd/logo/font PNGs for the
320x480 panel), `AB_OTA_POSTINSTALL_CONFIG` plus update_engine/bootcontrol
packages in `device.mk`, and the `init.recovery.YQ5.rc` `early_hal` /
`vendor.boot-default` / `/metadata/ota` hooks. The recovery image and its
vendor_boot ramdisk are produced only by a full LineageOS 20 build; the
lightweight `tools/build_vendor_boot.py` CI path is boot-only.
