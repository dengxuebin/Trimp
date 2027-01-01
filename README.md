# Trimp

Trimp is a Windows x64 portable screenshot and OCR application based on the pinned upstream [sniplite](https://github.com/MrTangLuyao/sniplite) source.

This repository contains **Trimp-specific native source overlays, patch tooling, the application icon, and the Windows build workflow**. The upstream source is checked out by the workflow at a fixed commit; it is not vendored here.

## Current release: 0.3.4 Portable Standard

Trimp 0.3.4 adds a dedicated **Diagram Understanding graph canvas** with SVG export while keeping the default **Small-first OCR pipeline**. The OCR toolbar action and the in-progress recognition notice both display **“Recognizing”**:

- Press Ctrl+O to run OCR. Choose the recognition mode in Preferences: Automatic (Small-first), Table Recognition, Formula Recognition, or Diagram Understanding.
- PP-OCRv6 Small remains the first-stage recognizer for ordinary text.
- Table-like geometry, mathematical notation, empty output, or obviously insufficient Small output can trigger PaddleOCR-VL.
- Automatic mode keeps PP-OCRv6 Small first and uses PaddleOCR-VL as a fallback. Explicit Table and Formula modes send the full selection directly to PaddleOCR-VL. Diagram Understanding uses a separate Qwen3-VL model and llama-server instance on port 11889.
- PaddleOCR table tokens (\`<fcel>\`, \`<nl>\`, \`<lcel>\`, \`<ecel>\`) are normalized into rows and tab-separated cells; split currency cells such as \`$\` + \`106,010\` are joined.
- The OCR result panel includes **Save**: tables save as UTF-8-BOM CSV (or Markdown from the Markdown view), diagrams open as a native graph canvas and save as editable SVG or structured JSON, and ordinary text saves as TXT.
- Diagram Understanding reconstructs nodes, process boxes, decision diamonds, connectors and arrow directions from schema-constrained JSON. The same graph data powers the native preview and SVG export.
- If the diagram model is missing or inference fails, Trimp reports the problem rather than silently substituting plain-text OCR. Models are not bundled in the EXE; PaddleOCR-VL and Qwen3-VL use separate model and mmproj paths.

The table-token parser and Qwen3-VL request schema have source-level tests. The Windows build and shared core test suite are checked in Actions. Actual GUI rendering, SVG opening and live Qwen3-VL inference on Intel Arc/Vulkan still require manual Windows testing.
## Diagram model setup\n\nDownload these two files separately; they are not included in the portable EXE:\n\n- [Qwen3-VL-4B-Instruct Q4_K_M main model](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/Qwen3VL-4B-Instruct-Q4_K_M.gguf)\n- [Qwen3-VL-4B-Instruct Q8_0 mmproj](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf)\n\nPlace both in `D:\\software\\Trimp\\models` or change their paths in Preferences → OCR. The diagram server uses port `11889`; the PaddleOCR-VL server retains port `11888`. Vulkan compatibility depends on the installed llama-server build and should be tested on the target GPU.\n\n## Build

The workflow `.github/workflows/build-trimp-gguf-ocr.yml` runs on pushes to `main` and can also be started manually with `workflow_dispatch`.

It:
1. Checks out upstream sniplite at commit `7f5091422ee90d7b1c79917d38185f585f0d0da8`.
2. Audits the Trimp GGUF and Small-first OCR overlays.
3. Applies `build-support/trimp/apply_trimp_patch.py`.
4. Applies the multi-size Trimp application icon.
5. Builds `trimp_0.3.4_portable_standard.exe` for Windows x64 with Zig 0.17.1.
6. Runs the Trimp and shared core test suite, verifies file version and SHA-256, then uploads the EXE as a workflow artifact.

The workflow artifact is temporary (14-day retention). A downloadable binary is also provided in the successful workflow run's Artifacts section.

## Source provenance

- Trimp source overlay: migrated from [dengxuebin/LatLat](https://github.com/dengxuebin/LatLat), branch `feature/trimp-gguf-ocr-20261231`, then updated on the independent Trimp repository.
- Upstream: [MrTangLuyao/sniplite](https://github.com/MrTangLuyao/sniplite), pinned at `7f5091422ee90d7b1c79917d38185f585f0d0da8`.

See [UPSTREAM.md](UPSTREAM.md) for provenance and license notes.

