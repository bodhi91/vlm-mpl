"""
Tests for the geometry utilities.
"""

import pytest
from utils.geometry import (
    boxes_overlap,
    point_in_box,
    box_distance,
    transform_point,
    transform_orientation,
    calculate_center,
    calculate_area,
    get_horizontal_gap,
    get_vertical_gap,
)


class TestBoxesOverlap:
    """Tests for boxes_overlap function."""
    
    def test_overlapping_boxes(self):
        """Test detection of overlapping boxes."""
        box1 = {"llx": 0, "lly": 0, "width": 100, "height": 100}
        box2 = {"llx": 50, "lly": 50, "width": 100, "height": 100}
        
        assert boxes_overlap(box1, box2) is True
    
    def test_non_overlapping_boxes_horizontal(self):
        """Test non-overlapping boxes horizontally separated."""
        box1 = {"llx": 0, "lly": 0, "width": 100, "height": 100}
        box2 = {"llx": 150, "lly": 0, "width": 100, "height": 100}
        
        assert boxes_overlap(box1, box2) is False
    
    def test_non_overlapping_boxes_vertical(self):
        """Test non-overlapping boxes vertically separated."""
        box1 = {"llx": 0, "lly": 0, "width": 100, "height": 100}
        box2 = {"llx": 0, "lly": 150, "width": 100, "height": 100}
        
        assert boxes_overlap(box1, box2) is False
    
    def test_touching_boxes(self):
        """Test boxes that touch but don't overlap."""
        box1 = {"llx": 0, "lly": 0, "width": 100, "height": 100}
        box2 = {"llx": 100, "lly": 0, "width": 100, "height": 100}
        
        assert boxes_overlap(box1, box2) is False
    
    def test_overlap_with_tolerance(self):
        """Test overlap detection with tolerance."""
        box1 = {"llx": 0, "lly": 0, "width": 100, "height": 100}
        box2 = {"llx": 99, "lly": 0, "width": 100, "height": 100}
        
        # Overlaps by 1 unit
        assert boxes_overlap(box1, box2) is True
        
        # With tolerance of 2, they don't "overlap"
        assert boxes_overlap(box1, box2, tolerance=2) is False


class TestPointInBox:
    """Tests for point_in_box function."""
    
    def test_point_inside(self):
        """Test point inside box."""
        box = {"llx": 0, "lly": 0, "urx": 100, "ury": 100}
        
        assert point_in_box(50, 50, box) is True
    
    def test_point_outside(self):
        """Test point outside box."""
        box = {"llx": 0, "lly": 0, "urx": 100, "ury": 100}
        
        assert point_in_box(150, 50, box) is False
    
    def test_point_on_edge(self):
        """Test point on box edge."""
        box = {"llx": 0, "lly": 0, "urx": 100, "ury": 100}
        
        assert point_in_box(0, 50, box) is True
        assert point_in_box(100, 100, box) is True
    
    def test_with_width_height(self):
        """Test with width/height format."""
        box = {"llx": 0, "lly": 0, "width": 100, "height": 100}
        
        assert point_in_box(50, 50, box) is True
        assert point_in_box(150, 50, box) is False


class TestTransformOrientation:
    """Tests for transform_orientation function."""
    
    def test_mirror_y_transforms(self):
        """Test mirror Y transforms."""
        assert transform_orientation("R0", "mirror_y") == "MY"
        assert transform_orientation("MY", "mirror_y") == "R0"
        assert transform_orientation("MX", "mirror_y") == "R180"
        assert transform_orientation("R180", "mirror_y") == "MX"
    
    def test_mirror_x_transforms(self):
        """Test mirror X transforms."""
        assert transform_orientation("R0", "mirror_x") == "MX"
        assert transform_orientation("MX", "mirror_x") == "R0"
        assert transform_orientation("MY", "mirror_x") == "R180"
        assert transform_orientation("R180", "mirror_x") == "MY"
    
    def test_rotate_180_transforms(self):
        """Test 180 degree rotation transforms."""
        assert transform_orientation("R0", "rotate_180") == "R180"
        assert transform_orientation("R180", "rotate_180") == "R0"
        assert transform_orientation("MX", "rotate_180") == "MY"
        assert transform_orientation("MY", "rotate_180") == "MX"
    
    def test_copy_transform(self):
        """Test copy (identity) transform."""
        assert transform_orientation("R0", "copy") == "R0"
        assert transform_orientation("MY", "copy") == "MY"


class TestCalculateCenter:
    """Tests for calculate_center function."""
    
    def test_with_urx_ury(self):
        """Test with urx/ury format."""
        box = {"llx": 0, "lly": 0, "urx": 100, "ury": 100}
        cx, cy = calculate_center(box)
        
        assert cx == 50
        assert cy == 50
    
    def test_with_width_height(self):
        """Test with width/height format."""
        box = {"llx": 10, "lly": 20, "width": 100, "height": 80}
        cx, cy = calculate_center(box)
        
        assert cx == 60
        assert cy == 60


class TestCalculateArea:
    """Tests for calculate_area function."""
    
    def test_with_width_height(self):
        """Test with width/height format."""
        box = {"width": 100, "height": 50}
        assert calculate_area(box) == 5000
    
    def test_with_coordinates(self):
        """Test with llx/lly/urx/ury format."""
        box = {"llx": 0, "lly": 0, "urx": 100, "ury": 50}
        assert calculate_area(box) == 5000


class TestGapFunctions:
    """Tests for gap calculation functions."""
    
    def test_horizontal_gap(self):
        """Test horizontal gap calculation."""
        m1 = {"llx": 0, "lly": 0, "width": 100, "height": 50}
        m2 = {"llx": 120, "lly": 0, "width": 100, "height": 50}
        
        assert get_horizontal_gap(m1, m2) == 20
    
    def test_vertical_gap(self):
        """Test vertical gap calculation."""
        m1 = {"llx": 0, "lly": 0, "width": 100, "height": 50}
        m2 = {"llx": 0, "lly": 70, "width": 100, "height": 50}
        
        assert get_vertical_gap(m1, m2) == 20
    
    def test_overlapping_gap(self):
        """Test gap with overlapping macros."""
        m1 = {"llx": 0, "lly": 0, "width": 100, "height": 50}
        m2 = {"llx": 90, "lly": 0, "width": 100, "height": 50}
        
        assert get_horizontal_gap(m1, m2) == -10
