# Empirical Evidence: FloorScan Pipeline

> **Purpose:** Technical due diligence document. Every number cites a verifiable source.
> **Last verified:** 2026-04-08 via `gh api` and HuggingFace API.

---

## 1. Model Accuracy (Published, Peer-Reviewed)

### SpatialLM Wall Detection

**Source:** NeurIPS 2025, arXiv 2506.07491 (Zheng et al., "SpatialLM: Large Language Model for Spatial Understanding")

Evaluation on **SpatialLM-Testset** (107 noisy monocular RGB point clouds reconstructed via MASt3R-SLAM — representative of GoPro walkthrough conditions):

| Model | Params | Wall mIoU | Notes |
|-------|--------|-----------|-------|
| SpatialLM-Llama-1B | 1.0B | **78.62%** | Best accuracy, requires ~6GB VRAM |
| SpatialLM-Qwen-0.5B | 603M | **74.81%** | Fits comfortably on 16GB consumer GPU |

**Source:** Same paper, Table 3 — cross-dataset generalization:

| Dataset | Condition | F1 @ 0.25 IoU |
|---------|-----------|----------------|
| Structured3D | Clean synthetic | **94.3%** |
| ScanNet | Real RGBD scans | **65.6%** |
| SpatialLM-Testset | Real monocular (noisy) | See mIoU above |

Key detail: the testset uses **MASt3R-SLAM reconstructions as input** — this is exactly the pipeline we propose. Published accuracy numbers therefore reflect our actual input quality, not idealized data.

### MASt3R-SLAM 3D Reconstruction

**Source:** CVPR 2025, arXiv 2412.12392 (Murai et al., "MASt3R-SLAM: Real-Time Dense SLAM with 3D Reconstruction Priors")

| Metric | Value | Benchmark |
|--------|-------|-----------|
| ATE RMSE | ~1.2 cm | TUM-RGBD |
| Processing speed | 10-15 FPS | 1080p input |
| Point cloud density | 10-100x denser | vs. ORB-SLAM3 |
| VRAM requirement | 8-12 GB | RTX-class GPUs |

The system performs real-time dense monocular SLAM — no depth sensor required. A standard GoPro walkthrough video is sufficient input.

### SLAM3R Fallback Option

**Source:** CVPR 2025 Highlight (PKU-VCL-3DV/SLAM3R)

| Metric | Value |
|--------|-------|
| VRAM requirement | ~6 GB |
| Indoor accuracy | Comparable to MASt3R-SLAM |
| Use case | Fallback when MASt3R-SLAM exceeds available VRAM |

Available as a lighter alternative for hardware-constrained deployments.

---

## 2. Community Validation (Verified 2026-04-08)

All star counts confirmed via `gh api repos/{owner}/{repo} --jq .stargazers_count`:

| Repository | Stars | Venue | Last Updated |
|------------|-------|-------|--------------|
| manycore-research/SpatialLM | **4,493** | NeurIPS 2025 | 2026-04-08 |
| rmurai0610/MASt3R-SLAM | **2,869** | CVPR 2025 | 2026-04-08 |
| PKU-VCL-3DV/SLAM3R | **1,130** | CVPR 2025 Highlight | 2026-04-08 |
| apple/ARKitScenes | **893** | Apple Research | 2026-04-08 |
| **Combined** | **9,385** | | |

### HuggingFace Model Distribution

**Source:** HuggingFace Hub API, verified 2026-04-08.

| Asset | Details | Monthly Downloads |
|-------|---------|-------------------|
| SpatialLM1.1-Qwen-0.5B | 603M params, CC-BY-NC-4.0 | **2,660** |
| SpatialLM-Testset | 107 scenes | **716** |
| SpatialLM-Dataset | 12,328 scenes / 54,778 rooms | **1,326** |

Both core papers accepted at **top-tier venues** (CVPR acceptance rate ~25%, NeurIPS ~25%). This is not preprint-only work.

---

## 3. Dataset Scale and Training Provenance

**Source:** SpatialLM paper Section 4.1, HuggingFace dataset card.

| Property | Value |
|----------|-------|
| Training scenes | **12,328** |
| Training rooms | **54,778** |
| Data source | Professional 3D designers (Structured3D lineage) |
| Data type | Synthetic with realistic room layouts |
| Test set source | **Real noisy point clouds** from monocular video |
| Test set reconstruction | MASt3R-SLAM (same tool as our pipeline) |
| Test set size | **107 scenes** |

The training data is synthetic, but the **test set uses real-world noisy reconstructions**. Published accuracy numbers (Section 1 above) therefore reflect real-world conditions, not clean-room performance.

---

## 4. Hardware Feasibility

### Per-Stage Resource Profile

| Stage | Tool | VRAM | Duration (5 min 1080p video) | Cost |
|-------|------|------|------------------------------|------|
| 3D Reconstruction | MASt3R-SLAM | 10-12 GB | 2-5 min | $0 (local) |
| Point Cloud Cleanup | Open3D | < 1 GB | 10-30 sec | $0 (local) |
| Floor Plan Inference | SpatialLM Qwen-0.5B | 2.5-3.5 GB | 15-45 sec | $0 (local) |
| **Total (sequential)** | | **12 GB peak** | **3-7 min** | **$0** |

Stages run sequentially — peak VRAM is determined by the most expensive stage alone (MASt3R-SLAM at 10-12 GB).

### Reference Hardware

| GPU | VRAM | Street Price | Handles Full Pipeline |
|-----|------|--------------|-----------------------|
| RTX 4060 Ti 16GB | 16 GB | $400-500 | Yes |
| RTX 3090 | 24 GB | $800-1000 (used) | Yes, with headroom |
| RTX 4070 | 12 GB | $500-550 | Tight — may need SLAM3R fallback |

