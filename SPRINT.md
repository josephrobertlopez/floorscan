# Sprint: GoPro Floorplan Pipeline v1

## Dependency Graph

```mermaid
graph TD
    P0["Phase 0: Environment (2h)"]
    P1["Phase 1: Sample Data Smoke Test (2h)"]
    P2["Phase 2: Point Cloud Cleanup (2h)"]
    P3["Phase 3: SLAM Integration (4h) ⚠ CRITICAL"]
    P4["Phase 4: Export Formats (3h)"]
    P5["Phase 5: E2E Integration (2h)"]
    P6["Phase 6: Adversarial Hardening (2h)"]

    P0 --> P1
    P0 --> P3
    P1 --> P2
    P3 --> P2
    P2 --> P4
    P2 --> P5
    P4 --> P5
    P5 --> P6

    style P3 fill:#ff6b6b,stroke:#333,color:#000
    style P0 fill:#4ecdc4,stroke:#333,color:#000
    style P6 fill:#ffe66d,stroke:#333,color:#000
```

**Critical path**: P0 → P3 → P2 → P4 → P5 → P6 = **15h**
**Parallel lane**: P0 → P1 (can run alongside P3 if SpatialLM testset download is independent of SLAM)

---

## Phase 0: Environment (2h)

**Goal**: Prove the RTX 4060 Ti 16GB can host the full pipeline.

### RED
- Run `nvidia-smi` — verify CUDA 12.1+, 16GB VRAM reported
- Run `pip install open3d torch torchvision --index-url https://download.pytorch.org/whl/cu121` — expect version conflicts or CUDA mismatch
- Run `python -c "import torch; print(torch.cuda.is_available())"` — expect `False` if driver/toolkit mismatch

### GREEN
- CUDA toolkit 12.1+ installed and visible
- PyTorch detects GPU with correct VRAM
- Open3D imports without segfault (known issue on some CUDA combos)

### REFACTOR
- Pin all versions in `requirements.txt` with exact hashes
- Create `scripts/check_env.py` that validates everything in one shot

### Gate
```bash
python -c "import torch; assert torch.cuda.is_available(); assert torch.cuda.get_device_properties(0).total_memory > 15e9"
```

### GPU Notes
- **Expected VRAM at idle**: ~300-500MB (driver overhead)
- **Risk**: PyTorch cu121 wheels vs system CUDA mismatch. If `nvidia-smi` shows CUDA 12.4 but you install cu121 wheels, it works (forward compat). If it shows CUDA 11.x, stop here.

### Known Risks
- Open3D GPU support is fragile — CPU fallback is fine for cleanup stage
- `torch.cuda.get_device_properties(0).total_memory` reports physical VRAM, not available — a 16GB card reports ~16GB regardless of current usage

### Blocks
- Everything. No phase proceeds without GREEN here.

---

## Phase 1: Sample Data Smoke Test (2h)

**Goal**: Prove SpatialLM produces layout text from a known-good point cloud.

### RED
- Download `SpatialLM-Testset` from HuggingFace
- Run inference on 1 scene with `SpatialLM-1.1-Qwen-0.5B` — expect fail: model not downloaded, tokenizer missing, or OOM
- Run `behave features/pipeline_e2e.feature --tags=@smoke` — expect all scenarios RED

### GREEN
- Install SpatialLM via `pip install` or clone + `pip install -e .`
- Download model weights: `huggingface-cli download manyoso/SpatialLM-Qwen-0.5B`
- Run inference on 1 scene — get `layout.txt` with wall/door/window lines
- Verify output is parseable (not garbage tokens)

### REFACTOR
- Wrap inference in CLI entry point: `python -m floorplan.infer --input scene.ply --output layout.txt`
- Add argparse with `--model-path`, `--device`, `--max-tokens`

### Gate
```bash
behave features/pipeline_e2e.feature --tags=@smoke
```

### GPU Notes
- **SpatialLM Qwen-0.5B**: ~2-4GB VRAM during inference
- **Peak**: ~4GB with KV cache on long sequences
- Leaves ~12GB headroom — SLAM and SpatialLM cannot run simultaneously but sequential is fine

### Known Risks
- SpatialLM expects a specific point cloud format (XYZ + optional RGB). If the test set uses a different convention, parsing will silently produce garbage.
- HuggingFace download may require auth token for gated models
- Qwen tokenizer has known issues with `trust_remote_code=True` requirement

