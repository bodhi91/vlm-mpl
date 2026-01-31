"""
Configuration management for the Multi-Agent Macro Placement Framework.

Handles loading, validation, and access to configuration parameters.
"""

import yaml
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
import logging

logger = logging.getLogger(__name__)


@dataclass
class WorkflowConfig:
    """Workflow-related configuration."""
    max_group_iterations: int = 5
    max_macro_iterations: int = 10
    max_total_iterations: int = 50


@dataclass
class ConstraintConfig:
    """Placement constraint configuration."""
    io_keepout_min: float = 20.0  # μm
    io_keepout_max: float = 30.0  # μm
    channel_width: float = 20.0   # μm
    high_fanout_threshold: int = 100
    boundary_margin: float = 20.0  # μm


@dataclass
class StackingConfig:
    """Macro stacking rules configuration."""
    vertical_same_width_gap: float = 0.0
    horizontal_back_to_back_gap: float = 0.0
    inter_stack_channel: float = 20.0


@dataclass
class OrientationConfig:
    """Orientation rules configuration."""
    valid_orientations: List[str] = field(
        default_factory=lambda: ["R0", "MX", "MY", "R180"]
    )
    back_to_back_pairs: List[List[str]] = field(
        default_factory=lambda: [["R0", "MY"], ["MX", "R180"]]
    )


@dataclass
class TransformConfig:
    """Transformation rules for similar groups."""
    mirror_y: Dict[str, str] = field(default_factory=lambda: {
        "R0": "MY", "MY": "R0", "MX": "R180", "R180": "MX"
    })
    mirror_x: Dict[str, str] = field(default_factory=lambda: {
        "R0": "MX", "MX": "R0", "MY": "R180", "R180": "MY"
    })
    rotate_180: Dict[str, str] = field(default_factory=lambda: {
        "R0": "R180", "R180": "R0", "MX": "MY", "MY": "MX"
    })


@dataclass
class ClaudeConfig:
    """Claude CLI configuration."""
    timeout: int = 600
    output_format: str = "text"
    model: Optional[str] = None


@dataclass
class VisualizationConfig:
    """Visualization configuration."""
    dpi: int = 150
    figure_size: tuple = (14, 14)
    macro_figure_size: tuple = (16, 16)
    group_colors: List[str] = field(default_factory=lambda: [
        "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728",
        "#9467bd", "#8c564b", "#e377c2", "#7f7f7f",
        "#bcbd22", "#17becf"
    ])


