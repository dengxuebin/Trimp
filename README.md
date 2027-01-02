# Trimp

Trimp is a Windows x64 portable screenshot and OCR application based on the pinned upstream [sniplite](https://github.com/MrTangLuyao/sniplite) source.

This repository contains **Trimp-specific native source overlays, patch tooling, the application icon, and the Windows build workflow**. The upstream source is checked out by the workflow at a fixed commit; it is not vendored here.

## Current release: 0.3.16 Portable Standard

Trimp 0.3.16 improves **PaddleOCR-VL structured Diagram output** while keeping the default **Small-first OCR pipeline**. When the local VL server returns a non-success HTTP status, Trimp saves the status and response body to `%TEMP%\Trimp-PaddleOCR-VL-error.txt` and displays the path in the notification. Trimp also starts `llama-server` with `--log-file`, `--verbose` and `--log-colors off`; this raises logging above the default verbosity 3 (Info) so Trace/Debug messages from MTMD image processing are retained without ANSI color codes. The log is written to `%TEMP%\Trimp-PaddleOCR-VL-server.log`. Version 0.3.16 uses a fresh local port (11889) so it does not silently reuse a server left running by an earlier build without logging enabled. Transport failures still identify the exact WinHTTP step and error code. Diagram Understanding reads the task selected by the active capture session and requests JSON-only output using shallow json_object mode. In addition to the canonical nodes/edges format, Trimp converts nested semantic JSON objects into hierarchical node-and-connector SVGs. Diagram responses never fall through into table normalization. If neither structure can be reconstructed, Trimp saves the original model reply to `%TEMP%\\Trimp-Diagram-raw-response.txt` and shows a diagnostic. The OCR toolbar's **“Recognizing”** state remains included:

- Press Ctrl+O to run OCR. Choose Automatic (Small-first), Table Recognition, Formula Recognition, or Diagram Understanding in Preferences.
- PP-OCRv6 Small remains the first-stage recognizer for ordinary text. Explicit Table, Formula and Diagram modes send the selection directly to PaddleOCR-VL.
- Diagram Understanding asks the vision model for a structured description of the complete visual: groups, component nodes, normalized positions, connectors, arrow direction, reading order, chart values and uncertainty notes. It is not limited to transcribing labels.
- Trimp reconstructs a true, scalable SVG locally from the returned structure. Flowcharts include common node shapes, group containers and directed connectors. Bar and line chart data can also be rendered as SVG.
- The result panel's **Save** dialog defaults to **SVG (*.svg)** for diagrams. JSON (the source structure), Markdown (the explanation) and text remain available as alternate formats. The SVG is vector artwork, not an embedded screenshot, and can be opened in browsers or vector editors.
- SVG geometry is inferred from model-provided positions and relationships. It is designed to be editable and reviewable; uncertain or ambiguous relationships should still be checked against the source image.
- Table recognition preserves rows and columns as TSV; the Save dialog exports UTF-8-BOM CSV or Markdown from the Markdown view. Ordinary text saves as TXT.
- If VL fails or the returned diagram structure is invalid, the original OCR text/diagram explanation is retained; no fake SVG is substituted. No additional model is bundled; existing PaddleOCR-VL server/model/mmproj settings are reused.

Source-level tests cover table normalization, XML-safe SVG text, directed connectors and chart rendering. Windows build and shared core tests run in GitHub Actions. Actual GUI behavior and real GGUF inference still require manual Windows testing with representative diagrams and charts. The local SVG renderer rejects empty diagram structures: a diagram must include at least one node, while a chart must include non-empty categories and series. When a response contains no usable structure, Trimp explicitly reports the failure and saves the unmodified model reply for diagnosis instead of displaying it as a Markdown/table result. For PaddleOCR-VL HTTP errors, inspect `%TEMP%\Trimp-PaddleOCR-VL-error.txt` for the HTTP response and `%TEMP%\Trimp-PaddleOCR-VL-server.log` for the underlying llama.cpp error.

## Build

The workflow `.github/workflows/build-trimp-gguf-ocr.yml` runs on pushes to `main` and can also be started manually with `workflow_dispatch`.

It:
1. Checks out upstream sniplite at commit `7f5091422ee90d7b1c79917d38185f585f0d0da8`.
2. Audits the Trimp GGUF and Small-first OCR overlays.
3. Applies `build-support/trimp/apply_trimp_patch.py` (including SVG rendering and saving).
4. Applies the multi-size Trimp application icon.
5. Builds `trimp_0.3.16_portable_standard.exe` for Windows x64 with Zig 0.17.1.
6. Runs the Trimp and shared core test suite, verifies file version and SHA-256, then uploads the EXE as a workflow artifact.

The workflow artifact is temporary (14-day retention). A downloadable binary is also provided in the successful workflow run's Artifacts section.

## Source provenance

- Trimp source overlay: migrated from [dengxuebin/LatLat](https://github.com/dengxuebin/LatLat), branch `feature/trimp-gguf-ocr-20261231`, then updated on the independent Trimp repository.
- Upstream: [MrTangLuyao/sniplite](https://github.com/MrTangLuyao/sniplite), pinned at `7f5091422ee90d7b1c79917d38185f585f0d0da8`.

See [UPSTREAM.md](UPSTREAM.md) for provenance and license notes.