### Blocks
- P0 must be GREEN
- Feeds into P2 (provides known-good point cloud for cleanup testing)

---

## Phase 2: Point Cloud Cleanup (2h)

**Goal**: Clean raw SLAM output into SpatialLM-compatible input.

### RED
- Run `behave features/point_cloud_cleanup.feature` — all scenarios fail
- Feed a raw MASt3R-SLAM `.ply` into SpatialLM — expect garbage output (noise, wrong scale, outliers)

### GREEN
- Implement Open3D pipeline:
  1. Statistical outlier removal (`cl, ind = pcd.remove_statistical_outlier(nb_neighbors=20, std_ratio=2.0)`)
  2. Voxel downsampling (`pcd.voxel_down_sample(voxel_size=0.05)`)
  3. Scale normalization (SLAM output is metric, SpatialLM expects meters — verify units match)
  4. Floor plane detection via RANSAC (`plane_model, inliers = pcd.segment_plane(...)`)
  5. Axis alignment (gravity direction → Y-up or Z-up depending on SpatialLM convention)
- All `.feature` scenarios pass

### REFACTOR
- Extract `CleanupConfig` dataclass:
  ```
  @dataclass
  class CleanupConfig:
      outlier_neighbors: int = 20
      outlier_std_ratio: float = 2.0
      voxel_size: float = 0.05
      ransac_distance_threshold: float = 0.02
      min_points: int = 100
  ```
- Make config loadable from YAML
- Add point count logging before/after each stage

### Gate
```bash
behave features/point_cloud_cleanup.feature
```

### GPU Notes
- **Open3D cleanup runs on CPU** — no VRAM impact
- Processing time: ~2-10s for typical room-scale clouds (100K-1M points)

### Known Risks
- SpatialLM's expected coordinate convention is not well-documented — may need to experiment with axis swaps
- Voxel size is scene-dependent: 0.05m works for rooms, not for warehouses
- If SLAM produces < 100 points, cleanup should fail fast with a diagnostic error, not silently produce an empty cloud

### Blocks
- P0 (environment)
- P1 (provides test point clouds for validation)
- P3 (provides real SLAM output to test against)
- P2 must be GREEN before P4 and P5

---

## Phase 3: SLAM Integration (4h) — CRITICAL PATH

**Goal**: Get MASt3R-SLAM producing `.ply` point clouds from MP4 video.

### RED
- Clone `MASt3R-SLAM` repo
- Run on sample MP4 — expect:
  1. Missing `dust3r` / `mast3r` submodule dependencies
  2. CUDA version conflicts with pre-built extensions
  3. `croco` model weights not found
  4. OOM on 16GB card if default config assumes 24GB+
- Run `behave features/slam.feature --tags=@integration` — all fail

### GREEN
- Install MASt3R-SLAM with all dependencies resolved:
  1. Clone with `--recursive` for submodules
  2. Build CUDA extensions: `cd dust3r/croco/models/curope && python setup.py build_ext --inplace`
  3. Download pretrained weights
  4. Patch config for 16GB VRAM (reduce `max_images`, lower resolution if needed)
- Feed sample MP4 → get `.ply` output with reasonable geometry
- Verify point cloud has > 1000 points and spans realistic dimensions

### REFACTOR
- Add VRAM monitoring wrapper:
  ```bash
  nvidia-smi --query-gpu=memory.used --format=csv -l 1 > vram_log.csv &
  MONITOR_PID=$!
  python run_slam.py --input video.mp4 --output cloud.ply
  kill $MONITOR_PID
  ```
- If peak VRAM > 14GB, implement OOM fallback:
  1. Reduce frame sampling rate
  2. Lower input resolution
  3. Fall back to SLAM3R (lighter alternative)
- Add `--max-frames` flag to cap memory usage

### Gate
```bash
behave features/slam.feature --tags=@integration
```

**GPU checkpoint** (run during SLAM execution):
```bash
nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv -l 1
```

### GPU Notes
- **MASt3R-SLAM**: 8-12GB VRAM depending on sequence length and resolution
- **Peak**: Can spike to 14GB+ on long sequences — dangerously close to 16GB limit
- **Frame extraction first**: `ffmpeg -i input.mp4 -vf "fps=2" frames/%04d.jpg` — 2 FPS is typical for indoor walkthroughs
- **OOM behavior**: PyTorch will throw `torch.cuda.OutOfMemoryError` — catch this and reduce batch size automatically