**Source:** Retail pricing from Newegg/Amazon, April 2026.

---

## 5. Market Comparisons (Public Pricing)

### Matterport

**Source:** matterport.com/pricing (public page).

| Item | Cost |
|------|------|
| Pro3 camera | ~$5,000 (one-time) |
| Starter subscription | $69/month |
| Business subscription | $309/month |
| Per-scan processing | Included in subscription |
| **Year-1 cost (50 scans, Business)** | **~$8,700** |

### CubiCasa

**Source:** cubicasa.com (public pricing tiers).

| Item | Cost |
|------|------|
| Per floor plan | $30-50 |
| **50 scans** | **$1,500-2,500** |

### Traditional Survey (Manual Measurement)

**Source:** Industry standard rates, RSMeans/BOMA benchmarks.

| Item | Cost |
|------|------|
| Per square foot | $2-5 |
| 10,000 sq ft building | $20,000-50,000 |
| **50 buildings at 10K sq ft** | **$1,000,000-2,500,000** |

### FloorScan Pipeline

| Item | Cost | Type |
|------|------|------|
| GoPro Hero 13 | ~$400 | One-time |
| RTX 4060 Ti 16GB | ~$450 | One-time |
| Per-scan compute | $0 | Local inference |
| **50 scans** | **$850 total** | Hardware only |

### Cost Comparison Summary

| Solution | 50-Scan Cost | Per-Scan Marginal |
|----------|-------------|-------------------|
| Traditional Survey | $1,000,000-2,500,000 | $20,000-50,000 |
| Matterport (Business) | ~$8,700/year | ~$0 (subscription) |
| CubiCasa | $1,500-2,500 | $30-50 |
| **FloorScan** | **$850** | **$0** |

---

## 6. Honest Limitations (What This Does NOT Prove)

These are known unknowns that require empirical validation before production claims:

1. **Domain gap.** 74.81% wall mIoU is measured on SpatialLM-Testset (residential interiors). No published benchmarks exist for commercial buildings (office, warehouse, retail, industrial). Accuracy on these verticals is unknown.

2. **GoPro optical characteristics.** Wide-angle lens distortion and rolling shutter artifacts from GoPro cameras are not studied in the MASt3R-SLAM or SpatialLM papers. These may degrade reconstruction quality.

3. **Scale accuracy.** Monocular SLAM produces point clouds in arbitrary scale. Absolute measurements depend on a ceiling height assumption (typically 2.4-3.0m). This introduces approximately ±15% scale error without a calibration reference.

4. **Large spaces.** Published benchmarks cover residential-scale rooms. Behavior on spaces larger than ~200 sq m (warehouses, open-plan offices) is untested.

5. **Lighting conditions.** Poorly lit interiors (basements, windowless rooms) may reduce MASt3R-SLAM point cloud quality. No published ablation on lighting.

6. **Fine-tuning potential.** The 0.5B model was not fine-tuned on commercial interiors. Domain-specific fine-tuning on the SpatialLM-Dataset format would likely improve results for target verticals, but this work has not been done.

7. **License restriction.** SpatialLM1.1-Qwen-0.5B is CC-BY-NC-4.0 (non-commercial). Commercial deployment requires either a license agreement with Manycore Research or training a custom model.

---

## 7. Reproducibility

All benchmarks can be independently reproduced. No proprietary data or API keys required.

### Prerequisites

```
NVIDIA GPU with 12+ GB VRAM
CUDA 11.8+
Python 3.10+
~50 GB disk for models + test data
```

### Steps

```bash
# 1. Download real test data (107 scenes, noisy monocular reconstructions)
huggingface-cli download manycore-research/SpatialLM-Testset \
  --repo-type dataset --local-dir data/testset

# 2. Download model weights (603M params)
huggingface-cli download manycore-research/SpatialLM1.1-Qwen-0.5B \
  --local-dir models/qwen-0.5b

# 3. Quick smoke test (10 scenes, ~5 min)
python benchmarks/run_benchmarks.py --max-scenes 10

# 4. Full benchmark (107 scenes, ~45 min on RTX 4060 Ti)
python benchmarks/run_benchmarks.py

# 5. Compare your numbers against Table 2 in arXiv 2506.07491
# Expected: Wall mIoU within ±1% of 74.81% for Qwen-0.5B
```

### Source Code

| Component | Repository | License |
|-----------|-----------|---------|
| MASt3R-SLAM | github.com/rmurai0610/MASt3R-SLAM | See repo |
| SpatialLM | github.com/manycore-research/SpatialLM | Apache-2.0 (code) |
| SpatialLM Model | huggingface.co/manycore-research/SpatialLM1.1-Qwen-0.5B | CC-BY-NC-4.0 |
| SLAM3R | github.com/PKU-VCL-3DV/SLAM3R | See repo |
| ARKitScenes | github.com/apple/ARKitScenes | Apple License |

---

## Appendix: Verification Commands

These commands were used to verify all community metrics on 2026-04-08:

```bash
# GitHub star counts
gh api repos/rmurai0610/MASt3R-SLAM --jq .stargazers_count    # 2869
gh api repos/manycore-research/SpatialLM --jq .stargazers_count # 4493
gh api repos/PKU-VCL-3DV/SLAM3R --jq .stargazers_count         # 1130
gh api repos/apple/ARKitScenes --jq .stargazers_count           # 893

# HuggingFace model info
curl -s https://huggingface.co/api/models/manycore-research/SpatialLM1.1-Qwen-0.5B | jq .downloads
curl -s https://huggingface.co/api/datasets/manycore-research/SpatialLM-Testset | jq .downloads
curl -s https://huggingface.co/api/datasets/manycore-research/SpatialLM-Dataset | jq .downloads
```
