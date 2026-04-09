import argparse
import json
import time
import os
import logging
from pathlib import Path
import numpy as np
import subprocess
import csv

try:
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn
    from rich.console import Console
    from rich.table import Table
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

try:
    import torch
except ImportError:
    torch = None

try:
    import open3d as o3d
except ImportError:
    o3d = None

logger = logging.getLogger(__name__)
console = Console() if HAS_RICH else None

def download_testset(data_dir: Path) -> None:
    test_csv = data_dir / "test.csv"
    if not test_csv.exists():
        subprocess.run([
            "huggingface-cli", "download",
            "manycore-research/SpatialLM-Testset",
            "--repo-type", "dataset",
            "--local-dir", str(data_dir)
        ], check=True)

def download_model(model_dir: Path) -> None:
    config_json = model_dir / "config.json"
    if not config_json.exists():
        subprocess.run([
            "huggingface-cli", "download",
            "manycore-research/SpatialLM1.1-Qwen-0.5B",
            "--local-dir", str(model_dir)
        ], check=True)

def rasterize_walls(walls: list[list[float]], grid_size: int = 256) -> np.ndarray:
    def bresenham(x0, y0, x1, y1):
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy

        while True:
            yield x0, y0
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    grid = np.zeros((grid_size, grid_size), dtype=bool)
    for wall in walls:
        start_x, start_y, _, end_x, end_y, _, _, thickness = wall
        x0, y0 = int(start_x * grid_size), int(start_y * grid_size)
        x1, y1 = int(end_x * grid_size), int(end_y * grid_size)
        for x, y in bresenham(x0, y0, x1, y1):
            grid[max(0, min(x, grid_size-1)), max(0, min(y, grid_size-1))] = True
    return grid

def compute_miou(pred_grid: np.ndarray, gt_grid: np.ndarray) -> float:
    intersection = (pred_grid & gt_grid).sum()
    union = (pred_grid | gt_grid).sum()
    if union == 0:
        return 0.0
    return intersection / union

def parse_layout_file(path: Path) -> list[list[float]]:
    walls = []
    with open(path, 'r') as f:
        for line in f:
            if line.startswith("wall"):
                coords = [float(x) for x in line.split()[1:]]
                walls.append(coords)
    return walls

def get_point_cloud_stats(ply_path: Path) -> dict:
    pcd = o3d.io.read_point_cloud(str(ply_path))
    bbox = pcd.get_axis_aligned_bounding_box()
    return {
        "n_points": len(pcd.points),
        "bbox_min": list(bbox.min_bound),
        "bbox_max": list(bbox.max_bound),
        "bbox_size": list(bbox.get_extent())
    }

def run_single_inference(ply_path: Path, model_dir: Path, output_path: Path) -> tuple[float, float, int]:
    if torch is not None:
        torch.cuda.reset_peak_memory_stats()
    start_time = time.time()
    result = subprocess.run([
        "python", "-m", "spatiallm.inference",
        "--model-dir", str(model_dir),
        "--input-ply", str(ply_path),
        "--output-json", str(output_path)
    ], capture_output=True, text=True)
    elapsed_s = time.time() - start_time
    peak_vram_mb = torch.cuda.max_memory_allocated() / (1024 * 1024) if torch is not None else 0.0
    return elapsed_s, peak_vram_mb, result.returncode

def generate_report(results: list[dict], output_dir: Path) -> None:
    report_path = output_dir / "report.md"
    with open(report_path, 'w') as f:
        f.write("# SpatialLM Benchmark Report\n")
        f.write("## Summary Table\n")
        table = Table(show_header=True)
        table.add_column("Scene ID")
        table.add_column("Elapsed Time (s)")
        table.add_column("Peak VRAM (MB)")
        table.add_column("mIoU")
        for result in results:
            table.add_row(
                str(result["scene_id"]),
                f"{result['elapsed_s']:.2f}",
                f"{result['peak_vram_mb']:.2f}",
                f"{result['miou']:.4f}"
            )
        if HAS_RICH:
            console.print(table)
        else:
            f.write(str(table) + "\n")
        f.write("## Per-Scene Results\n")
        for result in results:
            f.write(f"### Scene {result['scene_id']}\n")
            f.write(json.dumps(result, indent=4))
            f.write("\n")

def main():
    parser = argparse.ArgumentParser(description="SpatialLM Benchmark Runner")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--device", default="cuda" if torch is not None else "cpu")
    parser.add_argument("--max-scenes", type=int, default=0)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)

    download_testset(args.data_dir)
    download_model(args.model_dir)

    test_csv = args.data_dir / "test.csv"
    scenes = []
    with open(test_csv, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            scenes.append(row["scene_id"])

    if args.max_scenes > 0:
        scenes = scenes[:args.max_scenes]

    results = []

    progress = Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TimeElapsedColumn()
    ) if HAS_RICH else None

    for scene_id in scenes:
        if HAS_RICH:
            task = progress.add_task(f"Processing {scene_id}", total=1)
            progress.start()

        ply_path = args.data_dir / f"{scene_id}.ply"
        layout_path = args.data_dir / f"{scene_id}_layout.txt"
        output_json = args.output_dir / f"{scene_id}_output.json"

        gt_walls = parse_layout_file(layout_path)
        gt_grid = rasterize_walls(gt_walls)

        elapsed_s, peak_vram_mb, returncode = run_single_inference(ply_path, args.model_dir, output_json)
        if returncode != 0:
            logger.error(f"Inference failed for scene {scene_id}")
            continue

        with open(output_json, 'r') as f:
            pred_walls = json.load(f)["walls"]
        pred_grid = rasterize_walls(pred_walls)

        miou = compute_miou(pred_grid, gt_grid)

        results.append({
            "scene_id": scene_id,
            "elapsed_s": elapsed_s,
            "peak_vram_mb": peak_vram_mb,
            "miou": miou
        })

        if HAS_RICH:
            progress.update(task, advance=1)
            progress.stop()

    output_dir.mkdir(parents=True, exist_ok=True)
    results_json = args.output_dir / "results.json"
    with open(results_json, 'w') as f:
        json.dump(results, f, indent=4)

    generate_report(results, args.output_dir)

if __name__ == "__main__":
    main()