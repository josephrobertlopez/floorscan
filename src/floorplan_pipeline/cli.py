"""CLI entry point for floorplan pipeline."""
import time
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn
from rich.panel import Panel
from rich.syntax import Syntax
import yaml

from floorplan_pipeline.models import (
    PipelineConfig,
    DetectType,
    PipelineResult,
)

console = Console()


def get_vram_usage_mb() -> float:
    """Get current GPU VRAM usage in MB."""
    try:
        import pynvml
        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        mem_info = pynvml.nvmlDeviceGetMemoryInfo(handle)
        return mem_info.used / (1024 * 1024)  # Convert to MB
    except Exception:
        return 0.0


def log_vram(stage: str, label: str = "current") -> float:
    """Log VRAM usage and return the value."""
    vram_mb = get_vram_usage_mb()
    if vram_mb > 0:
        vram_gb = vram_mb / 1024
        console.print(f"[cyan]{stage}[/cyan] - VRAM {label}: {vram_gb:.2f} GB")
    return vram_mb


@click.group()
@click.version_option()
def floorplan():
    """Floorplan pipeline: video → point cloud → layout extraction."""
    pass


@floorplan.command()
@click.option(
    "--input",
    type=click.Path(exists=True, path_type=Path),
    required=True,
    help="Input MP4 video file path",
)
@click.option(
    "--output-dir",
    type=click.Path(path_type=Path),
    default="output",
    help="Output directory (default: output)",
)
@click.option(
    "--detect-type",
    type=click.Choice(["layout", "object", "all"], case_sensitive=False),
    default="layout",
    help="Detection type (default: layout)",
)
@click.option(
    "--ceiling-height",
    type=float,
    default=2.5,
    help="Reference ceiling height in meters (default: 2.5)",
)
@click.option(
    "--slam-backend",
    type=click.Choice(["mast3r", "slam3r"], case_sensitive=False),
    default="mast3r",
    help="SLAM backend to use (default: mast3r)",
)
@click.option(
    "--intrinsics",
    type=click.Path(exists=True, path_type=Path),
    default=None,
    help="Optional YAML file with camera intrinsics",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Validate inputs and print plan without executing",
)
def run(
    input: Path,
    output_dir: Path,
    detect_type: str,
    ceiling_height: float,
    slam_backend: str,
    intrinsics: Optional[Path],
    dry_run: bool,
):
    """Run the full floorplan pipeline: SLAM → cleanup → SpatialLM → export."""
    try:
        start_time = time.time()

        # Validate input
        if not input.exists() or not input.is_file():
            console.print(
                f"[red]Error:[/red] Input file not found: {input}",
                style="bold red",
            )
            raise SystemExit(2)

        if input.suffix.lower() != ".mp4":
            console.print(
                f"[red]Error:[/red] Input must be MP4 file, got: {input.suffix}",
                style="bold red",
            )
            raise SystemExit(2)

        if not 0.5 <= ceiling_height <= 10.0:
            console.print(
                f"[red]Error:[/red] Ceiling height must be 0.5-10.0m, got: {ceiling_height}",
                style="bold red",
            )
            raise SystemExit(2)

        if intrinsics and not intrinsics.exists():
            console.print(
                f"[red]Error:[/red] Intrinsics file not found: {intrinsics}",
                style="bold red",
            )
            raise SystemExit(2)

        # Build config
        config = PipelineConfig(
            input_video=input,
            output_dir=output_dir,
            detect_type=DetectType(detect_type.lower()),
            reference_ceiling_height=ceiling_height,
            slam_backend=slam_backend.lower(),
            gopro_intrinsics=intrinsics,
        )

        # Print plan
        plan_text = f"""
Input:           {config.input_video}
Output Dir:      {config.output_dir}
Detect Type:     {config.detect_type.value}
Ceiling Height:  {config.reference_ceiling_height} m
SLAM Backend:    {config.slam_backend}
Intrinsics:      {config.gopro_intrinsics or "default"}
        """.strip()

        console.print(Panel(plan_text, title="[bold cyan]Pipeline Plan[/bold cyan]"))

        if dry_run:
            console.print("[green]✓[/green] Dry-run validation passed")
            raise SystemExit(0)

        # Ensure output directory exists
        config.output_dir.mkdir(parents=True, exist_ok=True)

        # Import stage modules dynamically
        try:
            from floorplan_pipeline import stages
        except ImportError:
            console.print(
                "[red]Error:[/red] stages module not found. Cannot run pipeline.",
                style="bold red",
            )
            raise SystemExit(1)

        peak_vram_mb = 0.0

        # Stage 1: SLAM
        console.print("\n[bold cyan]Stage 1:[/bold cyan] Running SLAM...")
        log_vram("SLAM", "before")
        vram_before = get_vram_usage_mb()

        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            ) as progress:
                progress.add_task("Running SLAM...", total=None)
                slam_result = stages.run_slam(config)
        except Exception as e:
            console.print(f"[red]SLAM failed:[/red] {e}", style="bold red")
            raise SystemExit(1)

        vram_after = get_vram_usage_mb()
        peak_vram_mb = max(peak_vram_mb, vram_after)
        log_vram("SLAM", "after")
        console.print(f"[green]✓[/green] SLAM complete")

        # Stage 2: Cleanup
        console.print("\n[bold cyan]Stage 2:[/bold cyan] Cleaning point cloud...")
        log_vram("Cleanup", "before")

        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            ) as progress:
                progress.add_task("Cleaning point cloud...", total=None)
                cleanup_result = stages.run_cleanup(config, slam_result)
        except Exception as e:
            console.print(f"[red]Cleanup failed:[/red] {e}", style="bold red")
            raise SystemExit(1)

        vram_after = get_vram_usage_mb()
        peak_vram_mb = max(peak_vram_mb, vram_after)
        log_vram("Cleanup", "after")
        console.print(f"[green]✓[/green] Cleanup complete")

        # Stage 3: SpatialLM
        console.print("\n[bold cyan]Stage 3:[/bold cyan] Running SpatialLM...")
        log_vram("SpatialLM", "before")

        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            ) as progress:
                progress.add_task("Running SpatialLM...", total=None)
                layout_result = stages.run_spatiallm(config, cleanup_result)
        except Exception as e:
            console.print(f"[red]SpatialLM failed:[/red] {e}", style="bold red")
            raise SystemExit(1)

        vram_after = get_vram_usage_mb()
        peak_vram_mb = max(peak_vram_mb, vram_after)
        log_vram("SpatialLM", "after")
        console.print(f"[green]✓[/green] SpatialLM complete")

        # Stage 4: Export
        console.print("\n[bold cyan]Stage 4:[/bold cyan] Exporting results...")
        log_vram("Export", "before")

        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            ) as progress:
                progress.add_task("Exporting results...", total=None)
                final_result = stages.run_export(config, layout_result)
        except Exception as e:
            console.print(f"[red]Export failed:[/red] {e}", style="bold red")
            raise SystemExit(1)

        vram_after = get_vram_usage_mb()
        peak_vram_mb = max(peak_vram_mb, vram_after)
        log_vram("Export", "after")
        console.print(f"[green]✓[/green] Export complete")

        # Final result
        elapsed = time.time() - start_time
        final_result.peak_vram_mb = peak_vram_mb
        final_result.total_seconds = elapsed

        summary_text = f"""
Point Cloud:     {final_result.point_cloud_path}
Cleaned Cloud:   {final_result.cleaned_cloud_path}
Layout Text:     {final_result.layout_text_path}
SVG Export:      {final_result.svg_path or "—"}
DXF Export:      {final_result.dxf_path or "—"}
IFC Export:      {final_result.ifc_path or "—"}

Peak VRAM:       {peak_vram_mb / 1024:.2f} GB
Elapsed Time:    {elapsed:.1f} seconds
Walls:           {final_result.wall_count}
Doors:           {final_result.door_count}
Windows:         {final_result.window_count}
SLAM Frames:     {final_result.slam_frames_processed} processed, {final_result.slam_frames_lost} lost
        """.strip()

        console.print(
            Panel(summary_text, title="[bold green]Pipeline Complete[/bold green]")
        )
        raise SystemExit(0)

    except SystemExit:
        raise
    except Exception as e:
        console.print(f"[red]Pipeline error:[/red] {e}", style="bold red")
        raise SystemExit(1)


