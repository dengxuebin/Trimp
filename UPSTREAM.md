# Upstream source and provenance

Trimp is derived from the upstream sniplite project:

- Repository: https://github.com/MrTangLuyao/sniplite
- Pinned source commit: `7f5091422ee90d7b1c79917d38185f585f0d0da8`
- The Windows build workflow clones that exact commit before applying the Trimp patch and source overlay.

The Trimp-specific files in `build-support/trimp/` were recovered from:
- Repository: https://github.com/dengxuebin/LatLat
- Branch: `feature/trimp-gguf-ocr-20261231`
- Source branch head inspected during migration: `b3bd3564c41c3cbd6eb2eaf7edbb73b515cb3e2c`

The upstream project license applies to the upstream source fetched during build. The Trimp-specific changes remain separate in this repository. Consult the upstream repository's LICENSE file for the exact upstream license terms:
https://github.com/MrTangLuyao/sniplite/blob/7f5091422ee90d7b1c79917d38185f585f0d0da8/LICENSE

No LatLat application source is included in this repository.
