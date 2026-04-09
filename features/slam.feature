Feature: MASt3R-SLAM Point Cloud Generation
  Monocular RGB video → dense 3D point cloud with camera poses

  @integration @slam
  Scenario: SLAM produces point cloud from GoPro video
    Given a GoPro 1080p MP4 of a single room, 60 seconds, slow pan
    When I run MASt3R-SLAM with default config
    Then a .ply file is generated
    And the point cloud has at least 50000 points
    And the point cloud has RGB color data
    And camera poses are saved alongside the point cloud

  @integration @slam
  Scenario: SLAM with GoPro intrinsics improves accuracy
    Given a GoPro 1080p MP4 of a single room, 60 seconds
    And GoPro intrinsics file with fx=1105 fy=1105 cx=960 cy=540
    When I run MASt3R-SLAM with the intrinsics file
    Then the point cloud has less reprojection error than without intrinsics
    And the point cloud has at least 50000 points

  @integration @slam @fallback
  Scenario: SLAM3R fallback when MASt3R-SLAM OOMs
    Given a GoPro 4K MP4 that causes MASt3R-SLAM to OOM on 16GB
    When the pipeline detects CUDA OOM
    Then it automatically falls back to SLAM3R
    And logs "MASt3R-SLAM OOM, falling back to SLAM3R"
    And produces a valid point cloud (may be less dense)

  @adversarial @slam
  Scenario: SLAM handles rapid camera motion
    Given a GoPro MP4 where camera rotates 360 degrees in 2 seconds
    When I run MASt3R-SLAM
    Then tracking is lost during the fast rotation
    And the pipeline logs frames where tracking was lost
    And the output point cloud excludes the lost-tracking segment
    And remaining segments are still usable (>1000 points each)

  @adversarial @slam
  Scenario: SLAM handles featureless corridor
    Given a GoPro MP4 of a white hallway with no visual features for 10 seconds
    When I run MASt3R-SLAM
    Then tracking degrades during the featureless segment
    And the pipeline warns "low feature count" for affected frames
    And does not produce hallucinated geometry for the featureless segment

  @performance @slam
  Scenario: SLAM throughput meets target
    Given a 1080p MP4 at 30fps, subsampled to 10fps
    When I run MASt3R-SLAM on RTX 4060 Ti 16GB
    Then processing speed is at least 5 FPS (2x slower than realtime at 10fps input)
    And total time for 300 input frames is under 120 seconds
