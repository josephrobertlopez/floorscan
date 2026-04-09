import logging
import subprocess
import shutil
from pathlib import Path
from typing import Optional
import numpy as np

try:
    import torch
except ImportError:
    torch = None

try:
    import open3d as o3d
except ImportError:
    o3d = None

from floorplan_pipeline.models import (
    PipelineConfig, FloorplanLayout, Wall, Door, Window, Point3D, PipelineResult
)

logger = logging.getLogger(__name__)

def monitor_vram() -> dict:
    if torch is not None and torch.cuda.is_available():
        used_mb = torch.cuda.memory_allocated() / (1024 ** 2)
        total_mb = torch.cuda.get_device_properties(torch.cuda.current_device()).total_memory / (1024 ** 2)
        peak_mb = torch.cuda.max_memory_allocated() / (1024 ** 2)
    else:
        used_mb, total_mb, peak_mb = 0.0, 0.0, 0.0
    return {"used_mb": used_mb, "total_mb": total_mb, "peak_mb": peak_mb}

def run_slam(config: PipelineConfig) -> Path:
    vram_before = monitor_vram()
    logger.info(f"VRAM before SLAM: {vram_before}")

    slam_command = [
        "python", "main.py",
        "--dataset", str(config.video),
        "--config", "config/base.yaml"
    ]
    if config.gopro_intrinsics:
        slam_command.append("--calib")

    try:
        result = subprocess.run(slam_command, capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as e:
        if "CUDA out of memory" in e.stderr:
            logger.warning("CUDA out of memory detected. Falling back to SLAM3R.")
            slam_command[1] = "slam3r.py"
            result = subprocess.run(slam_command, capture_output=True, text=True, check=True)
        else:
            raise RuntimeError(f"SLAM failed: {e.stderr}")

    vram_after = monitor_vram()
    logger.info(f"VRAM after SLAM: {vram_after}")

    output_ply = Path(result.stdout.strip())
    if not output_ply.exists():
        raise RuntimeError("SLAM did not produce a valid .ply file.")
    
    return output_ply

def run_cleanup(ply_path: Path, config: PipelineConfig) -> Path:
    pcd = o3d.io.read_point_cloud(str(ply_path))
    cl, ind = pcd.remove_statistical_outlier(nb_neighbors=20, std_ratio=2.0)
    if not cl.has_points():
        raise ValueError("Point cloud has no points after statistical outlier removal.")
    
    z_span = np.ptp(np.asarray(cl.points)[:, 2])
    if z_span < 0.01:
        raise ValueError("Z span is too small after cleanup.")
    
    scale_factor = config.reference_ceiling_height / z_span
    cl.scale(scale_factor, center=(0, 0, 0))
    
    if len(ind) < 50:
        logger.warning("Less than 50 points remain after cleanup. Returning original file.")
        return ply_path
    
    cleaned_scaled_ply = config.output_dir / "cleaned_scaled.ply"
    o3d.io.write_point_cloud(str(cleaned_scaled_ply), cl)
    
    return cleaned_scaled_ply

def run_spatiallm(ply_path: Path, config: PipelineConfig) -> tuple[Path, FloorplanLayout]:
    spatiallm_command = [
        "python", "inference.py",
        "--point_cloud", str(ply_path),
        "--output", str(config.output_dir / "layout.txt"),
        "--model_path", "manycore-research/SpatialLM1.1-Qwen-0.5B",
        "--detect_type", config.detect_type
    ]
    
    try:
        subprocess.run(spatiallm_command, check=True)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"SpatialLM failed: {e.stderr}")
    
    layout_txt = config.output_dir / "layout.txt"
    if not layout_txt.exists():
        raise RuntimeError("SpatialLM did not produce a valid layout file.")
    
    floorplan_layout = FloorplanLayout()
    with open(layout_txt, 'r') as f:
        for line in f:
            parts = line.strip().split(',')
            if len(parts) < 8:
                continue
            obj_type = parts[0]
            start_x, start_y, start_z, end_x, end_y, end_z, height, thickness = map(float, parts[1:])
            
            if obj_type == "wall":
                wall = Wall(
                    start=Point3D(start_x, start_y, start_z),
                    end=Point3D(end_x, end_y, end_z),
                    height=height,
                    thickness=thickness
                )
                floorplan_layout.walls.append(wall)
            elif obj_type == "door":
                door = Door(
                    start=Point3D(start_x, start_y, start_z),
                    end=Point3D(end_x, end_y, end_z),
                    height=height,
                    thickness=thickness
                )
                floorplan_layout.doors.append(door)
            elif obj_type == "window":
                window = Window(
                    start=Point3D(start_x, start_y, start_z),
                    end=Point3D(end_x, end_y, end_z),
                    height=height,
                    thickness=thickness
                )
                floorplan_layout.windows.append(window)
    
    return layout_txt, floorplan_layout