### Known Risks
- **Dependency hell is real**: MASt3R depends on dust3r depends on croco, each with their own CUDA extension builds. Budget 2h just for this.
- **Pre-built wheels don't exist** — you must compile CUDA extensions from source. If your GCC version doesn't match what PyTorch was compiled with, you get cryptic `undefined symbol` errors.
- **MASt3R-SLAM is research code** — no pip install, no versioned releases, breaking changes on main branch. Pin to a specific commit hash.
- **16GB is tight**: If SLAM uses 12GB and the PyTorch runtime uses 1GB, you have 3GB headroom. Any VRAM fragmentation and you OOM.
- **Fallback plan**: If MASt3R-SLAM cannot fit in 16GB, SLAM3R is a lighter alternative (same authors, ~6GB VRAM).

### Blocks
- P0 must be GREEN
- This is the critical path — P2 and P4 cannot validate with real data until P3 produces `.ply` output
- ffmpeg frame extraction is a sub-dependency (trivial but must happen first)

---

## Phase 4: Export Formats (3h)

**Goal**: Parse SpatialLM text output into structured geometry and export to SVG, DXF, IFC.

### RED
- Run `behave features/export.feature` — all scenarios fail
- SpatialLM output format: lines like `wall 0.0 0.0 5.0 0.0 0.1 2.4` (start_x, start_y, end_x, end_y, thickness, height)
- No parser exists yet

### GREEN
- Implement SpatialLM text parser:
  - Parse `wall`, `door`, `window` lines into dataclasses
  - Validate geometry (non-zero lengths, reasonable dimensions)
- Implement exporters:
  1. **SVG**: 2D floor plan view (walls as lines, doors as arcs, windows as dashed)
  2. **DXF**: Via `ezdxf` library — layers for walls/doors/windows
  3. **IFC**: Via `ifcopenshell` — basic `IfcWall`, `IfcDoor`, `IfcWindow` entities
- All `.feature` scenarios pass

### REFACTOR
- Template pattern for exporters:
  ```
  class Exporter(Protocol):
      def export(self, layout: Layout, output_path: Path) -> None: ...
  ```
- Register exporters by format string: `{"svg": SVGExporter, "dxf": DXFExporter, "ifc": IFCExporter}`
- Extract layout model into its own module (`floorplan/models/layout.py`)

### Gate
```bash
behave features/export.feature
```

### GPU Notes
- **No GPU usage** — all export is CPU-bound
- `ifcopenshell` can be slow to install (C++ compilation). Use pre-built wheels from `ifcopenshell` PyPI if available.

### Known Risks
- SpatialLM output format may vary between model versions — parser must be tolerant of whitespace and field ordering
- IFC export is the most complex — if it blocks, ship SVG + DXF first and add IFC in v2
- `ezdxf` is well-maintained; `ifcopenshell` has notoriously bad install ergonomics on Linux
- DXF coordinate system is Y-up; SVG is Y-down — watch for flipped floor plans

### Blocks
- P2 must be GREEN (need clean point cloud → SpatialLM → layout text to test parsing)
- P4 must be GREEN before P5 (E2E needs all export formats working)

---

## Phase 5: E2E Integration (2h)

**Goal**: Wire MP4 → frames → SLAM → cleanup → SpatialLM → export into a single CLI invocation.

### RED
- Run `behave features/pipeline_e2e.feature` — full suite, not just @smoke
- Run `python -m floorplan.pipeline --input walkthrough.mp4 --output floor.svg` — expect integration failures:
  - File path mismatches between stages
  - Intermediate files not found
  - VRAM not released between SLAM and SpatialLM stages

### GREEN
- Implement pipeline orchestrator:
  1. Frame extraction (ffmpeg subprocess)
  2. SLAM (MASt3R-SLAM → `.ply`)
  3. Cleanup (Open3D → cleaned `.ply`)
  4. Inference (SpatialLM → `layout.txt`)
  5. Export (layout → SVG/DXF/IFC)
- Add `torch.cuda.empty_cache()` between SLAM and SpatialLM stages
- Handle intermediate file passing via temp directory with structured naming
- All E2E scenarios pass

### REFACTOR
- Add `tqdm` progress bar across stages
- Add structured logging (`logging` module, not print statements)
- Define exit codes:
  - 0: success
  - 1: input file not found
  - 2: SLAM failure
  - 3: cleanup produced empty cloud
  - 4: SpatialLM inference failure
  - 5: export failure
