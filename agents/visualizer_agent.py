"""
Visualizer Agent for the Multi-Agent Macro Placement Framework.

Generates visualization images for placement analysis.
"""

from typing import Dict, Any, List, Optional
from pathlib import Path
import logging

import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.lines import Line2D
import numpy as np

from agents.base_agent import BaseAgent
from core.state_manager import StateManager
from core.claude_interface import ClaudeInterface
from core.config import Config

logger = logging.getLogger(__name__)

# Use non-interactive backend
plt.switch_backend('Agg')


class VisualizerAgent(BaseAgent):
    """
    Generates visualization images for placement analysis.
    
    Handles:
    - Group placement visualization with flylines
    - Macro placement visualization with detailed layout
    - Color coding by group
    - IO pin markers
    - Channel and boundary indication
    """
    
    def __init__(
        self,
        state_manager: StateManager,
        claude: ClaudeInterface,
        config: Config
    ):
        """Initialize the visualizer agent."""
        super().__init__(
            name="visualizer",
            state_manager=state_manager,
            claude=claude,
            config=config
        )
        self.colors = config.visualization.group_colors
    
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute the visualization task.
        
        Args:
            context: Contains 'type' (group/macro) and 'iteration' number
        
        Returns:
            Result with 'success' key and output path
        """
        viz_type = context.get("type", "macro")
        iteration = context.get("iteration", 1)
        
        self.log_action(f"visualize_{viz_type}_start", "started", {"iteration": iteration})
        
        try:
            if viz_type == "group":
                output_path = self._generate_group_visualization(iteration)
            else:
                output_path = self._generate_macro_visualization(iteration)
            
            self.log_action(f"visualize_{viz_type}_complete", "success", {
                "iteration": iteration,
                "output_path": str(output_path)
            })
            
            return {
                "success": True,
                "output_path": str(output_path)
            }
            
        except Exception as e:
            logger.error(f"Visualization failed: {e}")
            self.log_action(f"visualize_{viz_type}_complete", "failed", {"error": str(e)})
            return {"success": False, "error": str(e)}
    
    def _generate_group_visualization(self, iteration: int) -> Path:
        """Generate group placement visualization with flylines."""
        
        # Load data
        design_analysis = self.load_design_analysis()
        group_placements = self.load_group_placements()
        connectivity_data = self.state_manager.load_json("group_connectivity.json")
        
        core = design_analysis.get("core_boundary", {})
        placements = group_placements.get("placements", [])
        io_pins = design_analysis.get("io_pins", [])
        connectivity = connectivity_data.get("group_connectivity", {})
        
        # Create figure
        fig_size = self.config.visualization.figure_size
        fig, ax = plt.subplots(1, 1, figsize=fig_size)
        
        # Draw core boundary
        self._draw_core_boundary(ax, core)
        
        # Draw group bounding boxes
        group_centers = {}
        for i, placement in enumerate(placements):
            color = self.colors[i % len(self.colors)]
            self._draw_group_box(ax, placement, color)
            
            # Calculate center for flylines
            cx = (placement["llx"] + placement["urx"]) / 2
            cy = (placement["lly"] + placement["ury"]) / 2
            group_centers[placement["id"]] = (cx, cy)
        
        # Draw flylines
        self._draw_flylines(ax, group_centers, connectivity)
        
        # Draw IO pins
        self._draw_io_pins(ax, io_pins)
        
        # Formatting
        self._format_axes(ax, core, f"Group Placement - Iteration {iteration}")
        
        # Create legend
        self._create_group_legend(ax, placements)
        
        # Save
        output_path = self.state_manager.get_visualization_path("group", iteration)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        plt.tight_layout()
        plt.savefig(output_path, dpi=self.config.visualization.dpi, bbox_inches='tight')
        plt.close(fig)
        
        logger.info(f"Group visualization saved to {output_path}")
        return output_path
    
    def _generate_macro_visualization(self, iteration: int) -> Path:
        """Generate macro placement visualization."""
        
        # Load data
        design_analysis = self.load_design_analysis()
        macro_placements = self.load_macro_placements()
        group_placements = self.load_group_placements()
        
        core = design_analysis.get("core_boundary", {})
        placements = macro_placements.get("placements", [])
        group_boxes = group_placements.get("placements", [])
        io_pins = design_analysis.get("io_pins", [])
        
        # Create color mapping for groups
        unique_groups = list(set(p.get("group_id", "unknown") for p in placements))
        group_colors = {g: self.colors[i % len(self.colors)] for i, g in enumerate(unique_groups)}
        
        # Create figure
        fig_size = self.config.visualization.macro_figure_size
        fig, ax = plt.subplots(1, 1, figsize=fig_size)
        
        # Draw core boundary
        self._draw_core_boundary(ax, core)
        
        # Draw group boundaries (dashed)
        for gbox in group_boxes:
            self._draw_group_box(ax, gbox, 'gray', alpha=0.2, linestyle='--')
        
        # Draw macros
        for placement in placements:
            color = group_colors.get(placement.get("group_id"), 'gray')
            self._draw_macro(ax, placement, color)
        
        # Draw IO pins
        self._draw_io_pins(ax, io_pins)
        
        # Formatting
        self._format_axes(ax, core, f"Macro Placement - Iteration {iteration}")
        
        # Create legend
        self._create_macro_legend(ax, group_colors)
        
        # Save
        output_path = self.state_manager.get_visualization_path("macro", iteration)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        plt.tight_layout()
        plt.savefig(output_path, dpi=self.config.visualization.dpi, bbox_inches='tight')
        plt.close(fig)
        
        logger.info(f"Macro visualization saved to {output_path}")
        return output_path
    
    def _draw_core_boundary(self, ax, core: Dict) -> None:
        """Draw the core boundary."""
        if not core:
            return
        
        width = core.get("urx", 0) - core.get("llx", 0)
        height = core.get("ury", 0) - core.get("lly", 0)
        
        rect = patches.Rectangle(
            (core.get("llx", 0), core.get("lly", 0)),
            width, height,
            linewidth=3, edgecolor='black', facecolor='none'
        )
        ax.add_patch(rect)
    
    def _draw_group_box(
        self,
        ax,
        placement: Dict,
        color: str,
        alpha: float = 0.3,
        linestyle: str = '--'
    ) -> None:
        """Draw a group bounding box."""
        width = placement.get("urx", 0) - placement.get("llx", 0)
        height = placement.get("ury", 0) - placement.get("lly", 0)
        
        rect = patches.Rectangle(
            (placement.get("llx", 0), placement.get("lly", 0)),
            width, height,
            linewidth=2, edgecolor=color, facecolor=color,
            alpha=alpha, linestyle=linestyle
        )
        ax.add_patch(rect)
        
        # Add label at center
        cx = (placement.get("llx", 0) + placement.get("urx", 0)) / 2
        cy = (placement.get("lly", 0) + placement.get("ury", 0)) / 2
        
        # Shorten group ID for display
        group_id = placement.get("id", "")
        short_id = group_id.split("_")[-1] if "_" in group_id else group_id
        
        ax.annotate(
            short_id, (cx, cy),
            ha='center', va='center', fontsize=8, fontweight='bold',
            color='black'
        )
    
    def _draw_macro(self, ax, placement: Dict, color: str) -> None:
        """Draw a macro rectangle."""
        rect = patches.Rectangle(
            (placement.get("llx", 0), placement.get("lly", 0)),
            placement.get("width", 0), placement.get("height", 0),
            linewidth=0.5, edgecolor='black', facecolor=color,
            alpha=0.7
        )
        ax.add_patch(rect)
        
        # Add orientation indicator
        cx = placement.get("llx", 0) + placement.get("width", 0) / 2
        cy = placement.get("lly", 0) + placement.get("height", 0) / 2
        
        orient = placement.get("orientation", "R0")
        
        # Draw small arrow indicating pin direction
        arrow_len = min(placement.get("width", 0), placement.get("height", 0)) * 0.3
        if orient == "R0":
            dx, dy = -arrow_len, 0
        elif orient == "MY":
            dx, dy = arrow_len, 0
        elif orient == "MX":
            dx, dy = -arrow_len, 0
        else:  # R180
            dx, dy = arrow_len, 0
        
        ax.annotate(
            '', xy=(cx + dx, cy + dy), xytext=(cx, cy),
            arrowprops=dict(arrowstyle='->', color='white', lw=0.5)
        )
    
    def _draw_flylines(
        self,
        ax,
        group_centers: Dict[str, tuple],
        connectivity: Dict[str, Dict[str, int]]
    ) -> None:
        """Draw flylines between connected groups."""
        if not connectivity:
            return
        
        # Find max weight for normalization
        max_weight = max(
            (weight for conns in connectivity.values() for weight in conns.values()),
            default=1
        )
        
        drawn = set()  # Track drawn connections to avoid duplicates
        
        for g1, connections in connectivity.items():
            for g2, weight in connections.items():
                # Skip if already drawn or same group
                conn_key = tuple(sorted([g1, g2]))
                if conn_key in drawn or g1 == g2:
                    continue
                drawn.add(conn_key)
                
                if g1 in group_centers and g2 in group_centers:
                    x1, y1 = group_centers[g1]
                    x2, y2 = group_centers[g2]
                    
                    # Line thickness proportional to weight
                    linewidth = 1 + (weight / max_weight) * 4
                    
                    ax.plot(
                        [x1, x2], [y1, y2],
                        color='red', linewidth=linewidth, alpha=0.5
                    )
                    
                    # Weight label at midpoint
                    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
                    ax.annotate(
                        str(weight), (mx, my),
                        fontsize=7, color='red',
                        bbox=dict(boxstyle='round', facecolor='white', alpha=0.7)
                    )
    
    def _draw_io_pins(self, ax, io_pins: List[Dict]) -> None:
        """Draw IO pins."""
        for pin in io_pins:
            ax.plot(
                pin.get("x", 0), pin.get("y", 0),
                'g^', markersize=3
            )
    
    def _format_axes(self, ax, core: Dict, title: str) -> None:
        """Format the axes."""
        margin = 100
        ax.set_xlim(
            core.get("llx", 0) - margin,
            core.get("urx", 0) + margin
        )
        ax.set_ylim(
            core.get("lly", 0) - margin,
            core.get("ury", 0) + margin
        )
        ax.set_aspect('equal')
        ax.set_title(title, fontsize=14)
        ax.set_xlabel("X (μm)")
        ax.set_ylabel("Y (μm)")
        ax.grid(True, alpha=0.3)
    
    def _create_group_legend(self, ax, placements: List[Dict]) -> None:
        """Create legend for group visualization."""
        legend_elements = []
        for i, placement in enumerate(placements[:10]):  # Limit to 10
            color = self.colors[i % len(self.colors)]
            legend_elements.append(
                patches.Patch(
                    facecolor=color, edgecolor='black',
                    label=placement.get("id", "Unknown")[:20]
                )
            )
        
        if legend_elements:
            ax.legend(
                handles=legend_elements,
                loc='upper left', bbox_to_anchor=(1.02, 1),
                fontsize=8
            )
    
    def _create_macro_legend(self, ax, group_colors: Dict[str, str]) -> None:
        """Create legend for macro visualization."""
        legend_elements = []
        for i, (group, color) in enumerate(list(group_colors.items())[:10]):
            legend_elements.append(
                patches.Patch(
                    facecolor=color, edgecolor='black',
                    label=group[:20]
                )
            )
        
        if legend_elements:
            ax.legend(
                handles=legend_elements,
                loc='upper left', bbox_to_anchor=(1.02, 1),
                fontsize=8
            )
