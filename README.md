# FloorScan

> **Status:** Prototype. Needs a CUDA GPU.
>
> **Family:** Research

GoPro walkthrough → architectural floorplan in minutes.

Record a video walkthrough of any building. FloorScan runs SLAM to build a 3D point cloud, cleans and scales it, feeds it through SpatialLM for wall/door/window detection, and exports to SVG, DXF, or IFC.

## Quick Start

```bash
git clone <repo-url> && cd floorplan-pipeline
pip install -e ".[dev]"
pip install spconv-cu120 timm flash-attn --no-build-isolation
make download-model
make download-testdata
```

Then run on a test scene:

```bash
cd vendor/SpatialLM
PYTHONPATH=. python inference.py \
  -p ../../data/SpatialLM-Testset/pcd/scene0000_00.ply \
  -o /tmp/layout.txt \
  -m models/SpatialLM1.1-Qwen-0.5B \
  -d arch
cat /tmp/layout.txt
```

See [HOW-TO-USE.md](HOW-TO-USE.md) for the full guide (recording tips, SLAM setup, stage-by-stage usage).

## Architecture

```mermaid
graph LR
    A[GoPro MP4] --> B[MASt3R-SLAM]
    B --> C[Raw Point Cloud .ply]
    C --> D[Cleanup + Scale]
    D --> E[SpatialLM 0.5B]
    E --> F[Layout Text]
    F --> G1[SVG]
    F --> G2[DXF]
    F --> G3[IFC]
```

| Stage | What it does |
|-------|-------------|
| SLAM | MASt3R or SLAM3R reconstructs 3D point cloud from video frames |
| Cleanup | Statistical outlier removal, ceiling-height scaling via Open3D |
| SpatialLM | 0.5B-parameter LLM detects walls, doors, windows from point cloud |
| Export | Generates architectural drawings in SVG, DXF (AutoCAD), IFC (BIM) |

## Benchmark Results (RTX 4060 Ti, 16 GB VRAM)

| Metric | Value |
|--------|-------|
| Model load | 4.8 s (one-time) |
| Inference | 4-9 s per scene |
| Peak VRAM (small scene, 33K pts) | 2.12 GB |
| Peak VRAM (medium scene, 88K pts) | 3.08 GB |
| Wall detection accuracy | 100% on tested scenes (10/10 walls) |
| Door detection accuracy | 50-100% depending on scene complexity |

Full benchmark data: [benchmarks/real_benchmark_results.json](benchmarks/real_benchmark_results.json)

## Requirements

- Python 3.10+
- NVIDIA GPU with 8+ GB VRAM
- CUDA 12.x drivers (`nvidia-smi` must work)
- 5 GB disk for models and test data

## Project Structure

```
src/floorplan_pipeline/
    __init__.py          Package root
    models.py            Pydantic domain models (Wall, Door, Window, FloorplanLayout)
    stages.py            Pipeline stages (SLAM, cleanup, SpatialLM, export)
    cli.py               Click CLI with rich progress output
features/
    *.feature            BDD specs (pipeline, SLAM, cleanup, export)
    environment.py       Behave test harness setup/teardown
benchmarks/
    run_benchmarks.py    Automated benchmark runner
    real_benchmark_results.json  Measured numbers from RTX 4060 Ti
vendor/SpatialLM/        Vendored SpatialLM (inference engine)
data/SpatialLM-Testset/  Test point clouds (downloaded via make)
```

## Documentation

- [HOW-TO-USE.md](HOW-TO-USE.md) -- Detailed usage guide, recording tips, troubleshooting
- [BUSINESS.md](BUSINESS.md) -- Business case and market analysis
- [EVIDENCE.md](EVIDENCE.md) -- Benchmark methodology and accuracy analysis

## License

FloorScan pipeline code is proprietary. SpatialLM (vendored in `vendor/SpatialLM/`) is licensed under [CC-BY-NC-4.0](https://creativecommons.org/licenses/by-nc/4.0/) -- non-commercial use only. Commercial deployment requires a separate license from the SpatialLM authors.