- Add `--keep-intermediates` flag for debugging

### Gate
```bash
behave features/pipeline_e2e.feature
```

### GPU Notes
- **Sequential VRAM usage**: SLAM (8-12GB) then release, then SpatialLM (2-4GB)
- **Critical**: Must call `torch.cuda.empty_cache()` and `del model` between stages or VRAM won't be reclaimed
- **Total wall time estimate**: ~5-15 min for a 2-minute walkthrough video (dominated by SLAM)

### Known Risks
- VRAM fragmentation: even after `empty_cache()`, PyTorch may not release all VRAM back to the driver. If this happens, run SLAM and SpatialLM in separate subprocesses.
- ffmpeg subprocess error handling — if ffmpeg isn't installed, fail with a clear message, not a Python traceback
- Temp file cleanup on failure — use `atexit` or context manager to avoid orphaned `.ply` files

### Blocks
- All previous phases must be GREEN
- This is the integration phase — most bugs surface here

---

## Phase 6: Adversarial Hardening (2h)

**Goal**: Break the pipeline with hostile inputs, then make it unbreakable.

### RED
Feed adversarial inputs and expect crashes:
- **Black frames**: 30s of solid black video → SLAM should fail gracefully, not produce a garbage cloud
- **Static video**: Camera not moving → SLAM produces degenerate point cloud (all points coplanar)
- **50-point cloud**: Cleanup receives almost-empty cloud → should reject, not crash in SpatialLM
- **Truncated model output**: SpatialLM returns partial text (simulated by truncating layout.txt) → parser should handle gracefully
- **Corrupt MP4**: Truncated file → ffmpeg fails → pipeline reports meaningful error
- **Non-video input**: Feed a `.jpg` as input → fail before SLAM, not during
- Run `behave features/ --tags=@adversarial` — all fail

### GREEN
- All adversarial scenarios handled with specific error types and diagnostic messages
- Minimum point count gate between cleanup and SpatialLM (configurable, default 500)
- SLAM output validation: check point cloud bounding box is physically plausible (> 1m in at least 2 dimensions)
- SpatialLM output validation: at least 1 wall parsed, all coordinates finite
- ffmpeg pre-flight: verify input is a video stream before extracting frames

### REFACTOR
- Error messages are diagnostic, not generic:
  - BAD: `"Pipeline failed at stage 2"`
  - GOOD: `"Point cloud cleanup produced 23 points (minimum 500). Input video may lack sufficient camera motion or visual features."`
- Add `--strict` mode that fails on warnings (for CI)
- Add `--report` flag that generates a JSON summary of each stage's status

### Gate
```bash
behave features/ --tags=@adversarial
```

### Known Risks
- Adversarial test data must be created/curated — budget 30min for generating test fixtures
- Some failure modes are hardware-dependent (OOM on 16GB but not 24GB) — mark these as `@gpu_dependent`

### Blocks
- P5 must be GREEN (need working pipeline to break)

---

## Sprint Summary

| Phase | Time | GPU VRAM | Depends On |
|-------|------|----------|------------|
| P0: Environment | 2h | Validation only | — |
| P1: Smoke Test | 2h | 2-4GB (SpatialLM) | P0 |
| P2: Cleanup | 2h | 0 (CPU) | P0, P1, P3 |
| P3: SLAM | 4h | 8-12GB | P0 |
| P4: Export | 3h | 0 (CPU) | P2 |
| P5: E2E | 2h | 12GB peak (sequential) | P0-P4 |
| P6: Adversarial | 2h | Variable | P5 |

**Total estimate**: 17h

**Critical path**: P0 (2h) → P3 (4h) → P2 (2h) → P4 (3h) → P5 (2h) → P6 (2h) = **15h**

**Parallel work**: P1 can run alongside P3 after P0 completes, saving ~2h on wall clock.

**Best-case wall clock**: ~15h (if P1 runs parallel with P3)
**Worst-case wall clock**: ~22h (if SLAM dependency hell adds 5h to P3)

### Top 3 Risks
1. **MASt3R-SLAM dependency compilation** — budget 2h buffer, have SLAM3R fallback ready
2. **16GB VRAM ceiling** — SLAM + PyTorch overhead may exceed available memory on long videos
3. **SpatialLM output format instability** — parser must be version-aware and fault-tolerant
