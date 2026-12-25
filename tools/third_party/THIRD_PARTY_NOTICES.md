# Third-party tools

The scripts in this directory are vendored, unmodified copies of AOSP tools
used only for local/CI static packaging checks:

- `mkdtboimg.py` — AOSP `system/libufdt/utils/src/mkdtboimg.py`
  (Android 13 release branch, Apache-2.0). Used by `tools/pack_devicetree.py`
  to pack `dtb.cfg` / `dtbo.cfg` into dt_table images.
- `mkbootimg.py` — AOSP/LineageOS `system/tools/mkbootimg/mkbootimg.py`
  (header_v4-capable, LineageOS 19.1 branch, Apache-2.0). Kept for
  header/packing inspection; LineageOS builds use the copy in its own tree.

Both files retain their original Apache-2.0 copyright headers.
