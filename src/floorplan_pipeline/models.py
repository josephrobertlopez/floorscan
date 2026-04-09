"""Domain models for the floorplan pipeline — contracts only, code-monkey implements."""
from pydantic import BaseModel, Field
from pathlib import Path
from enum import Enum
from typing import Optional


class DetectType(str, Enum):
    LAYOUT = "layout"
    OBJECT = "object"
    ALL = "all"


class PipelineConfig(BaseModel):
    """Top-level pipeline configuration."""
    input_video: Path
    output_dir: Path = Path("output")
    detect_type: DetectType = DetectType.LAYOUT
    reference_ceiling_height: float = Field(default=2.5, description="Meters")
    slam_backend: str = Field(default="mast3r", description="mast3r or slam3r")
    subsample_fps: int = Field(default=10, description="Target FPS for SLAM input")
    max_vram_gb: float = Field(default=14.0, description="VRAM budget (leave 2GB headroom)")
    gopro_intrinsics: Optional[Path] = None


class Point3D(BaseModel):
    x: float
    y: float
    z: float


class Wall(BaseModel):
    start: Point3D
    end: Point3D
    height: float
    thickness: float = 0.15  # meters


class Door(BaseModel):
    position: Point3D
    width: float
    height: float = 2.1
    parent_wall_idx: int


class Window(BaseModel):
    position: Point3D
    width: float
    height: float
    sill_height: float
    parent_wall_idx: int


class FloorplanLayout(BaseModel):
    """Parsed output from SpatialLM."""
    walls: list[Wall] = []
    doors: list[Door] = []
    windows: list[Window] = []
    room_labels: dict[str, Point3D] = {}


class PipelineResult(BaseModel):
    """Final pipeline output metadata."""
    point_cloud_path: Path
    cleaned_cloud_path: Path
    layout_text_path: Path
    svg_path: Optional[Path] = None
    dxf_path: Optional[Path] = None
    ifc_path: Optional[Path] = None
    rerun_path: Optional[Path] = None
    peak_vram_mb: float = 0.0
    total_seconds: float = 0.0
    slam_frames_processed: int = 0
    slam_frames_lost: int = 0
    wall_count: int = 0
    door_count: int = 0
    window_count: int = 0
