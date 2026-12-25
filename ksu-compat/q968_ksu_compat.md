# Q968 KernelSU-compatible userspace ABI checklist

Status: **open / placeholder**. No shim is built or installed by the
LineageOS 20 device tree in this phase.

## Scope

LineageOS 20 (Android 13, API 33) on Q968 must start using a Linux 5.15.227
Qogirn6pro kernel. The existing TWRP/BakaSU 5.4 kernel and the stock Android 13
user space already boot together, but the 5.15 kernel + stock/Q968 userspace
combination has not yet been validated on the phone.

## Items to verify after the first 5.15 boot

1. **Camera (userspace HAL, no kernel sensor drivers)**
   - Stock `odm/lib{,64}` contains `libsensor_gc02m1*.so` and
     `libsensor_gc05a2*.so`; `vendor/firmware` has `gc02m1_front_yq5*` and
     `gc05a2_main_yq5*` blobs.
   - Kernel side is the generic `sprd_camera.ko` / `sprd_sensor.ko` and the
     DTS camera nodes. Verify `/dev/video*`, media/V4L2 entity graph and
     proprietary HAL ioctls match the 5.4 vendor ABI.
2. **Audio / UCP1301 speaker PA**
   - Stock `vendor/lib/hw/audio.primary.whale.so` controls UCP1301 through
     tinyalsa mixer names (`UCP1301_RCV Switch`, `UCP1301 Class Mode`,
     `UCP1301 Product ID`, `UCP1301 I2C Index`, `set_ucp1301_param_with_number`,
     `ucp1301_switch`, ...), not through a kernel module.
   - The 5.15 kernel tree has `sound/soc/sprd/unisoc/machine/sprd-asoc-card-utils-hook.c`
     with `sprd,spk-ext-pa-info = <0 0 4 0 2 1 1 1>` support; verify mixer
     controls and routing when booting Android.
3. **Display / GSP / GPU**
   - Stock userspace `sprd_gsp`/`sprd_drm` ioctl and buffer-sharing ABI must
     match the 5.15 kernel (`sprd-drm`, `sprd-gsp`, `sprd-dmabuf`, `sprd-ion`
     modules from the kernel module lists).
4. **KernelSU / BakaSU**
   - The LineageOS kernel repository will provide the KSU integration (manual
     hook or LSM). Check `su` access (`u:r:ksu:s0`), `KSU_VERSION`, mount
     namespace behavior and SELinux denials after boot.
   - Only add a userspace shim here if a concrete ABI incompatibility is
     observed; record the command/output in this file.
5. **SELinux / VINTF**
   - Q968 stock ODM has Android 13 precompiled sepolicy, target-level 6 and
     HIDL 1.2 boot/keymint/gatekeeper/trusty HALs. Confirm no additional
     device policy is needed for the 5.15 kernel.

## Future output (not implemented yet)

- `q968_ksu_compat` build hook (only if required)
- runtime probe script for camera/audio/GSP/KSU checks
- results log from the first successful 5.15 Android boot
