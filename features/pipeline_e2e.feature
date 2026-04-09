Feature: End-to-end GoPro to Floorplan Pipeline
  As a building surveyor
  I want to walk through a building with a GoPro
  And get a structured floorplan output
  So that I can skip manual measurement and CAD drafting

  Background:
    Given the pipeline CLI is installed with CUDA 12.1+
    And an RTX 4060 Ti 16GB GPU is available
    And MASt3R-SLAM checkpoints are downloaded
    And SpatialLM 0.5B model is downloaded

  # --- RED: These fail until pipeline exists ---

  @smoke @e2e
  Scenario: Process SpatialLM test scene end-to-end
    Given a pre-made point cloud from SpatialLM-Testset scene "scene_001"
    When I run the pipeline from stage 3 (cleanup → layout → export)
    Then the output directory contains "floorplan.svg"
    And the output directory contains "layout.txt"
    And the SVG file is valid XML with at least 1 <rect> or <line> element
    And the pipeline exits with code 0

  @smoke @e2e
  Scenario: Process sample MP4 through full pipeline
    Given a 1080p MP4 file "sample_room.mp4" of at least 30 seconds
    When I run the full pipeline with default settings
    Then a point cloud file "output.ply" is generated with >10000 points
    And a cleaned point cloud "cleaned_scaled.ply" is generated
    And a layout file "layout.txt" is generated with wall entries
    And a floorplan "floorplan.svg" is generated
    And total GPU memory never exceeded 14GB
    And total wall time is under 300 seconds

  @gpu @vram
  Scenario: VRAM stays within budget during SLAM
    Given a 1080p MP4 file "sample_room.mp4" of 60 seconds
    When I run MASt3R-SLAM with VRAM monitoring enabled
    Then peak VRAM usage is less than 13GB
    And mean VRAM usage is less than 10GB
    And no CUDA OOM errors occurred

  @gpu @vram
  Scenario: VRAM stays within budget during SpatialLM
    Given a cleaned point cloud with 500000 points
    When I run SpatialLM inference with VRAM monitoring enabled
    Then peak VRAM usage is less than 4GB
    And inference completes in under 60 seconds

  @accuracy @benchmark
  Scenario: Wall detection meets baseline on test set
    Given the SpatialLM-Testset with ground truth layouts
    When I run SpatialLM inference on all 107 test scenes
    And compute wall mIoU against ground truth
    Then the mean wall mIoU is at least 0.70
    And no individual scene has wall mIoU below 0.30

  @robustness
  Scenario: Pipeline handles SLAM tracking loss gracefully
    Given a 1080p MP4 with a 5-second segment of pure black frames at 00:15
    When I run the full pipeline
    Then the pipeline does not crash
    And the point cloud contains points from before and after the blackout
    And the CLI logs a warning about tracking loss
    And the exit code is 0 (degraded but successful)

  @robustness
  Scenario: Pipeline rejects unusable input
    Given a 1080p MP4 of a static scene with no camera motion
    When I run MASt3R-SLAM
    Then the pipeline exits with code 1
    And the error message contains "insufficient camera motion"
