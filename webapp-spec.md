# FloorScan Web Application — Architecture Spec v1.0

## Overview

Web application wrapping the existing FloorScan CLI pipeline (MASt3R-SLAM + SpatialLM) into a browser-based product. User uploads GoPro MP4, monitors processing in real time, downloads architectural blueprints, and views 3D point cloud + layout overlay interactively.

This spec extends the existing CLI pipeline (`floorplan_pipeline.stages`) — it does NOT rewrite the processing logic. The web layer is orchestration, progress reporting, and visualization.

## System Architecture

```mermaid
graph TB
    subgraph "Browser"
        UI[React + Tailwind]
        V3D[Three.js 3D Viewer]
        WS[WebSocket Client]
    end

    subgraph "Reverse Proxy"
        NG[nginx :80/:443]
    end

    subgraph "Application Server"
        API[FastAPI :8000]
        WSH[WebSocket Handler]
    end

    subgraph "Task Queue"
        RD[(Redis :6379)]
    end

    subgraph "GPU Worker"
        CW[Celery Worker]
        SLAM[MASt3R-SLAM]
        O3D[Open3D Cleanup]
        SLM[SpatialLM 0.5B]
        EXP[Export SVG/DXF/IFC]
    end

    subgraph "Storage"
        FS[Local Filesystem<br/>/data/uploads<br/>/data/jobs]
    end

    UI -->|HTTP| NG
    WS -->|WS| NG
    NG -->|proxy_pass| API
    NG -->|proxy_pass| WSH
    API -->|enqueue| RD
    RD -->|dequeue| CW
    CW --> SLAM --> O3D --> SLM --> EXP
    CW -->|read/write| FS
    API -->|read| FS
    CW -->|publish progress| RD
    WSH -->|subscribe progress| RD
    V3D -->|fetch .ply| API
```

## Request Lifecycle — Sequence Diagram

```mermaid
sequenceDiagram
    actor User
    participant Browser
    participant nginx
    participant FastAPI
    participant Redis
    participant Worker as Celery Worker (GPU)
    participant FS as Filesystem

    User->>Browser: Drop MP4 file
    Browser->>nginx: POST /api/upload (multipart)
    nginx->>FastAPI: proxy
    FastAPI->>FS: Save to /data/uploads/{job_id}/input.mp4
    FastAPI->>Redis: enqueue job {job_id}
    FastAPI-->>Browser: 202 Accepted {job_id}

    Browser->>nginx: WS /ws/jobs/{job_id}
    nginx->>FastAPI: proxy WebSocket

    Worker->>Redis: dequeue job
    Worker->>FS: Read input.mp4

    rect rgb(255, 240, 240)
        Note over Worker: Stage 1 — SLAM (GPU, 8-12GB VRAM)
        Worker->>Redis: publish {stage: "slam", progress: 0.0}
        FastAPI-->>Browser: WS {stage: "slam", progress: 0.0, vram_mb: 0}
        Worker->>Worker: MASt3R-SLAM processing
        Worker->>Redis: publish {stage: "slam", progress: 0.45}
        FastAPI-->>Browser: WS {stage: "slam", progress: 0.45, vram_mb: 10240}
        Worker->>FS: Write output.ply
        Worker->>Redis: publish {stage: "slam", progress: 1.0}
    end

    rect rgb(240, 255, 240)
        Note over Worker: Stage 2 — Cleanup (CPU)
        Worker->>Redis: publish {stage: "cleanup", progress: 0.0}
        FastAPI-->>Browser: WS {stage: "cleanup", progress: 0.0}
        Worker->>Worker: Open3D outlier removal + scaling
        Worker->>FS: Write cleaned.ply
        Worker->>Redis: publish {stage: "cleanup", progress: 1.0}
    end

    rect rgb(240, 240, 255)
        Note over Worker: Stage 3 — SpatialLM (GPU, 2-4GB VRAM)
        Worker->>Redis: publish {stage: "layout", progress: 0.0}
        FastAPI-->>Browser: WS {stage: "layout", progress: 0.0, vram_mb: 3500}
        Worker->>Worker: SpatialLM inference
        Worker->>FS: Write layout.txt
        Worker->>Redis: publish {stage: "layout", progress: 1.0}
    end

    rect rgb(255, 255, 240)
        Note over Worker: Stage 4 — Export (CPU)
        Worker->>Redis: publish {stage: "export", progress: 0.0}
        Worker->>Worker: Generate SVG, DXF, IFC
        Worker->>FS: Write floorplan.{svg,dxf,ifc}
        Worker->>Redis: publish {stage: "export", progress: 1.0}
    end

    Worker->>Redis: publish {stage: "done", progress: 1.0}
    FastAPI-->>Browser: WS {stage: "done"}
    Browser->>User: Show results page

    User->>Browser: Click "Download SVG"
    Browser->>nginx: GET /api/jobs/{job_id}/result?format=svg
    nginx->>FastAPI: proxy
    FastAPI->>FS: Read floorplan.svg
    FastAPI-->>Browser: File download

    User->>Browser: Open 3D viewer
    Browser->>nginx: GET /api/jobs/{job_id}/pointcloud
    nginx->>FastAPI: proxy
    FastAPI->>FS: Stream cleaned.ply
    FastAPI-->>Browser: Binary .ply stream
    Browser->>Browser: Three.js renders point cloud + layout overlay
```

