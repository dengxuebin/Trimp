# Trimp

Trimp is a Windows x64 portable screenshot and OCR application based on the pinned upstream [sniplite](https://github.com/MrTangLuyao/sniplite) source.

This repository contains **Trimp-specific native source overlays, patch tooling, the application icon, and the Windows build workflow**. The upstream source is checked out by the workflow at a fixed commit; it is not vendored here.

## Current release: 0.3.3 Portable Standard

Trimp 0.3.3 adds a selectable **Diagram Understanding** mode while keeping the default **Small-first OCR pipeline**. The OCR toolbar action and the in-progress recognition notice both display **“Recognizing”**:

- Press Ctrl+O to run OCR. Choose the recognition mode in Preferences: Automatic (Small-first), Table Recognition, Formula Recognition, or Diagram Understanding.
- PP-OCRv6 Small remains the first-stage recognizer for ordinary text.
- Table-like geometry, diagram-like spatial layouts, mathematical notation, empty output, or obviously insufficient Small output can trigger PaddleOCR-VL.
- Automatic mode lets VL classify text, tables and diagrams when Small-first detection calls for fallback. Explicit Table, Formula and Diagram Understanding modes send the full selection directly to PaddleOCR-VL.
- PaddleOCR table tokens (\`<fcel>\`, \`<nl>\`, \`<lcel>\`, \`<ecel>\`) are normalized into rows and tab-separated cells; split currency cells such as \`$\` + \`106,010\` are joined.
- The OCR result panel includes **Save**: tables save as UTF-8-BOM CSV (or Markdown from the Markdown view), diagrams display a Markdown summary and save structured JSON, and ordinary text saves as TXT.
- Diagram Understanding explains the diagram purpose and structure, traces supported relationships and arrow directions, and returns Markdown plus structured JSON with groups, nodes, normalized positions, edges, reading order, chart data and uncertainty notes. Mermaid is included when useful; SVG reconstruction is not included.
- If VL fails, the original Small result is retained. No additional model is bundled; existing PaddleOCR-VL server/model/mmproj settings are reused.

The table-token parser has a source-level unit test. The Windows build and shared core test suite are checked in Actions; actual GUI behavior and real GGUF inference still require manual Windows testing with representative tables and diagrams.
## Build

The workflow `.github/workflows/build-trimp-gguf-ocr.yml` runs on pushes to `main` and can also be started manually with `workflow_dispatch`.

It:
1. Checks out upstream sniplite at commit `7f5091422ee90d7b1c79917d38185f585f0d0da8`.
2. Audits the Trimp GGUF and Small-first OCR overlays.
3. Applies `build-support/trimp/apply_trimp_patch.py`.
4. Applies the multi-size Trimp application icon.
5. Builds `trimp_0.3.3_portable_standard.exe` for Windows x64 with Zig 0.17.1.
6. Runs the Trimp and shared core test suite, verifies file version and SHA-256, then uploads the EXE as a workflow artifact.

The workflow artifact is temporary (14-day retention). A downloadable binary is also provided in the successful workflow run's Artifacts section.

## Source provenance

- Trimp source overlay: migrated from [dengxuebin/LatLat](https://github.com/dengxuebin/LatLat), branch `feature/trimp-gguf-ocr-20261231`, then updated on the independent Trimp repository.
- Upstream: [MrTangLuyao/sniplite](https://github.com/MrTangLuyao/sniplite), pinned at `7f5091422ee90d7b1c79917d38185f585f0d0da8`.

See [UPSTREAM.md](UPSTREAM.md) for provenance and license notes.

