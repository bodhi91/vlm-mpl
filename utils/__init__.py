"""
Utilities module for the Multi-Agent Macro Placement Framework.

This module contains utility functions and helpers:
- geometry: Geometric calculations for placement
- visualization: Matplotlib helpers for visualization
- tcl_generator: TCL script generation utilities
- csv_parser: CSV parsing utilities
"""

from utils.geometry import (
    boxes_overlap,
    point_in_box,
    box_distance,
    transform_point,
    transform_orientation,
)
from utils.tcl_generator import generate_tcl_script

__all__ = [
    "boxes_overlap",
    "point_in_box",
    "box_distance",
    "transform_point",
    "transform_orientation",
    "generate_tcl_script",
]