---

## API Specification

### Base URL

`https://floorscan.local/api` (development: `http://localhost:8000/api`)

### Authentication

v1: None (single-user local deployment). v2: API key header for multi-tenant.

---

### `POST /api/upload`

Upload MP4 video. Starts processing job.

**Request**: `multipart/form-data`

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `file` | File | Yes | MP4 video file |
| `ceiling_height` | float | No | Reference ceiling height in meters (default: 2.5) |
| `detect_type` | string | No | `layout` / `object` / `all` (default: `layout`) |
| `slam_backend` | string | No | `mast3r` / `slam3r` (default: `mast3r`) |

**Response**: `202 Accepted`

```json
{
  "job_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "status": "queued",
  "created_at": "2026-04-08T14:30:00Z",
  "config": {
    "ceiling_height": 2.5,
    "detect_type": "layout",
    "slam_backend": "mast3r"
  }
}
```

**Error Responses**:

| Code | Condition |
|------|-----------|
| 400 | Not an MP4 file |
| 400 | File exceeds 10GB limit |
| 413 | Payload too large (nginx level) |
| 503 | Queue full (>10 pending jobs) |

**Validation Rules**:
- File must have `.mp4` extension AND valid MP4 magic bytes (`ftyp` header)
- File size: 10MB minimum (too short for SLAM), 10GB maximum
- ceiling_height: 0.5 - 10.0 meters

---

### `GET /api/jobs/{job_id}`

Poll job status. Also delivered via WebSocket.

**Response**: `200 OK`

```json
{
  "job_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "status": "processing",
  "stage": "slam",
  "progress": 0.45,
  "vram_mb": 10240,
  "eta_seconds": 120,
  "created_at": "2026-04-08T14:30:00Z",
  "started_at": "2026-04-08T14:30:05Z",
  "completed_at": null,
  "error": null,
  "config": {
    "ceiling_height": 2.5,
    "detect_type": "layout",
    "slam_backend": "mast3r"
  },
  "result_summary": null
}
```

**Status Values**: `queued` | `slam` | `cleanup` | `layout` | `export` | `done` | `failed`

**When `status == "done"`**, `result_summary` is populated:

```json
{
  "result_summary": {
    "wall_count": 12,
    "door_count": 4,
    "window_count": 6,
    "slam_frames_processed": 1500,
    "slam_frames_lost": 23,
    "peak_vram_mb": 11264,
    "total_seconds": 312.5,
    "formats_available": ["svg", "dxf", "ifc"],
    "point_cloud_vertices": 245000
  }
}
```

**When `status == "failed"`**, `error` is populated:

```json
{
  "error": {
    "stage": "slam",
    "code": "OOM",
    "message": "CUDA out of memory at 14.2GB. Try slam3r backend or lower resolution video.",
    "recoverable": true,
    "suggestion": "Re-upload with slam_backend=slam3r"
  }
}
```

**Error Responses**:

| Code | Condition |
|------|-----------|
| 404 | Job ID not found |

---

### `GET /api/jobs/{job_id}/result`

Download output files.

**Query Parameters**:

| Param | Type | Required | Description |
|-------|------|----------|-------------|
| `format` | string | Yes | `svg` / `dxf` / `ifc` / `all` |

**Response**:
- Single format: `200 OK` with file download (`Content-Disposition: attachment`)
- `all`: `200 OK` with ZIP archive containing all formats

**Content Types**:

| Format | Content-Type |
|--------|-------------|
| svg | `image/svg+xml` |
| dxf | `application/dxf` |
| ifc | `application/x-step` |
| all | `application/zip` |

**Error Responses**:

| Code | Condition |
|------|-----------|
| 404 | Job not found or not yet complete |
| 400 | Invalid format parameter |

---

### `GET /api/jobs/{job_id}/pointcloud`

Stream the cleaned point cloud for 3D visualization.

**Response**: `200 OK`
- Content-Type: `application/octet-stream`
- Content-Disposition: `inline; filename="cleaned.ply"`
- Supports HTTP Range requests for progressive loading

**Performance**: Typical cleaned .ply is 50-200MB. Response is streamed, not buffered.

**Error Responses**:

| Code | Condition |
|------|-----------|
| 404 | Job not found or point cloud not yet generated |

---

### `GET /api/jobs/{job_id}/layout`

JSON layout data for 3D overlay rendering.

