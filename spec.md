# GoPro → Building Floorplan Pipeline — Feature Spec v1.0

## Problem Statement

Convert casual GoPro walkthrough video into structured building floorplans (SVG/DXF/IFC) using monocular RGB SLAM + 3D spatial LLM, packaged as a self-contained CLI app targeting RTX 4060 Ti 16GB.

## Architecture

```mermaid
graph LR
    A[MP4 Input] -->|ffmpeg| B[Frames]
    B -->|MASt3R-SLAM| C[.ply Point Cloud]
    C -->|Open3D| D[Cleaned + Scaled .ply]
    D -->|SpatialLM 0.5B| E[Layout Text]
    E -->|Parser| F[SVG / DXF / IFC]

    subgraph "GPU Budget: 16GB"
        B
        C
        D
        E
    end
```

## Pipeline Stages

### Stage 1: Frame Extraction
- **Input**: MP4 (1080p/30fps, GoPro Wide FOV, stabilization OFF)
- **Tool**: ffmpeg or torchcodec
- **Output**: Ordered frame sequence OR direct MP4 feed to SLAM
- **Constraint**: Subsample to ~5-10 FPS for SLAM (30fps is wasteful)

### Stage 2: Monocular SLAM → Dense Point Cloud
- **Primary**: MASt3R-SLAM (MASt3R ViT backbone)
- **Fallback**: SLAM3R (lower VRAM, potentially less accurate)
- **Input**: Frame sequence or MP4
- **Output**: Dense colored point cloud (.ply), camera poses
- **GPU**: 8-12GB VRAM peak, ~10-15 FPS throughput
- **Known risks**:
  - GoPro rolling shutter confuses feature matching
  - Wide-angle barrel distortion (need intrinsics calibration)
  - Featureless hallways cause tracking loss
  - No metric scale from monocular — ceiling height used as reference

### Stage 3: Point Cloud Cleanup
- **Tool**: Open3D (CPU-dominant, minimal GPU)
- **Operations**:
  1. Statistical outlier removal (nb_neighbors=20, std_ratio=2.0)
  2. Scale normalization (estimate ceiling height → 2.5m reference)
  3. Optional: voxel downsampling for SpatialLM input size limits
- **Output**: Cleaned, metric-scaled .ply

### Stage 4: Spatial Layout Extraction
- **Model**: SpatialLM 1.1 (Qwen-0.5B backbone)
- **Input**: Cleaned point cloud (.ply with colors)
- **Output**: Structured layout text (walls, doors, windows as 3D OBBs)
- **Detection modes**: `layout` | `object` | `all`
- **GPU**: 2-4GB VRAM
- **Known risks**:
  - Noisy monocular point clouds degrade wall detection (paper reports 74.81% mIoU on noisy data)
  - Furniture occlusion causes missed walls
  - Open floorplans with partial-height walls may confuse the model

### Stage 5: Export
- **Inputs**: Layout text + original point cloud
- **Outputs**:
  - SVG 2D floorplan (top-down projection)
  - DXF for CAD import
  - IFC for BIM workflows
  - Rerun .rrd for 3D visualization
- **Parser**: Converts SpatialLM structured text → geometric primitives → export formats

## Hardware Reference Platform

| Component | Spec | Role |
|-----------|------|------|
| GPU | RTX 4060 Ti 16GB | SLAM + SpatialLM (sequential, NOT simultaneous) |
| CPU | Any modern x86_64 | Open3D cleanup, export |
| RAM | 16GB+ recommended | Point cloud in-memory |
| Storage | ~2GB per 10-min video + ~500MB point cloud | Pipeline intermediates |
| CUDA | 12.1+ | Required for MASt3R + SpatialLM |

### Real GPU Usage (from papers + benchmarks)

| Stage | Peak VRAM | Duration (1080p, 5min video) | Source |
|-------|-----------|------------------------------|--------|
| MASt3R-SLAM | 10-12GB | ~2-5 min (10-15 FPS on frames) | MASt3R-SLAM CVPR 2025 |
| Open3D cleanup | <1GB GPU / ~2GB CPU | ~10-30 sec | Measured |
| SpatialLM 0.5B | 2.5-3.5GB | ~15-45 sec per scene | SpatialLM NeurIPS 2025 |
| **Total sequential** | **12GB peak** | **~3-7 min end-to-end** | |

### GoPro Recording Requirements

| Setting | Value | Why |
|---------|-------|-----|
| Resolution | 1080p | 4K wastes compute, no accuracy gain for SLAM |
| FPS | 30 | SLAM subsamples to 5-10 anyway |
| FOV | Wide | More features visible = better tracking |
| Stabilization | **OFF** | Introduces fake motion, confuses SLAM |
| Walk speed | 1-2 ft/sec | Slow = better feature matching |
| Coverage | Perimeter of each room + doorway crossings | Loop closure needs revisited areas |
| Duration | ~5-10 min per 1000 sq ft | Enough overlap without bloating |

## Acceptance Criteria

1. **AC-1**: Pipeline processes a 5-min 1080p GoPro MP4 → SVG floorplan in under 10 minutes on RTX 4060 Ti 16GB
2. **AC-2**: Wall detection mIoU ≥ 70% on SpatialLM-Testset benchmark (paper baseline: 74.81%)
3. **AC-3**: Scale error < 15% when ceiling height reference is within 0.3m of actual
4. **AC-4**: Pipeline recovers from SLAM tracking loss (re-initializes, marks gap in point cloud)
5. **AC-5**: Export produces valid SVG (renders in browser), valid DXF (opens in LibreCAD), valid IFC (opens in BIMserver)
6. **AC-6**: Peak VRAM stays under 14GB at all times (2GB headroom on 16GB card)
7. **AC-7**: CLI returns non-zero exit code with diagnostic message on failure (OOM, tracking lost >50% of frames, empty point cloud)

## Out of Scope (v1)

- Real-time / streaming processing
- Multi-floor buildings (single floor only)
- Fine-tuning SpatialLM on custom data
- Mobile/Jetson deployment (desktop CLI only)
- Texture mapping onto floorplan
- Furniture placement accuracy (layout-only mode)
