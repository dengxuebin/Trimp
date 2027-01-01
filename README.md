# Trimp

Trimp is a Windows x64 portable screenshot and OCR application based on the pinned upstream [sniplite](https://github.com/MrTangLuyao/sniplite) source.

This repository contains **Trimp-specific native source overlays, patch tooling, the application icon, and the Windows build workflow**. The upstream source is checked out by the workflow at a fixed commit; it is not vendored here.

## Current release: 0.3.0 Portable Standard

Trimp 0.3.0 introduces a single-button, **Small-first OCR pipeline with PaddleOCR-VL fallback**:

- Press `Ctrl+O` to run the one native recognition action.
- PP-OCRv6 Small is the first-stage recognizer for ordinary text.
- Table-like layout, mathematical notation, empty output, or obviously insufficient Small output triggers PaddleOCR-VL.
- The fallback sends the **entire screenshot** to VL and asks it to preserve reading order, ordinary text, Markdown tables, and LaTeX formulas.
- If VL fails, the original Small result is retained.
- The UI does not expose manual model/task selection. VL service, model, and mmproj paths remain configurable in preferences.

The automatic escalation checks are heuristic. The Windows build and shared core test suite passed, but full desktop interaction and real-world GGUF inference still require user testing on Windows.

## Build

The workflow `.github/workflows/build-trimp-gguf-ocr.yml` runs on pushes to `main` and can also be started manually with `workflow_dispatch`.

It:
1. Checks out upstream sniplite at commit `7f5091422ee90d7b1c79917d38185f585f0d0da8`.
2. Audits the Trimp GGUF and Small-first OCR overlays.
3. Applies `build-support/trimp/apply_trimp_patch.py`.
4. Applies the multi-size Trimp application icon.
5. Builds `trimp_0.3.0_portable_standard.exe` for Windows x64 with Zig 0.17.1.
6. Runs the Trimp and shared core test suite, verifies file version and SHA-256, then uploads the EXE as a workflow artifact.

The workflow artifact is temporary (14-day retention). A downloadable binary is also provided in the successful workflow run's Artifacts section.

## Source provenance

- Trimp source overlay: migrated from [dengxuebin/LatLat](https://github.com/dengxuebin/LatLat), branch `feature/trimp-gguf-ocr-20261231`, then updated on the independent Trimp repository.
- Upstream: [MrTangLuyao/sniplite](https://github.com/MrTangLuyao/sniplite), pinned at `7f5091422ee90d7b1c79917d38185f585f0d0da8`.

See [UPSTREAM.md](UPSTREAM.md) for provenance and license notes.