**Response**: `200 OK`

```json
{
  "walls": [
    {
      "start": {"x": 0.0, "y": 0.0, "z": 0.0},
      "end": {"x": 5.0, "y": 0.0, "z": 0.0},
      "height": 2.5,
      "thickness": 0.15
    }
  ],
  "doors": [
    {
      "position": {"x": 2.5, "y": 0.0, "z": 0.0},
      "width": 0.9,
      "height": 2.1,
      "parent_wall_idx": 0
    }
  ],
  "windows": [
    {
      "position": {"x": 3.5, "y": 0.0, "z": 1.0},
      "width": 1.2,
      "height": 1.0,
      "sill_height": 0.9,
      "parent_wall_idx": 0
    }
  ],
  "room_labels": {
    "Living Room": {"x": 2.5, "y": 2.5, "z": 0.0},
    "Kitchen": {"x": 7.0, "y": 2.5, "z": 0.0}
  },
  "bounds": {
    "min": {"x": 0.0, "y": 0.0, "z": 0.0},
    "max": {"x": 12.0, "y": 8.0, "z": 2.5}
  }
}
```

**Note**: This is a direct JSON serialization of the existing `FloorplanLayout` Pydantic model from `floorplan_pipeline.models`, plus computed bounding box.

---

### `DELETE /api/jobs/{job_id}`

Delete job and all associated files.

**Response**: `204 No Content`

**Side Effects**:
- Cancels in-progress Celery task (sends SIGTERM to worker)
- Deletes `/data/uploads/{job_id}/` and `/data/jobs/{job_id}/` directories
- Removes job metadata from Redis

**Error Responses**:

| Code | Condition |
|------|-----------|
| 404 | Job not found |

---

### `GET /api/jobs`

List all jobs (history).

**Query Parameters**:

| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `limit` | int | 20 | Max results |
| `offset` | int | 0 | Pagination offset |
| `status` | string | null | Filter by status |

**Response**: `200 OK`

```json
{
  "jobs": [
    {
      "job_id": "...",
      "status": "done",
      "stage": "done",
      "created_at": "2026-04-08T14:30:00Z",
      "completed_at": "2026-04-08T14:35:12Z",
      "config": { "ceiling_height": 2.5, "detect_type": "layout" },
      "result_summary": { "wall_count": 12, "total_seconds": 312.5 },
      "thumbnail_url": "/api/jobs/{job_id}/thumbnail"
    }
  ],
  "total": 47,
  "limit": 20,
  "offset": 0
}
```

---

### `GET /api/jobs/{job_id}/thumbnail`

Auto-generated SVG thumbnail (256x256) for history page.

**Response**: `200 OK`, `image/svg+xml`

Generated from the floorplan SVG output, downscaled. Cached after first generation.

---

### `GET /api/health`

System health check.

**Response**: `200 OK`

```json
{
  "status": "healthy",
  "gpu": {
    "name": "NVIDIA GeForce RTX 4060 Ti",
    "vram_total_mb": 16384,
    "vram_used_mb": 1024,
    "vram_free_mb": 15360,
    "cuda_version": "12.4",
    "driver_version": "550.120"
  },
  "queue": {
    "pending_jobs": 2,
    "active_job": "a1b2c3d4-...",
    "active_stage": "slam",
    "workers_online": 1
  },
  "storage": {
    "uploads_path": "/data/uploads",
    "jobs_path": "/data/jobs",
    "disk_free_gb": 142.3,
    "disk_used_gb": 12.7
  },
  "versions": {
    "api": "1.0.0",
    "mast3r_slam": "0.1.0",
    "spatiallm": "1.1",
    "open3d": "0.18.0"
  }
}
```

---

## WebSocket Protocol

### Connection

```
ws://host/ws/jobs/{job_id}
```

### Server-to-Client Messages

**Progress Update** (sent every 2 seconds during processing):

```json
{
  "type": "progress",
  "stage": "slam",
  "progress": 0.45,
  "vram_mb": 10240,
  "eta_seconds": 120,
  "message": "Processing frame 675/1500"
}
```

**Stage Transition**:

```json
{
  "type": "stage_change",
  "previous_stage": "slam",
  "new_stage": "cleanup",
  "timestamp": "2026-04-08T14:33:45Z"
}
```

**Completion**:

```json
{
  "type": "complete",
  "result_summary": {
    "wall_count": 12,
    "door_count": 4,
    "window_count": 6,
    "total_seconds": 312.5,
    "formats_available": ["svg", "dxf", "ifc"]
  }
}
```

**Error**:

```json
{
  "type": "error",
  "stage": "slam",
  "code": "OOM",
  "message": "CUDA out of memory at 14.2GB",
  "recoverable": true,
  "suggestion": "Re-upload with slam_backend=slam3r"
}
```

**Queue Position** (when job is queued, not yet processing):

