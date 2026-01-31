"""
Geometry utilities for the Multi-Agent Macro Placement Framework.

Provides geometric calculations for placement operations.
"""

from typing import Dict, Tuple, Optional
import math


def boxes_overlap(
    box1: Dict[str, float],
    box2: Dict[str, float],
    tolerance: float = 0.0
) -> bool:
    """
    Check if two boxes overlap.
    
    Args:
        box1: First box with llx, lly, width, height
        box2: Second box with llx, lly, width, height
        tolerance: Overlap tolerance (positive = allow some overlap)
    
    Returns:
        True if boxes overlap
    """
    x1_min = box1.get("llx", 0)
    y1_min = box1.get("lly", 0)
    x1_max = x1_min + box1.get("width", 0)
    y1_max = y1_min + box1.get("height", 0)
    
    x2_min = box2.get("llx", 0)
    y2_min = box2.get("lly", 0)
    x2_max = x2_min + box2.get("width", 0)
    y2_max = y2_min + box2.get("height", 0)
    
    # Check for non-overlap with tolerance
    if x1_max <= x2_min + tolerance or x2_max <= x1_min + tolerance:
        return False
    if y1_max <= y2_min + tolerance or y2_max <= y1_min + tolerance:
        return False
    
    return True


def point_in_box(
    x: float,
    y: float,
    box: Dict[str, float]
) -> bool:
    """
    Check if a point is inside a box.
    
    Args:
        x: X coordinate
        y: Y coordinate
        box: Box with llx, lly, urx, ury or llx, lly, width, height
    
    Returns:
        True if point is inside box
    """
    llx = box.get("llx", 0)
    lly = box.get("lly", 0)
    
    if "urx" in box:
        urx = box["urx"]
        ury = box["ury"]
    else:
        urx = llx + box.get("width", 0)
        ury = lly + box.get("height", 0)
    
    return llx <= x <= urx and lly <= y <= ury


def box_distance(
    box1: Dict[str, float],
    box2: Dict[str, float]
) -> float:
    """
    Calculate the minimum distance between two boxes.
    
    Args:
        box1: First box
        box2: Second box
    
    Returns:
        Minimum distance (0 if overlapping)
    """
    x1_min = box1.get("llx", 0)
    y1_min = box1.get("lly", 0)
    x1_max = x1_min + box1.get("width", 0)
    y1_max = y1_min + box1.get("height", 0)
    
    x2_min = box2.get("llx", 0)
    y2_min = box2.get("lly", 0)
    x2_max = x2_min + box2.get("width", 0)
    y2_max = y2_min + box2.get("height", 0)
    
    # Calculate gaps
    dx = max(x1_min - x2_max, x2_min - x1_max, 0)
    dy = max(y1_min - y2_max, y2_min - y1_max, 0)
    
    return math.sqrt(dx**2 + dy**2)


def transform_point(
    x: float,
    y: float,
    width: float,
    height: float,
    ref_center: Tuple[float, float],
    target_center: Tuple[float, float],
    transform: str
) -> Tuple[float, float]:
    """
    Transform a point from reference to target using the specified transform.
    
    Args:
        x: X coordinate (lower-left corner)
        y: Y coordinate (lower-left corner)
        width: Width of the object
        height: Height of the object
        ref_center: Reference bounding box center
        target_center: Target bounding box center
        transform: Transform type (mirror_y, mirror_x, rotate_180, copy)
    
    Returns:
        Transformed (x, y) coordinates
    """
    ref_cx, ref_cy = ref_center
    target_cx, target_cy = target_center
    
    # Get relative position from reference center
    rel_x = x - ref_cx
    rel_y = y - ref_cy
    
    # Apply transformation
    if transform == "mirror_y":
        new_rel_x = -rel_x - width
        new_rel_y = rel_y
    elif transform == "mirror_x":
        new_rel_x = rel_x
        new_rel_y = -rel_y - height
    elif transform == "rotate_180":
        new_rel_x = -rel_x - width
        new_rel_y = -rel_y - height
    else:  # copy
        new_rel_x = rel_x
        new_rel_y = rel_y
    
    # Calculate absolute position
    new_x = target_cx + new_rel_x
    new_y = target_cy + new_rel_y
    
    return new_x, new_y


def transform_orientation(orientation: str, transform: str) -> str:
    """
    Transform an orientation based on the transform type.
    
    Args:
        orientation: Original orientation (R0, MX, MY, R180)
        transform: Transform type (mirror_y, mirror_x, rotate_180, copy)
    
    Returns:
        Transformed orientation
    """
    transforms = {
        "mirror_y": {"R0": "MY", "MY": "R0", "MX": "R180", "R180": "MX"},
        "mirror_x": {"R0": "MX", "MX": "R0", "MY": "R180", "R180": "MY"},
        "rotate_180": {"R0": "R180", "R180": "R0", "MX": "MY", "MY": "MX"},
        "copy": {"R0": "R0", "MX": "MX", "MY": "MY", "R180": "R180"}
    }
    
    if transform in transforms and orientation in transforms[transform]:
        return transforms[transform][orientation]
    
    return orientation


def calculate_center(box: Dict[str, float]) -> Tuple[float, float]:
    """
    Calculate the center of a bounding box.
    
    Args:
        box: Box with llx, lly and either urx, ury or width, height
    
    Returns:
        (center_x, center_y)
    """
    llx = box.get("llx", 0)
    lly = box.get("lly", 0)
    
    if "urx" in box:
        urx = box["urx"]
        ury = box["ury"]
    else:
        urx = llx + box.get("width", 0)
        ury = lly + box.get("height", 0)
    
    return (llx + urx) / 2, (lly + ury) / 2


def calculate_area(box: Dict[str, float]) -> float:
    """
    Calculate the area of a bounding box.
    
    Args:
        box: Box with either (urx, ury) or (width, height)
    
    Returns:
        Area in square units
    """
    if "width" in box and "height" in box:
        return box["width"] * box["height"]
    
    if "urx" in box and "llx" in box:
        width = box["urx"] - box["llx"]
        height = box.get("ury", 0) - box.get("lly", 0)
        return width * height
    
    return 0


def get_horizontal_gap(macro1: Dict, macro2: Dict) -> float:
    """
    Calculate horizontal gap between two macros.
    
    Args:
        macro1: First macro (should be to the left)
        macro2: Second macro (should be to the right)
    
    Returns:
        Gap in microns (negative if overlapping)
    """
    m1_right = macro1["llx"] + macro1["width"]
    m2_left = macro2["llx"]
    return m2_left - m1_right


def get_vertical_gap(macro1: Dict, macro2: Dict) -> float:
    """
    Calculate vertical gap between two macros.
    
    Args:
        macro1: First macro (should be below)
        macro2: Second macro (should be above)
    
    Returns:
        Gap in microns (negative if overlapping)
    """
    m1_top = macro1["lly"] + macro1["height"]
    m2_bottom = macro2["lly"]
    return m2_bottom - m1_top
