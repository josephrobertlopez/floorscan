Feature: Point Cloud Cleanup and Scale Normalization
  Raw SLAM output needs outlier removal and metric scaling
  before SpatialLM can produce accurate layouts

  @unit @cleanup
  Scenario: Statistical outlier removal reduces noise
    Given a point cloud with 100000 points including 5% random outliers
    When I apply statistical outlier removal with nb_neighbors=20 std_ratio=2.0
    Then at least 90% of outlier points are removed
    And at least 95% of inlier points are preserved

  @unit @scaling
  Scenario: Scale normalization to metric units
    Given a point cloud where the Z-axis span is 500 arbitrary units
    And the actual ceiling height is 2.5 meters
    When I apply scale normalization with reference_height=2.5
    Then the Z-axis span of the output is 2.5 meters (±0.01)
    And all point coordinates are scaled proportionally

  @unit @scaling
  Scenario: Scale normalization handles inverted Z
    Given a point cloud where Z increases downward (min_z at ceiling)
    When I apply scale normalization with reference_height=2.5
    Then the output Z-axis span is still 2.5 meters
    And the orientation is corrected (Z increases upward)

  @integration @cleanup
  Scenario: Cleanup preserves color information
    Given a colored point cloud from MASt3R-SLAM output
    When I run the full cleanup pipeline
    Then the output point cloud has RGB color data
    And the color values are unchanged for preserved points

  @adversarial @cleanup
  Scenario: Cleanup handles degenerate point cloud
    Given a point cloud with only 50 points
    When I apply the cleanup pipeline
    Then the pipeline warns "insufficient point density"
    And returns the original points unchanged (no crash)

  @adversarial @cleanup
  Scenario: Cleanup handles single-plane point cloud
    Given a point cloud where all points lie on a single plane (Z variance < 0.01)
    When I apply scale normalization
    Then the pipeline warns "cannot determine ceiling height from flat point cloud"
    And exits with code 1