class Config:
    """
    Main configuration class for the framework.
    
    Handles loading configuration from YAML files and provides
    typed access to configuration parameters.
    """
    
    DEFAULT_CONFIG_PATH = Path(__file__).parent.parent / "config" / "default_config.yaml"
    
    def __init__(self, config_path: Optional[Path] = None):
        """
        Initialize configuration.
        
        Args:
            config_path: Optional path to configuration file.
                        Uses default if not provided.
        """
        self.config_path = config_path or self.DEFAULT_CONFIG_PATH
        self._raw_config: Dict[str, Any] = {}
        
        # Initialize sub-configs with defaults
        self.workflow = WorkflowConfig()
        self.constraints = ConstraintConfig()
        self.stacking = StackingConfig()
        self.orientations = OrientationConfig()
        self.transforms = TransformConfig()
        self.claude = ClaudeConfig()
        self.visualization = VisualizationConfig()
        
        # Load config if file exists
        if self.config_path.exists():
            self.load(self.config_path)
        else:
            logger.info(f"Config file not found at {self.config_path}, using defaults")
    
    def load(self, config_path: Path) -> None:
        """
        Load configuration from a YAML file.
        
        Args:
            config_path: Path to the YAML configuration file
        """
        try:
            with open(config_path) as f:
                self._raw_config = yaml.safe_load(f) or {}
            logger.info(f"Loaded configuration from {config_path}")
            self._apply_config()
        except Exception as e:
            logger.error(f"Failed to load config from {config_path}: {e}")
            raise
    
    def _apply_config(self) -> None:
        """Apply loaded configuration to typed config objects."""
        
        # Workflow config
        if "workflow" in self._raw_config:
            wf = self._raw_config["workflow"]
            self.workflow = WorkflowConfig(
                max_group_iterations=wf.get("max_group_iterations", 5),
                max_macro_iterations=wf.get("max_macro_iterations", 10),
                max_total_iterations=wf.get("max_total_iterations", 50)
            )
        
        # Constraints config
        if "constraints" in self._raw_config:
            c = self._raw_config["constraints"]
            self.constraints = ConstraintConfig(
                io_keepout_min=c.get("io_keepout_min", 20.0),
                io_keepout_max=c.get("io_keepout_max", 30.0),
                channel_width=c.get("channel_width", 20.0),
                high_fanout_threshold=c.get("high_fanout_threshold", 100),
                boundary_margin=c.get("boundary_margin", 20.0)
            )
        
        # Stacking config
        if "stacking" in self._raw_config:
            s = self._raw_config["stacking"]
            self.stacking = StackingConfig(
                vertical_same_width_gap=s.get("vertical_same_width_gap", 0.0),
                horizontal_back_to_back_gap=s.get("horizontal_back_to_back_gap", 0.0),
                inter_stack_channel=s.get("inter_stack_channel", 20.0)
            )
        
        # Orientation config
        if "orientations" in self._raw_config:
            o = self._raw_config["orientations"]
            self.orientations = OrientationConfig(
                valid_orientations=o.get("valid", ["R0", "MX", "MY", "R180"]),
                back_to_back_pairs=o.get("back_to_back_pairs", [["R0", "MY"], ["MX", "R180"]])
            )
        
        # Transform config
        if "transforms" in self._raw_config:
            t = self._raw_config["transforms"]
            self.transforms = TransformConfig(
                mirror_y=t.get("mirror_y", self.transforms.mirror_y),
                mirror_x=t.get("mirror_x", self.transforms.mirror_x),
                rotate_180=t.get("rotate_180", self.transforms.rotate_180)
            )
        
        # Claude config
        if "claude" in self._raw_config:
            cl = self._raw_config["claude"]
            self.claude = ClaudeConfig(
                timeout=cl.get("timeout", 1800),  # 30 minutes default
                output_format=cl.get("output_format", "text"),
                model=cl.get("model")
            )
        
        # Visualization config
        if "visualization" in self._raw_config:
            v = self._raw_config["visualization"]
            self.visualization = VisualizationConfig(
                dpi=v.get("dpi", 150),
                figure_size=tuple(v.get("figure_size", [14, 14])),
                macro_figure_size=tuple(v.get("macro_figure_size", [16, 16])),
                group_colors=v.get("group_colors", self.visualization.group_colors)
            )
    
    def get_transform(self, transform_type: str, orientation: str) -> str:
        """
        Get the transformed orientation.
        
        Args:
            transform_type: Type of transform (mirror_y, mirror_x, rotate_180)
            orientation: Original orientation
        
        Returns:
            Transformed orientation
        """
        transform_map = {
            "mirror_y": self.transforms.mirror_y,
            "mirror_x": self.transforms.mirror_x,
            "rotate_180": self.transforms.rotate_180
        }
        
        if transform_type not in transform_map:
            raise ValueError(f"Unknown transform type: {transform_type}")
        
        return transform_map[transform_type].get(orientation, orientation)
    
    def is_valid_orientation(self, orientation: str) -> bool:
        """Check if an orientation is valid."""
        return orientation in self.orientations.valid_orientations
    
    def is_back_to_back_pair(self, orient1: str, orient2: str) -> bool:
        """Check if two orientations form a valid back-to-back pair."""
        for pair in self.orientations.back_to_back_pairs:
            if (orient1 in pair and orient2 in pair and orient1 != orient2):
                return True
        return False
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            "workflow": {
                "max_group_iterations": self.workflow.max_group_iterations,
                "max_macro_iterations": self.workflow.max_macro_iterations,
                "max_total_iterations": self.workflow.max_total_iterations
            },
            "constraints": {
                "io_keepout_min": self.constraints.io_keepout_min,
                "io_keepout_max": self.constraints.io_keepout_max,
                "channel_width": self.constraints.channel_width,
                "high_fanout_threshold": self.constraints.high_fanout_threshold,
                "boundary_margin": self.constraints.boundary_margin
            },
            "stacking": {
                "vertical_same_width_gap": self.stacking.vertical_same_width_gap,
                "horizontal_back_to_back_gap": self.stacking.horizontal_back_to_back_gap,
                "inter_stack_channel": self.stacking.inter_stack_channel
            },
            "claude": {
                "timeout": self.claude.timeout,
                "output_format": self.claude.output_format,
                "model": self.claude.model
            }
        }
    
    def save(self, path: Path) -> None:
        """Save configuration to a YAML file."""
        with open(path, "w") as f:
            yaml.dump(self.to_dict(), f, default_flow_style=False)
        logger.info(f"Configuration saved to {path}")
