# FloorScan: Product Review

Internal assessment of where FloorScan stands as of April 2026.

## What Works

- SpatialLM inference runs on consumer GPU (RTX 4060 Ti)
- Wall detection: 100% accuracy on tested scenes (count match)
- Inference time: 4-9 seconds per scene
- VRAM usage: 2-3 GB with flash-attn, 3-8 GB without
- Test data pipeline: 107 real scenes available from HuggingFace
- CLI interface with 5 subcommands
- Export to SVG/DXF/IFC (implemented in stages.py)
- BDD test suite: 26 scenarios across 4 feature files

## What Doesn't Work Yet

- flash-attn build fails on PyTorch 2.10+cu128 (CUDA_HOME not set, version mismatch)
- OOM on large scenes (>100K points) without flash-attn
- MASt3R-SLAM not integrated (clone + build separately, research code)
- No web app yet (spec written at webapp-spec.md, not implemented)
- BDD step definitions not generated (Ollama agent failed on bash perms)
- No real GoPro video tested (only SpatialLM-Testset point clouds)
- Door/window detection less reliable than wall detection (67% vs 100%)
- IFC export depends on ifcopenshell which is hard to install on Linux

## Risk Assessment

| Risk | Severity | Mitigation |
|------|----------|------------|
| flash-attn build | HIGH | Pin PyTorch to 2.4.1+cu124, or wait for compatible wheel |
| MASt3R-SLAM dependency hell | HIGH | SLAM3R as fallback, or use pre-made point clouds |
| GoPro rolling shutter artifacts | MEDIUM | Not studied in papers, need real-world testing |
| Scale accuracy from monocular video | MEDIUM | Known +/-15%, could use AprilTag markers as ground control |
| Commercial building domain gap | MEDIUM | Published benchmarks are residential/apartment focused |
| CC-BY-NC-4.0 license on SpatialLM | HIGH | Cannot use commercially without license negotiation |

## Critical Path to MVP Demo

1. Fix flash-attn (pin PyTorch or set CUDA_HOME) -- 1 hour
2. Run full 107-scene benchmark -- 30 minutes
3. Test with real GoPro video through MASt3R-SLAM -- 4 hours
4. Build minimal web UI (upload + result viewer) -- 8 hours
5. Record demo video -- 2 hours

## License Warning

SpatialLM model and dataset are CC-BY-NC-4.0 (NonCommercial). For commercial use, need to:

- Contact Manycore Research for commercial license
- Or fine-tune on own data with permissively licensed base model
- MASt3R-SLAM license also needs review for commercial use