```json
{
  "type": "queue_position",
  "position": 3,
  "estimated_wait_seconds": 900
}
```

### Client-to-Server Messages

**Cancel**:

```json
{
  "type": "cancel"
}
```

### Reconnection

Client should implement exponential backoff reconnect (1s, 2s, 4s, max 30s). On reconnect, server sends current state immediately (full status snapshot, not just delta).

### Implementation

Progress is published by the Celery worker to a Redis pub/sub channel `job:{job_id}:progress`. The FastAPI WebSocket handler subscribes to this channel and forwards messages to connected clients. Multiple browser tabs can subscribe to the same job.

---

## Frontend Pages

### Page 1: Upload (`/`)

**Layout**: Centered card with drag-drop zone, sidebar with recording tips.

**Components**:
- Drag-and-drop zone (accepts `.mp4` only, validates client-side before upload)
- File size indicator + estimated processing time (heuristic: 1 min processing per 1 min video)
- Upload progress bar (HTTP upload, not pipeline processing)
- Configuration panel (collapsed by default):
  - Ceiling height slider (0.5 - 10.0m, default 2.5)
  - Detection type radio: Layout / Object / All
  - SLAM backend toggle: MASt3R (recommended) / SLAM3R (lower VRAM)
- "Start Processing" button (disabled until upload completes)
- Right sidebar: GoPro Recording Guide (see below)

**Behavior**:
- On file drop: validate extension + size, show file info (name, size, duration via browser MediaInfo)
- On submit: POST /api/upload, redirect to `/jobs/{job_id}`
- Upload uses `XMLHttpRequest` with progress events for the upload progress bar
- Max file size enforced client-side (10GB) before attempting upload

---

### Page 2: Processing (`/jobs/{job_id}`)

**Layout**: Full-width pipeline progress visualization.

**Components**:

**Pipeline Progress Bar** (horizontal, 5 stages):
```
[Upload] -----> [SLAM] -----> [Cleanup] -----> [Layout] -----> [Export]
  done          ██████░░░░      queued           queued          queued
                 45%
```

Each stage shows:
- Icon + label
- Status: queued / running / done / failed
- Progress percentage (when running)
- Duration (when done)
- VRAM usage badge (for GPU stages)

**Stats Panel**:
- Elapsed time (live counter)
- ETA countdown
- Current VRAM usage (gauge visualization)
- Peak VRAM (updated per stage)
- Queue position (if queued)

**Live Log** (collapsible):
- Scrolling log of stage transitions and milestones
- "Processing frame 675/1500", "Outlier removal: 2.3% removed", etc.

**Cancel Button**: Sends WebSocket cancel message, confirms via dialog.

**Behavior**:
- Opens WebSocket connection immediately on page load
- Falls back to polling GET /api/jobs/{job_id} every 5 seconds if WebSocket fails
- On `stage == "done"`: auto-redirect to `/jobs/{job_id}/result` after 2-second animation
- On `stage == "failed"`: show error card with suggestion and "Try Again" button

---

### Page 3: Results (`/jobs/{job_id}/result`)

**Layout**: Split view — left panel for 2D floorplan, right panel for 3D viewer. Tabs to switch.

**Tab 1: 2D Floorplan Viewer**

- Renders the SVG floorplan inline (not as an image — interactive SVG)
- Pan and zoom controls (mouse wheel + drag)
- Legend: wall colors, door indicators, window indicators
- Room labels displayed at centroid positions
- Scale bar with metric dimensions
- Measurement tool: click two points to show distance

**Tab 2: 3D Point Cloud Viewer**

- Three.js scene with:
  - Colored point cloud loaded from `/api/jobs/{job_id}/pointcloud`
  - Layout overlay: walls as semi-transparent planes, doors as colored rectangles, windows as blue rectangles
  - Room labels as 3D text sprites
- Controls:
  - Orbit (left mouse), pan (right mouse), zoom (scroll)
  - Toggle point cloud visibility
  - Toggle layout overlay visibility
  - Toggle room labels
  - Point size slider
  - Background color toggle (dark/light)
- Point cloud loading:
  - Progressive loading with PLYLoader
  - Show loading percentage during fetch
  - Decimate to 500K points max for browser performance (server provides full resolution for download)
- Camera presets: Top-down, Perspective, Walk-through

**Download Panel** (always visible, bottom bar):

| Button | Action |
|--------|--------|
| Download SVG | GET /api/jobs/{job_id}/result?format=svg |
| Download DXF | GET /api/jobs/{job_id}/result?format=dxf |
| Download IFC | GET /api/jobs/{job_id}/result?format=ifc |
| Download All (ZIP) | GET /api/jobs/{job_id}/result?format=all |
| Download Point Cloud (.ply) | GET /api/jobs/{job_id}/pointcloud |

**Stats Summary Card**:
- Processing time, wall/door/window counts, SLAM frame stats, peak VRAM

---

