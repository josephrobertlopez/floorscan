# FloorScan: How to Use

## Prerequisites

- NVIDIA GPU with 8+ GB VRAM (tested on RTX 4060 Ti 16GB)
- Python 3.10-3.12
- CUDA 12.x drivers installed (`nvidia-smi` should work)
- GoPro camera (Hero 11/12/13) or any 1080p camera
- 5GB free disk space for models + test data

## Quick Start (5 minutes, no GoPro needed)

1. Clone the repo:
   ```bash
   git clone <repo-url>
   cd floorplan-pipeline
   ```

2. Install:
   ```bash
   pip install -e ".[dev]"
   ```

3. Install GPU deps:
   ```bash
   pip install spconv-cu120 timm flash-attn --no-build-isolation
   ```
   - Note: flash-attn may need CUDA toolkit (`conda install -c nvidia cuda-toolkit`)
   - If flash-attn fails, the pipeline still works on smaller scenes (<100K points)

4. Download test data:
   ```bash
   make download-testdata
   ```

5. Download model:
   ```bash
   make download-model
   ```

6. Run on a test scene:
   ```bash
   cd vendor/SpatialLM
   PYTHONPATH=. python inference.py \
     -p ../../data/SpatialLM-Testset/pcd/scene0000_00.ply \
     -o /tmp/layout.txt \
     -m models/SpatialLM1.1-Qwen-0.5B \
     -d arch
   ```

7. View result:
   ```bash
   cat /tmp/layout.txt
   ```
   You should see wall/door/window definitions.

## Record Your Own Building

- Camera: 1080p, 30fps, Wide FOV, stabilization OFF
- Walk slowly (1-2 ft/sec), covering room perimeters
- Revisit corners and doorways for loop closure
- 5-10 minutes per 1000 sq ft
- Good lighting, avoid featureless white walls

## Full Pipeline (GoPro Video to Floorplan)

1. Record walkthrough (see recording tips above)

2. Run SLAM:
   Requires MASt3R-SLAM installed separately -- see INSTALL-SLAM.md

3. Clean point cloud:
   ```bash
   floorplan cleanup --input output.ply --ceiling-height 2.5
   ```

4. Run layout detection:
   ```bash
   floorplan layout --input cleaned_scaled.ply
   ```

5. Export:
   ```bash
   floorplan export --input layout.txt --format svg,dxf
   ```

## Run Benchmarks

```bash
python benchmarks/run_benchmarks.py --max-scenes 10
```

## Troubleshooting

- **flash-attn won't build** -- Set `CUDA_HOME`, install cuda-toolkit, or downgrade to PyTorch 2.4
- **CUDA OOM** -- Reduce point cloud size with voxel downsampling, or use smaller scenes
- **SpatialLM garbage output** -- Check point cloud is colored (RGB required) and scaled to meters
- **SLAM tracking lost** -- Record slower, ensure features visible, avoid long featureless corridors
