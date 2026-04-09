# Sample Data Manifest: GoPro to Building Floorplan Pipeline

All URLs verified as of 2026-04-08. Every command below is copy-pasteable.

---

## Instant Test Data (no training, just inference)

### SpatialLM-Testset

107 pre-made point clouds reconstructed from RGB video via MASt3R-SLAM, with ground-truth layout annotations.

**Repository:** [huggingface.co/datasets/manycore-research/SpatialLM-Testset](https://huggingface.co/datasets/manycore-research/SpatialLM-Testset)
**License:** CC-BY-NC-4.0

```bash
huggingface-cli download manycore-research/SpatialLM-Testset \
  --repo-type dataset \
  --local-dir ./data/SpatialLM-Testset
```

**What's inside:**

| Path | Contents |
|------|----------|
| `test.csv` | Index of all 107 scenes with metadata |
| `pcd/` | 107 `.ply` point cloud files (e.g. `scene0000_00.ply`) |
| `layout/` | 107 `.txt` ground-truth layout annotations |
| `benchmark_categories.tsv` | Scene category labels for evaluation |
| `figures/` | 4 sample visualization images |

---

## GoPro Sample Videos (indoor walkthrough substitutes)

### ARKitScenes (RGB video sequences)

5,047 indoor captures with RGB video, depth, camera poses, and 3D annotations. Best proxy for GoPro walkthrough footage.

**Repository:** [github.com/apple/ARKitScenes](https://github.com/apple/ARKitScenes)
**License:** Apple proprietary (research use)

```bash
git clone https://github.com/apple/ARKitScenes.git
cd ARKitScenes

# Download a single scene (RGB + depth + poses)
python download_data.py raw --video_id 47333462 --download_dir ./data

# Download the 3dod subset (smaller, good for testing)
python download_data.py 3dod --split Training --download_dir ./data
```

Each capture includes wide-angle RGB frames at 1920x1440 -- close to GoPro field-of-view.

### ScanNet (RGBD sequences)

1,513 indoor scenes with RGB-D video, camera poses, surface reconstructions, and semantic labels.

**Repository:** [scannet.org](http://www.scan-net.org/)

> **Requires agreement form.** You must fill out the ScanNet Terms of Use at [kaldir.vc.in.tum.de/scannet/ScanNet_TOS.pdf](http://kaldir.vc.in.tum.de/scannet/ScanNet_TOS.pdf) and email it to scannet@googlegroups.com. Access is typically granted within 1-2 business days.

Once approved:

```bash
# You'll receive a download script link via email
python download-scannet.py -o ./data/scannet --type .sens  # raw RGB-D streams
python download-scannet.py -o ./data/scannet --type _vh_clean_2.ply  # meshes
```

### Structured3D (synthetic but high-quality)

3,500 synthetic houses with photorealistic panoramic RGB, depth, and full layout annotations. Good for controlled testing.

**Repository:** [structured3d-dataset.org](https://structured3d-dataset.org/)

> **Requires agreement form.** Register at the website and agree to terms. Download links provided after approval.

---

## Model Checkpoints

### MASt3R-SLAM (video to point cloud)

Dense 3D reconstruction from monocular RGB video.

```bash
git clone --recursive https://github.com/rmurai0610/MASt3R-SLAM.git
cd MASt3R-SLAM
bash scripts/download_checkpoints.sh
```

This downloads the MASt3R pretrained weights needed for the SLAM pipeline.

### SpatialLM 0.5B (point cloud to floorplan)

603M parameter model fine-tuned from Qwen2.5-0.5B-Instruct. Lighter, faster inference.

```bash
huggingface-cli download manycore-research/SpatialLM1.1-Qwen-0.5B \
  --local-dir ./models/SpatialLM-0.5B
```

### SpatialLM 1B (optional, higher quality)

Based on Meta-Llama-3.2-1B-Instruct. Better accuracy, ~2x slower.

```bash
huggingface-cli download manycore-research/SpatialLM1.1-Llama-1B \
  --local-dir ./models/SpatialLM-1B
```

> **Note:** The Llama-based model inherits the Llama 3.2 license. The Qwen-based model uses CC-BY-NC-4.0.

---

## Training Datasets (for fine-tuning later)

### SpatialLM Dataset

12,328 synthetic indoor scenes (54,778 rooms) created by professional 3D designers. Point clouds + layout annotations.

```bash
huggingface-cli download manycore-research/SpatialLM-Dataset \
  --repo-type dataset \
  --local-dir ./data/SpatialLM-Dataset
```

**Size warning:** 109 zip chunks for point clouds + 109 zip chunks for layouts. Total download is substantial.

**Splits provided:**
- `spatiallm_train.json`
- `spatiallm_val.json`
- `spatiallm_test.json`
- `split.csv`

### Structured3D

3,500 houses with panoramic RGB, depth, semantic/instance segmentation, and complete layout annotations (walls, doors, windows with exact coordinates).

> **Requires agreement** at [structured3d-dataset.org](https://structured3d-dataset.org/)

### ScanNet

1,513 real-world indoor scenes. RGB-D video + reconstructed meshes + semantic labels.

> **Requires agreement** -- see ScanNet section above.

### ARKitScenes

5,047 real-world indoor captures. RGB + LiDAR depth + 3D object annotations.

```bash
cd ARKitScenes
python download_data.py raw --split Training --download_dir ./data
python download_data.py raw --split Validation --download_dir ./data
```

---

## Quick Validation Script

```bash
#!/usr/bin/env bash
set -euo pipefail

echo "=== Step 1: Download SpatialLM-Testset ==="
huggingface-cli download manycore-research/SpatialLM-Testset \
  --repo-type dataset \
  --local-dir ./data/SpatialLM-Testset

echo "=== Step 2: Download SpatialLM 0.5B model ==="
huggingface-cli download manycore-research/SpatialLM1.1-Qwen-0.5B \
  --local-dir ./models/SpatialLM-0.5B

echo "=== Step 3: Verify test data exists ==="
FIRST_SCENE=$(head -2 ./data/SpatialLM-Testset/test.csv | tail -1 | cut -d',' -f1)
if [ ! -f "./data/SpatialLM-Testset/pcd/${FIRST_SCENE}.ply" ]; then
  echo "FAIL: Could not find first test scene point cloud"
  exit 1
fi
echo "Found test scene: ${FIRST_SCENE}"

echo "=== Step 4: Run inference on first test scene ==="
# Requires SpatialLM repo cloned and dependencies installed
# git clone https://github.com/manycore-research/SpatialLM.git
# cd SpatialLM && pip install -e .

python -c "
from spatiallm import SpatialLMPipeline

pipe = SpatialLMPipeline(
    model_path='./models/SpatialLM-0.5B',
    device='cuda'
)

result = pipe.generate(
    point_cloud_path='./data/SpatialLM-Testset/pcd/${FIRST_SCENE}.ply'
)

if result and len(result) > 0:
    print('SUCCESS: Inference produced layout output')
    print(f'Output length: {len(result)} characters')
else:
    print('FAIL: Empty inference result')
    exit(1)
"

echo "=== VALIDATION COMPLETE ==="
```

> **Prerequisites for the validation script:**
> - `pip install huggingface_hub` (for `huggingface-cli`)
> - `pip install spatiallm` or clone [github.com/manycore-research/SpatialLM](https://github.com/manycore-research/SpatialLM)
> - CUDA GPU recommended (CPU inference is very slow)
> - ~2GB disk for the 0.5B model, ~1GB for the testset