### Page 4: History (`/history`)

**Layout**: Grid of past scans.

**Each Card**:
- SVG thumbnail (256x256)
- Job creation date
- Status badge (done / failed / processing)
- Wall/door/window counts
- Processing time
- Click to open results page (or processing page if still running)

**Actions**:
- Delete button (with confirmation dialog)
- Re-process button (re-enqueues with same config)
- Sort by: date, status, processing time
- Filter by: status

---

### Shared Components

**Navigation Bar**:
- Logo: "FloorScan"
- Links: New Scan, History
- GPU status indicator (green/yellow/red based on VRAM utilization)
- Active job indicator (pulsing dot if a job is processing)

**Error Boundary**:
- Global error handler for unrecoverable frontend errors
- "Something went wrong" page with "Return to Home" button

---

## GoPro Recording Guide (User-Facing)

Displayed in the upload page sidebar and as a standalone help page at `/guide`.

### Camera Settings

| Setting | Value | Why |
|---------|-------|-----|
| **Resolution** | 1080p | 4K wastes compute with no accuracy gain. SLAM subsamples to 5-10 FPS regardless. |
| **Frame Rate** | 30 FPS | Standard. 60 FPS doubles file size for zero benefit. |
| **Field of View** | Wide | More visible features per frame = better 3D reconstruction. |
| **HyperSmooth / Stabilization** | **OFF** | **Critical.** Electronic stabilization warps frames and introduces fake camera motion. This breaks SLAM tracking. The reconstruction will fail or produce garbage. |
| **Lens** | Linear preferred, Wide acceptable | Linear avoids barrel distortion. If using Wide, the pipeline calibrates automatically but accuracy decreases slightly. |
| **Audio** | Off (optional) | Reduces file size. Not used in processing. |

### Recording Technique

**Walk Pattern**:
1. Start at a room corner facing a wall
2. Walk the perimeter of the room slowly (1-2 feet per second)
3. At each corner, pause for 1-2 seconds and look around (helps loop closure)
4. Walk through doorways to connect rooms
5. In large rooms (>300 sq ft), walk an X-pattern through the center after the perimeter
6. Revisit the starting point at the end (critical for loop closure)

**Speed**: Walk at a slow, deliberate pace. Think "museum walk." Fast movement causes motion blur and lost tracking.

**Duration**: 5-10 minutes per 1,000 sq ft. A typical 2,000 sq ft home takes 10-15 minutes.

**Camera Angle**: Hold the camera at chest height, angled slightly downward (~10-15 degrees). This captures both walls and floor/ceiling boundaries.

### Environment

| Condition | Recommendation |
|-----------|---------------|
| **Lighting** | Standard indoor lighting. All room lights ON. |
| **Sunlight** | Close blinds if direct sunlight creates harsh shadows or blown-out patches. |
| **White walls** | Add temporary objects (books, sticky notes) to featureless white walls. SLAM needs visual texture. |
| **Mirrors / glass** | Avoid pointing camera directly at large mirrors. Reflections confuse reconstruction. |
| **Moving objects** | Minimize movement. Ask people/pets to stay still. Moving objects create ghost points. |
| **Furniture** | Leave furniture in place. It provides texture but may occlude walls. Walk close to walls in tight areas. |

### What Breaks It

These will cause the pipeline to fail or produce unusable results:

1. **Stabilization ON** — warped frames, fake motion, SLAM fails catastrophically
2. **Running / fast walking** — excessive motion blur, tracking loss
3. **Dark rooms** — insufficient features for matching
4. **All-white rooms with no furniture** — zero texture = zero features
5. **Spinning in place** — not enough translation for depth estimation
6. **Recording through windows/doors from outside** — reflections + narrow angle = bad reconstruction

### Example: Good vs Bad

**Good Recording**: Slow perimeter walk of a furnished living room, standard lighting, 1080p/30fps/Wide/HyperSmooth OFF. Result: clean floorplan with 95% wall detection.

**Bad Recording**: Fast walkthrough of an empty new-construction unit, fluorescent lighting with stabilization ON at 4K. Result: pipeline fails at SLAM stage with >50% frame tracking loss.

---

## Processing Pipeline — Celery Task Architecture

### Task Chain

Each job executes as a Celery chain (sequential, not parallel — GPU is the bottleneck):

```python
from celery import chain

pipeline = chain(
    task_slam.s(job_id),
    task_cleanup.s(job_id),
    task_layout.s(job_id),
    task_export.s(job_id),
)
pipeline.apply_async()
```

### Filesystem Layout