@floorplan.command()
@click.option(
    "--input",
    type=click.Path(exists=True, path_type=Path),
    required=True,
    help="Input MP4 video file path",
)
@click.option(
    "--output-dir",
    type=click.Path(path_type=Path),
    default="output",
    help="Output directory (default: output)",
)
@click.option(
    "--slam-backend",
    type=click.Choice(["mast3r", "slam3r"], case_sensitive=False),
    default="mast3r",
    help="SLAM backend (default: mast3r)",
)
@click.option(
    "--intrinsics",
    type=click.Path(exists=True, path_type=Path),
    default=None,
    help="Optional camera intrinsics YAML",
)
def slam(
    input: Path,
    output_dir: Path,
    slam_backend: str,
    intrinsics: Optional[Path],
):
    """Run SLAM stage only."""
    try:
        if not input.exists() or input.suffix.lower() != ".mp4":
            console.print(
                f"[red]Error:[/red] Invalid input: {input}",
                style="bold red",
            )
            raise SystemExit(2)

        config = PipelineConfig(
            input_video=input,
            output_dir=output_dir,
            slam_backend=slam_backend.lower(),
            gopro_intrinsics=intrinsics,
        )
        config.output_dir.mkdir(parents=True, exist_ok=True)

        try:
            from floorplan_pipeline import stages
        except ImportError:
            console.print(
                "[red]Error:[/red] stages module not found.",
                style="bold red",
            )
            raise SystemExit(1)

        console.print("[bold cyan]Running SLAM...[/bold cyan]")
        log_vram("SLAM", "before")

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task("SLAM processing...", total=None)
            result = stages.run_slam(config)

        log_vram("SLAM", "after")
        console.print(f"[green]✓[/green] SLAM complete: {result}")
        raise SystemExit(0)

    except SystemExit:
        raise
    except Exception as e:
        console.print(f"[red]SLAM error:[/red] {e}", style="bold red")
        raise SystemExit(1)


