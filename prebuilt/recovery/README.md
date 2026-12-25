# Q968 prebuilt recovery root for vendor_boot

`q968-recovery-root.tar.xz` is the verified TWRP recovery root used when
building Q968 `vendor_boot.img`:

- 3647 archive entries, 17,177,253 bytes, sha256
  `c94496436c93a0b8224bb95039afff7dfea57b5075846de210b483d8b82c02d3`
- extracted from the working TWRP ramdisk (`_work/run2_ramdisk.cpio`,
  96,681,216 bytes) after removing duplicate entries
- keeps POSIX modes and symlinks (for example `init -> /system/bin/init`,
  executable `system/bin/recovery` and `system/bin/init`)
- contains `system/bin/recovery`, `twres`, `sepolicy`, `file_contexts*`,
  `init.recovery.usb.rc`, `system/etc/recovery.fstab` and the stock
  `first_stage_ramdisk/*` files
- intentionally excludes `lib/modules/*`, `ramdisk-files*` and
  `twrp_ramdisk-timestamp`; `tools/build_vendor_boot.py` adds the 5.15
  kernel module set and dependency-ordered `modules.load` files, then
  overlays the device-tree `rootdir/etc/*` files (`fstab.YQ5`,
  `init.recovery.YQ5.rc`, `prop.default`, etc.)

The archive is PAX tar compressed with xz preset 6, with uid/gid/mtime
normalized to 0 for reproducible builds.

Extract/inspect locally:

```bash
tar -tJf prebuilt/recovery/q968-recovery-root.tar.xz | head
```