```
/data/
  uploads/
    {job_id}/
      input.mp4              # Original upload (immutable)
  jobs/
    {job_id}/
      meta.json              # Job metadata + config + status
      output.ply             # Raw SLAM point cloud
      cleaned.ply            # Post-cleanup point cloud
      layout.txt             # SpatialLM raw output
      layout.json            # Parsed FloorplanLayout
      floorplan.svg          # SVG export
      floorplan.dxf          # DXF export
      floorplan.ifc          # IFC export
      thumbnail.svg          # 256x256 thumbnail
      logs/
        slam.log             # SLAM subprocess stdout/stderr
        cleanup.log          # Open3D cleanup log
        layout.log           # SpatialLM log
        export.log           # Export log
```

### Task Definitions

#### `task_slam(job_id: str) -> str`

**GPU**: Yes (8-12GB VRAM)
**Duration**: 2-5 minutes for 5-min 1080p video
**Timeout**: 30 minutes

1. Read `meta.json` to get config
2. Set status to `slam`, publish progress `{stage: "slam", progress: 0.0}`
3. Call `floorplan_pipeline.stages.run_slam(config)` with progress callback
4. Progress is estimated from frame count: `current_frame / total_frames`
5. VRAM is sampled every 2 seconds via `torch.cuda.memory_allocated()`
6. On OOM: catch `RuntimeError`, set status to `failed` with error code `OOM`, suggest `slam3r` fallback
7. On tracking loss >50%: set status to `failed` with error code `TRACKING_LOST`
8. Write `output.ply` to job directory
9. Clear CUDA cache (`torch.cuda.empty_cache()`) before returning
10. Publish progress `{stage: "slam", progress: 1.0}`

#### `task_cleanup(job_id: str) -> str`

**GPU**: No (CPU + RAM)
**Duration**: 10-30 seconds
**Timeout**: 5 minutes

1. Read `output.ply`
2. Set status to `cleanup`, publish progress
3. Call `floorplan_pipeline.stages.run_cleanup(ply_path, config)`
4. Write `cleaned.ply`
5. Log outlier removal stats (points before/after, percentage removed)
6. Publish progress `{stage: "cleanup", progress: 1.0}`

#### `task_layout(job_id: str) -> str`

**GPU**: Yes (2-4GB VRAM)
**Duration**: 15-45 seconds
**Timeout**: 10 minutes

1. Read `cleaned.ply`
2. Set status to `layout`, publish progress
3. Call `floorplan_pipeline.stages.run_spatiallm(ply_path, config)`
4. Write `layout.txt` (raw) and `layout.json` (parsed `FloorplanLayout`)
5. Clear CUDA cache
6. Publish progress `{stage: "layout", progress: 1.0}`

#### `task_export(job_id: str) -> str`

**GPU**: No (CPU only)
**Duration**: 5-15 seconds
**Timeout**: 5 minutes

1. Read `layout.json`
2. Set status to `export`, publish progress
3. Call `floorplan_pipeline.stages.run_export(layout, config)`
4. Write `floorplan.svg`, `floorplan.dxf`, `floorplan.ifc`
5. Generate `thumbnail.svg` (downscaled SVG)
6. Set status to `done`, write final `meta.json` with `result_summary`
7. Publish progress `{stage: "done", progress: 1.0}`

### Error Handling

All tasks share a common error handler:

```python
@app.task(bind=True, max_retries=0)
def task_slam(self, job_id):
    try:
        # ... task logic ...
    except torch.cuda.OutOfMemoryError:
        set_job_failed(job_id, stage="slam", code="OOM",
            message="GPU out of memory",
            suggestion="Re-upload with slam_backend=slam3r")
    except subprocess.CalledProcessError as e:
        set_job_failed(job_id, stage="slam", code="PROCESS_ERROR",
            message=str(e.stderr)[:500])
    except Exception as e:
        set_job_failed(job_id, stage="slam", code="UNKNOWN",
            message=str(e)[:500])
```

**No automatic retries.** GPU tasks are expensive and failures are usually deterministic (bad input, OOM). The user should adjust settings and re-submit.

### Concurrency Model

