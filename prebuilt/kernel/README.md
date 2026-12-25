# Q968 prebuilt kernel bundle for vendor_boot

`q968-boot-kernel-bundle.tar.xz` contains the kernel outputs needed by
`tools/build_vendor_boot.py`:

- `out_sprd/arch/arm64/boot/dts/sprd/ums9620-q968.dtb`
- `out_sprd/modules/*.ko` — all 213 modules from the 5.15 kernel artifact
  (the union of `BOOT_KERNEL_MODULES` 77 entries and
  `BOARD_VENDOR_KERNEL_MODULES_LOAD` 136 entries, 213 total)

Source: `baipinaaa/android_kernel_sunelan_q968` main at commit
`e4f3dd94b` / `fa9bcf2d3` (CI artifact from kernel workflow run 51599905045,
artifact id 17774278622). Bundle sha256:
`789eddfb28f358708a9063c7638230c8b9785f2daa5017b6038fcf8dc9bf7010`.

Extract locally:

```bash
mkdir -p kernel-out
tar -xJf prebuilt/kernel/q968-boot-kernel-bundle.tar.xz -C kernel-out
python3 tools/build_vendor_boot.py --kernel-out kernel-out \
  --output out/vendor_boot.img --info-json out/vendor_boot_info.json
```

The `build-vendor-boot` workflow uses this bundle by default so the device
repository never compiles a kernel. If a `KERNEL_REPO_TOKEN` secret is set, it
instead downloads the latest successful `q968-5.15-kernel-*` artifact from the
kernel repository (or the `kernel_run_id` workflow_dispatch input) and falls
back to this bundle on failure.
