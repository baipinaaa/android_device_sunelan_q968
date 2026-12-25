# LineageOS recovery resources (Q968 / YQ5)

This directory holds the device-private resources merged into the LineageOS
recovery image by the Android build system:

- `res/images/*.png` — framebuffer resources for the 3.5" 320x480 panel
  (fastbootd / logo / font).  The build system picks these up through
  `TARGET_PRIVATE_RES_DIRS` (see `build/make/core/Makefile`) and they are
  packed into `vendor_boot` because `BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT`
  is enabled in `BoardConfig.mk`.
- Recovery configuration lives in `BoardConfig.mk`
  (`TARGET_RECOVERY_FSTAB`, `TARGET_RECOVERY_PIXEL_FORMAT`,
  `TARGET_RECOVERY_UI_SCREEN_WIDTH`), `device.mk`
  (`AB_OTA_POSTINSTALL_CONFIG` + update_engine/bootcontrol packages) and
  `rootdir/etc/init.recovery.YQ5.rc`.

There is no prebuilt recovery binary in this repository: the LineageOS
recovery image (and its `vendor_boot` ramdisk) is produced only by a full
LineageOS 20 build, e.g. `m vendorbootimage` / `m bootimage` on a Linux
host or CI with the full source tree.  The lightweight
`tools/build_vendor_boot.py` helper used by the GitHub Actions workflow
packs the boot kernel/modules only and does not include recovery.
