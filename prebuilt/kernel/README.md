# Q968 prebuilt kernel bundle for vendor_boot

`q968-boot-kernel-bundle.tar.xz` contains only the kernel outputs needed by
`tools/build_vendor_boot.py`:

- `out_sprd/arch/arm64/boot/dts/sprd/ums9620-q968.dtb`
- `out_sprd/modules/*.ko` — the 82-module closure of `BOOT_KERNEL_MODULES`
  (76 listed modules + 6 transitive dependencies)

Source: `baipinaaa/android_kernel_sunelan_q968` main at commit
`e4f3dd94b` (CI artifact from kernel workflow run 51599905045, artifact id
17774278622). Bundle sha256:
`bf870414e4475ad9eb3e551f957f919b2766f542595d670d5d0cc5ef4219cc79`.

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