- **1 Celery worker** with `--concurrency=1` (single GPU, one job at a time)
- Prefetch multiplier = 1 (don't pull more tasks than can execute)
- Late acknowledgment (`acks_late=True`) so jobs survive worker restart
- Job queue is FIFO — no priority
- Queue depth limit: 10 jobs. Beyond that, POST /api/upload returns 503.

### VRAM Management

Between GPU stages (SLAM and SpatialLM), the worker explicitly:
1. Calls `torch.cuda.empty_cache()`
2. Calls `gc.collect()`
3. Waits 2 seconds for GPU memory to settle
4. Logs VRAM before/after

This is critical because MASt3R-SLAM uses 8-12GB and SpatialLM needs 2-4GB. Without explicit cleanup, fragmented VRAM causes OOM on the second GPU stage even with headroom.

---

## Deployment

### Target Hardware

| Component | Spec |
|-----------|------|
| GPU | NVIDIA RTX 4060 Ti 16GB |
| CPU | Any modern x86_64 (8+ cores recommended) |
| RAM | 32GB (16GB minimum) |
| Storage | 500GB+ SSD for job storage |
| CUDA | 12.1+ |
| OS | Ubuntu 22.04 LTS or Fedora 40+ |

### Docker Compose

```yaml
version: "3.8"

services:
  frontend:
    build: ./frontend
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx.conf:/etc/nginx/conf.d/default.conf:ro
      - ./certs:/etc/nginx/certs:ro
    depends_on:
      - backend

  backend:
    build: ./backend
    ports:
      - "8000:8000"
    environment:
      - REDIS_URL=redis://redis:6379/0
      - DATA_DIR=/data
      - MAX_UPLOAD_SIZE_GB=10
      - MAX_QUEUE_DEPTH=10
      - CORS_ORIGINS=http://localhost:80
    volumes:
      - job-data:/data
    depends_on:
      - redis

  worker:
    build: ./backend
    command: celery -A floorplan_web.celery worker --concurrency=1 --prefetch-multiplier=1 -Q gpu
    environment:
      - REDIS_URL=redis://redis:6379/0
      - DATA_DIR=/data
      - NVIDIA_VISIBLE_DEVICES=all
    volumes:
      - job-data:/data
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]
    depends_on:
      - redis

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    volumes:
      - redis-data:/data
    command: redis-server --maxmemory 256mb --maxmemory-policy allkeys-lru

volumes:
  job-data:
    driver: local
  redis-data:
    driver: local
```

### nginx Configuration

```nginx
upstream backend {
    server backend:8000;
}

server {
    listen 80;
    server_name floorscan.local;

    client_max_body_size 10G;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;

    # Frontend (React static build)
    location / {
        root /usr/share/nginx/html;
        try_files $uri $uri/ /index.html;
    }

    # API
    location /api/ {
        proxy_pass http://backend;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # WebSocket
    location /ws/ {
        proxy_pass http://backend;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 86400s;
    }

    # Large file upload tuning
    location /api/upload {
        proxy_pass http://backend;
        proxy_request_buffering off;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection string |
| `DATA_DIR` | `/data` | Root directory for uploads and job outputs |
| `MAX_UPLOAD_SIZE_GB` | `10` | Maximum upload file size |
| `MAX_QUEUE_DEPTH` | `10` | Maximum queued jobs before rejecting |
| `CORS_ORIGINS` | `*` | Allowed CORS origins (restrict in production) |
| `NVIDIA_VISIBLE_DEVICES` | `all` | GPU visibility for worker container |
| `LOG_LEVEL` | `INFO` | Application log level |
| `JOB_TTL_HOURS` | `168` | Auto-delete jobs older than this (7 days) |

### Startup Sequence

1. `docker compose up redis` — Redis must be healthy first
2. `docker compose up backend` — FastAPI starts, connects to Redis
3. `docker compose up worker` — Celery worker starts, loads GPU models lazily on first job
4. `docker compose up frontend` — nginx serves React build + proxies API/WS

### GPU Model Loading

Models are loaded lazily on first job, not at worker startup. This avoids 8GB VRAM sitting idle when no jobs are queued. Loading adds 30-60 seconds to the first job only.

Model weights are stored in a Docker volume or bind-mounted from the host at `/models/`:
- `/models/mast3r-slam/` — MASt3R ViT weights (~2GB)
- `/models/spatiallm/` — SpatialLM 0.5B weights (~1GB)

### Monitoring

- **Health endpoint**: `GET /api/health` — GPU status, queue depth, disk usage
- **Prometheus metrics** (optional, `/metrics`):
  - `floorscan_jobs_total{status}` — counter per status
  - `floorscan_job_duration_seconds{stage}` — histogram per stage
  - `floorscan_vram_usage_mb` — gauge
  - `floorscan_queue_depth` — gauge
- **Log aggregation**: All containers log to stdout (Docker captures). Structured JSON logs recommended.

### Backup / Storage Lifecycle

- Uploads auto-deleted after successful job completion (input.mp4 is redundant once processing is done)
- Job outputs retained for `JOB_TTL_HOURS` (default: 7 days)
- Cron task or Celery beat runs hourly to garbage-collect expired jobs
- S3-compatible storage (MinIO) planned for v2 — same filesystem API, different backend

---

## Data Models (Backend)

### Job Metadata (`meta.json`)

```json
{
  "job_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "status": "done",
  "stage": "done",
  "progress": 1.0,
  "created_at": "2026-04-08T14:30:00Z",
  "started_at": "2026-04-08T14:30:05Z",
  "completed_at": "2026-04-08T14:35:12Z",
  "error": null,
  "config": {
    "ceiling_height": 2.5,
    "detect_type": "layout",
    "slam_backend": "mast3r",
    "input_filename": "GoPro_0042.MP4",
    "input_size_bytes": 1073741824
  },
  "result_summary": {
    "wall_count": 12,
    "door_count": 4,
    "window_count": 6,
    "slam_frames_processed": 1500,
    "slam_frames_lost": 23,
    "peak_vram_mb": 11264,
    "total_seconds": 312.5,
    "point_cloud_vertices": 245000,
    "formats_available": ["svg", "dxf", "ifc"]
  },
  "stage_timings": {
    "slam": {"start": "2026-04-08T14:30:05Z", "end": "2026-04-08T14:33:45Z", "seconds": 220},
    "cleanup": {"start": "2026-04-08T14:33:45Z", "end": "2026-04-08T14:34:10Z", "seconds": 25},
    "layout": {"start": "2026-04-08T14:34:10Z", "end": "2026-04-08T14:34:45Z", "seconds": 35},
    "export": {"start": "2026-04-08T14:34:45Z", "end": "2026-04-08T14:35:12Z", "seconds": 27}
  }
}
```

### Redis Keys

| Key Pattern | Type | TTL | Description |
|-------------|------|-----|-------------|
| `job:{job_id}:meta` | Hash | 7d | Mirror of meta.json for fast reads |
| `job:{job_id}:progress` | Pub/Sub Channel | — | Progress events for WebSocket forwarding |
| `job:queue` | List | — | FIFO job queue |
| `jobs:index` | Sorted Set (by created_at) | — | All job IDs for listing/pagination |

---

## Security Considerations (v1)

| Risk | Mitigation |
|------|-----------|
| Malicious MP4 upload | Validate magic bytes, run ffprobe to verify codec before processing. Reject non-H.264/H.265. |
| Path traversal via job_id | job_id is server-generated UUIDv4 only. Never accept user-provided paths. |
| Denial of service (large files) | 10GB upload limit (nginx + app). Queue depth limit of 10. |
| GPU exhaustion | Single-concurrency worker. VRAM budget enforced. 30-min task timeout. |
| File system exhaustion | 7-day auto-cleanup. Disk space check before accepting uploads. |
| WebSocket abuse | Rate limit: max 1 connection per job_id per IP. Close idle connections after 1 hour. |

---

## Performance Budgets

| Metric | Target | Measurement |
|--------|--------|-------------|
| Upload to queue | < 5 seconds (for 1GB file, local network) | Server-side timer |
| SLAM stage (5-min 1080p) | 2-5 minutes | Stage timing |
| Cleanup stage | < 30 seconds | Stage timing |
| SpatialLM stage | 15-45 seconds | Stage timing |
| Export stage | < 15 seconds | Stage timing |
| **End-to-end (5-min video)** | **3-7 minutes** | Total pipeline |
| 3D viewer initial load | < 10 seconds (for 200MB .ply) | Browser performance API |
| 3D viewer frame rate | > 30 FPS | requestAnimationFrame measurement |
| API response (non-streaming) | < 200ms | Server-side timer |
| WebSocket latency | < 500ms from worker event to browser | Redis pub/sub + WS |

---

## Technology Stack

| Layer | Technology | Version | Purpose |
|-------|-----------|---------|---------|
| **Frontend** | React | 18+ | SPA framework |
| | TypeScript | 5+ | Type safety |
| | Tailwind CSS | 3+ | Styling |
| | Three.js | 0.170+ | 3D point cloud rendering |
| | @react-three/fiber | 8+ | React bindings for Three.js |
| | @react-three/drei | 9+ | Three.js helpers (OrbitControls, etc.) |
| | Vite | 5+ | Build tooling |
| **Backend** | Python | 3.11+ | Runtime |
| | FastAPI | 0.110+ | HTTP API + WebSocket |
| | Celery | 5.4+ | Distributed task queue |
| | Redis | 7+ | Message broker + pub/sub + caching |
| | Pydantic | 2+ | Request/response validation (already in CLI) |
| | uvicorn | 0.30+ | ASGI server |
| | python-multipart | 0.0.9+ | File upload handling |
| **Processing** | MASt3R-SLAM | — | Monocular SLAM (existing) |
| | Open3D | 0.18+ | Point cloud processing (existing) |
| | SpatialLM | 1.1 | Layout extraction (existing) |
| | PyTorch | 2.2+ | GPU inference runtime (existing) |
| | ezdxf | — | DXF export (existing) |
| | ifcopenshell | — | IFC export (existing) |
| **Infrastructure** | Docker | 24+ | Containerization |
| | Docker Compose | 2.24+ | Orchestration |
| | nginx | 1.25+ | Reverse proxy + static file serving |

---

## Out of Scope (v1)

- User authentication / multi-tenant isolation
- S3/cloud storage backend
- Horizontal GPU worker scaling
- Video recording within the browser (camera capture API)
- Real-time SLAM streaming (process video as it uploads)
- Multi-floor building support
- Model fine-tuning interface
- Payment / billing integration
- Mobile-responsive layout (desktop-first for v1)
- Automated GoPro settings detection from MP4 EXIF