def run_export(layout: FloorplanLayout, config: PipelineConfig) -> dict[str, Path]:
    svg_path = config.output_dir / "floorplan.svg"
    dxf_path = config.output_dir / "floorplan.dxf"
    ifc_path = config.output_dir / "floorplan.ifc"

    # SVG export
    import xml.etree.ElementTree as ET
    from xml.dom.minidom import parseString

    svg_ns = "http://www.w3.org/2000/svg"
    svg_root = ET.Element("svg", attrib={
        "xmlns": svg_ns,
        "width": "100%",
        "height": "100%"
    })

    for wall in layout.walls:
        line = ET.SubElement(svg_root, "line", attrib={
            "x1": str(wall.start.x),
            "y1": str(-wall.start.y),
            "x2": str(wall.end.x),
            "y2": str(-wall.end.y),
            "stroke": "black",
            "stroke-width": "2"
        })

    for door in layout.doors:
        line = ET.SubElement(svg_root, "line", attrib={
            "x1": str(door.start.x),
            "y1": str(-door.start.y),
            "x2": str(door.end.x),
            "y2": str(-door.end.y),
            "stroke": "brown",
            "stroke-width": "2",
            "stroke-dasharray": "5,5"
        })

    for window in layout.windows:
        line = ET.SubElement(svg_root, "line", attrib={
            "x1": str(window.start.x),
            "y1": str(-window.start.y),
            "x2": str(window.end.x),
            "y2": str(-window.end.y),
            "stroke": "blue",
            "stroke-width": "2"
        })

    scale_bar = ET.SubElement(svg_root, "rect", attrib={
        "x": "10",
        "y": "-10",
        "width": "50",
        "height": "5",
        "fill": "black"
    })
    scale_label = ET.SubElement(svg_root, "text", attrib={
        "x": "60",
        "y": "-5",
        "font-size": "10",
        "fill": "black"
    })
    scale_label.text = f"{config.reference_ceiling_height}m"

    svg_str = ET.tostring(svg_root, encoding="unicode")
    dom = parseString(svg_str)
    with open(svg_path, 'w') as f:
        f.write(dom.toprettyxml())

    # DXF export
    import ezdxf

    dxf_doc = ezdxf.new("R2010")
    modelspace = dxf_doc.modelspace()

    for wall in layout.walls:
        modelspace.add_line((wall.start.x, -wall.start.y), (wall.end.x, -wall.end.y))

    for door in layout.doors:
        modelspace.add_line((door.start.x, -door.start.y), (door.end.x, -door.end.y)).dxf.color = 2

    for window in layout.windows:
        modelspace.add_line((window.start.x, -window.start.y), (window.end.x, -window.end.y)).dxf.color = 4

    dxf_doc.saveas(str(dxf_path))

    # IFC export
    import ifcopenshell

    ifc_file = ifcopenshell.api.run("project.create_file")
    project = ifcopenshell.api.run("root.add_product", ifc_file, ifc_class="IfcProject")
    site = ifcopenshell.api.run("root.add_product", ifc_file, ifc_class="IfcSite", parent=project)
    building = ifcopenshell.api.run("root.add_product", ifc_file, ifc_class="IfcBuilding", parent=site)
    storey = ifcopenshell.api.run("root.add_product", ifc_file, ifc_class="IfcBuildingStorey", parent=building)

    for wall in layout.walls:
        ifc_wall = ifcopenshell.api.run("root.add_product", ifc_file, ifc_class="IfcWall", parent=storey)
        ifcopenshell.api.run("geometry.edit_object_placement", ifc_file, product=ifc_wall, matrix=np.eye(4))

    for door in layout.doors:
        ifc_door = ifcopenshell.api.run("root.add_product", ifc_file, ifc_class="IfcDoor", parent=storey)
        ifcopenshell.api.run("geometry.edit_object_placement", ifc_file, product=ifc_door, matrix=np.eye(4))

    for window in layout.windows:
        ifc_window = ifcopenshell.api.run("root.add_product", ifc_file, ifc_class="IfcWindow", parent=storey)
        ifcopenshell.api.run("geometry.edit_object_placement", ifc_file, product=ifc_window, matrix=np.eye(4))

    ifc_file.write(str(ifc_path))

    return {"svg": svg_path, "dxf": dxf_path, "ifc": ifc_path}