@floorplan.command()
@click.option(
    "--input",
    type=click.Path(exists=True, path_type=Path),
    required=True,
    help="Point cloud file (from SLAM)",
)
@click.option(
    "--output-dir",
    type=click.Path(path_type=Path),
    default="output",
    help="Output directory",
)
def cleanup(input: Path, output_dir: Path):
    """Run point cloud cleanup stage only."""
    try:
        if not input.exists():
            console.print(
                f"[red]Error:[/red] Input file not found: {input}",
                style="bold red",
            )
            raise SystemExit(2)

        from floorplan_pipeline import stages

        console.print("[bold cyan]Cleaning point cloud...[/bold cyan]")
        log_vram("Cleanup", "before")

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task("Cleanup processing...", total=None)
            result = stages.run_cleanup(input, output_dir)

        log_vram("Cleanup", "after")
        console.print(f"[green]✓[/green] Cleanup complete: {result}")
        raise SystemExit(0)

    except SystemExit:
        raise
    except Exception as e:
        console.print(f"[red]Cleanup error:[/red] {e}", style="bold red")
        raise SystemExit(1)


@floorplan.command()
@click.option(
    "--input",
    type=click.Path(exists=True, path_type=Path),
    required=True,
    help="Cleaned point cloud file",
)
@click.option(
    "--output-dir",
    type=click.Path(path_type=Path),
    default="output",
    help="Output directory",
)
@click.option(
    "--ceiling-height",
    type=float,
    default=2.5,
    help="Reference ceiling height in meters",
)
def layout(input: Path, output_dir: Path, ceiling_height: float):
    """Run SpatialLM stage only."""
    try:
        if not input.exists():
            console.print(
                f"[red]Error:[/red] Input file not found: {input}",
                style="bold red",
            )
            raise SystemExit(2)

        from floorplan_pipeline import stages

        console.print("[bold cyan]Running SpatialLM...[/bold cyan]")
        log_vram("SpatialLM", "before")

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task("SpatialLM processing...", total=None)
            result = stages.run_spatiallm(input, output_dir, ceiling_height)

        log_vram("SpatialLM", "after")
        console.print(f"[green]✓[/green] SpatialLM complete: {result}")
        raise SystemExit(0)

    except SystemExit:
        raise
    except Exception as e:
        console.print(f"[red]SpatialLM error:[/red] {e}", style="bold red")
        raise SystemExit(1)


@floorplan.command()
@click.option(
    "--input",
    type=click.Path(exists=True, path_type=Path),
    required=True,
    help="Layout text file from SpatialLM",
)
@click.option(
    "--output-dir",
    type=click.Path(path_type=Path),
    default="output",
    help="Output directory",
)
@click.option(
    "--format",
    type=click.Choice(["svg", "dxf", "ifc", "all"], case_sensitive=False),
    default="all",
    help="Export format(s)",
)
def export(input: Path, output_dir: Path, format: str):
    """Run export stage only."""
    try:
        if not input.exists():
            console.print(
                f"[red]Error:[/red] Input file not found: {input}",
                style="bold red",
            )
            raise SystemExit(2)

        from floorplan_pipeline import stages

        console.print("[bold cyan]Exporting results...[/bold cyan]")
        log_vram("Export", "before")

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task("Export processing...", total=None)
            result = stages.run_export(input, output_dir, format.lower())

        log_vram("Export", "after")
        console.print(f"[green]✓[/green] Export complete: {result}")
        raise SystemExit(0)

    except SystemExit:
        raise
    except Exception as e:
        console.print(f"[red]Export error:[/red] {e}", style="bold red")
        raise SystemExit(1)


if __name__ == "__main__":
    floorplan()
