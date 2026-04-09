Feature: Layout Export to Multiple Formats
  SpatialLM structured text must be parsed and exported
  to SVG, DXF, and IFC formats

  @unit @parser
  Scenario: Parse SpatialLM layout text into wall segments
    Given a SpatialLM output with 4 wall entries forming a rectangular room
    When I parse the layout text
    Then I get 4 wall objects with start_point, end_point, height, and thickness
    And the walls form a closed polygon (first wall connects to last)

  @unit @parser
  Scenario: Parse SpatialLM layout text with doors and windows
    Given a SpatialLM output with walls, 2 doors, and 3 windows
    When I parse the layout text
    Then I get wall objects with door/window cutouts at correct positions
    And each door has width and position along its parent wall
    And each window has width, height, and sill_height

  @unit @svg
  Scenario: Export floorplan as valid SVG
    Given a parsed layout with 4 walls, 1 door, 2 windows
    When I export to SVG format
    Then the output is valid XML
    And contains <line> or <rect> elements for walls
    And contains distinct visual indicators for doors vs windows
    And includes a scale bar element
    And the viewBox dimensions match the bounding box of the layout

  @unit @dxf
  Scenario: Export floorplan as valid DXF
    Given a parsed layout with 4 walls, 1 door, 2 windows
    When I export to DXF format
    Then the output is a valid DXF file (opens with ezdxf library)
    And walls are on layer "WALLS"
    And doors are on layer "DOORS"
    And windows are on layer "WINDOWS"
    And all coordinates are in meters

  @unit @ifc
  Scenario: Export floorplan as valid IFC
    Given a parsed layout with 4 walls, 1 door, 2 windows
    When I export to IFC 4.0 format
    Then the output is a valid IFC file (validates with ifcopenshell)
    And contains IfcWall entities for each wall
    And contains IfcDoor entities for each door
    And contains IfcWindow entities for each window

  @adversarial @parser
  Scenario: Parser handles malformed SpatialLM output
    Given a SpatialLM output with truncated text (model hit token limit)
    When I parse the layout text
    Then I get partial results for the walls that were fully specified
    And a warning lists the malformed entries that were skipped
    And the parser does not crash

  @adversarial @parser
  Scenario: Parser handles empty SpatialLM output
    Given a SpatialLM output that is an empty string
    When I parse the layout text
    Then the parser returns an empty layout with 0 walls
    And exits with code 1 and message "SpatialLM produced no layout"
