# ksu-compat (Q968 / LineageOS 20 bring-up skeleton)

This directory is a **placeholder** for the KernelSU/BakaSU userspace ABI
compatibility work on Q968. It is intentionally not wired into the
LineageOS device build yet and does not block the first device-tree build.

Background:
- The Q968 TWRP kernel is Linux 5.4.210 + BakaSU (manual hooks on `stat`,
  `exec`, `open`, `reboot`, input and LSM) and boots stock Android 13.
- The LineageOS 20 kernel is Linux 5.15.227 (Unisoc Qogirn6pro tree,
  KernelSU/KSU-compatible integration planned in the kernel repo).
- Userspace-facing ABI details that need verification when the 5.15 kernel
  reaches Android boot are documented in `q968_ksu_compat.md`.

Status: documentation/placeholder only. Do not add shims to the device tree
until the kernel branch is selected and a runtime ABI test is possible.
See `q968_ksu_compat.md` for the open checklist.
