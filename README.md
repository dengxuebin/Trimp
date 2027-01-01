# Trimp

Trimp is a Windows x64 portable screenshot and OCR application based on the pinned upstream [sniplite](https://github.com/MrTangLuyao/sniplite) source.

This repository contains **Trimp-specific source overlays, patch tooling, and the Windows build workflow**. The upstream source is checked out by the workflow at a fixed commit; it is not vendored here.

## Current baseline

The migrated source is the Trimp **0.2.0 GGUF OCR** baseline recovered from the `feature/trimp-gguf-ocr-20261231` branch in the former development repository `dengxuebin/LatLat`.

It includes:
- Trimp branding and portable-standard build patch.
- Native Windows OCR integration for the local PaddleOCR-VL GGUF service.
- Trimp configuration, preferences, labels, and OCR request/response handling.
- A Windows x64 GitHub Actions workflow using Zig 0.17.1.

## Build

The workflow `.github/workflows/build-trimp-gguf-ocr.yml` runs on pushes to `main` and can also be started manually with `workflow_dispatch`.

It:
1. Checks out upstream sniplite at commit `7f5091422ee90d7b1c79917d38185f585f0d0da8`.
2. Audits the Trimp overlay.
3. Applies `build-support/trimp/apply_trimp_patch.py`.
4. Builds `trimp_0.2.0_portable_standard.exe` for Windows x64.
5. Runs the shared core test suite and uploads the EXE as a workflow artifact.

The workflow artifact is temporary (14-day retention). Release assets should be created only after the corresponding build and tests succeed.

## Planned next development

The next feature target is a **single-button, Small-first OCR pipeline with PaddleOCR-VL fallback**:
- Run PP-OCRv6 Small first for ordinary text.
- Escalate to VL for tables, formulas, mixed content, charts, or demonstrably incomplete/poor Small output.
- When escalating, send the full screenshot to VL so reading order and surrounding text are preserved.
- If VL fails, retain the Small result.
- Keep one native recognition button and the `Ctrl+O` shortcut.

This behavior is **not yet implemented in the migrated 0.2.0 baseline** and must not be considered part of the current executable until built and tested.

## Source provenance

- Trimp source overlay: migrated from [dengxuebin/LatLat](https://github.com/dengxuebin/LatLat), branch `feature/trimp-gguf-ocr-20261231`.
- Upstream: [MrTangLuyao/sniplite](https://github.com/MrTangLuyao/sniplite), pinned at `7f5091422ee90d7b1c79917d38185f585f0d0da8`.

See [UPSTREAM.md](UPSTREAM.md) for provenance and license notes.
