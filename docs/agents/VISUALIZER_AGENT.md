# Visualizer Agent

## Overview

The `VisualizerAgent` generates annotated PNG images of placement results for visual review by the Critic Agent. It uses matplotlib to create professional visualizations that highlight key design aspects.

**Source File**: `agents/visualizer_agent.py`

---

## Responsibilities

1. **Group Visualization** - Render group bounding boxes with labels
2. **Macro Visualization** - Render individual macro positions with orientations
3. **Flyline Rendering** - Draw connectivity between groups
4. **IO Annotation** - Mark IO pin locations with edge indicators
5. **Overlap Highlighting** - Visually indicate overlapping regions
6. **Legend Generation** - Create informative legends

---

## Visualization Types

### Group Placement Visualization

```
┌───────────────────────────────────────────────────────────────┐
│ ┌─────────────────────────────────────────────────────────┐   │
│ │                    Core Boundary                        │   │
│ │  ┌──────────────┐  ┌──────────────┐                    │   │
│ │  │ y_1__x_1_    │  │ y_1__x_0_    │                    │   │
│ │  │ dcache_data  │  │ dcache_data  │                    │   │
│ │  │   (blue)     │  │   (orange)   │                    │   │
│ │  └──────────────┘  └──────────────┘                    │   │
│ │          ╲              ╱                              │   │
│ │           ╲  20 nets   ╱  ← Flylines                   │   │
│ │            ╲          ╱                                │   │
│ │  ┌──────────────┐  ┌──────────────┐                    │   │
│ │  │ y_0__x_1_    │  │ y_0__x_0_    │                    │   │
│ │  │ dcache_data  │  │ dcache_data  │                    │   │
│ │  │   (green)    │  │    (red)     │                    │   │
│ │  └──────────────┘  └──────────────┘                    │   │
│ │                                                        │   │
│ │  ▲ ▲ ▲ ▲        ← IO Pins (green triangles)           │   │
│ └─────────────────────────────────────────────────────────┘   │
│                                                              │
│  Legend: □ y_0__x_0_dcache  □ y_0__x_1_dcache ...           │
└───────────────────────────────────────────────────────────────┘
```

### Macro Placement Visualization

```
┌───────────────────────────────────────────────────────────────┐
│  ┌──────────────────────────────────────────────────────┐    │
│  │ Group: y_0__x_0_dcache_data                          │    │
│  │ ┌─────┐┌─────┐  ┌─────┐┌─────┐                      │    │
│  │ │ R0  ││ MY  │  │ R0  ││ MY  │   ← Back-to-back     │    │
│  │ │  →  ││  ←  │  │  →  ││  ←  │                      │    │
│  │ └─────┘└─────┘  └─────┘└─────┘                      │    │
│  │ ┌─────┐┌─────┐  ┌─────┐┌─────┐                      │    │
│  │ │ R0  ││ MY  │  │ R0  ││ MY  │   ← Vertical stack   │    │
│  │ │  →  ││  ←  │  │  →  ││  ←  │                      │    │
│  │ └─────┘└─────┘  └─────┘└─────┘                      │    │
│  └──────────────────────────────────────────────────────┘    │
└───────────────────────────────────────────────────────────────┘
```

---

## Key Methods

### `execute()`

Main entry point:

```python
def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
    viz_type = context.get("type", "macro")
    iteration = context.get("iteration", 1)
    
    if viz_type == "group":
        output_path = self._generate_group_visualization(iteration)
    else:
        output_path = self._generate_macro_visualization(iteration)
    
    return {
        "success": True,
        "visualization_path": str(output_path)
    }
```

### `_generate_group_visualization()`

```python
def _generate_group_visualization(self, iteration: int) -> Path:
    # Load data
    group_placements = self.state_manager.load_json("group_placements.json")
    connectivity = self.state_manager.load_json("connectivity_summary.json")
    io_pins = self.load_design_analysis().get("io_pins", [])
    
    # Create figure
    fig, ax = plt.subplots(figsize=self.config.visualization.figure_size)
    
    # Draw core boundary
    self._draw_core_boundary(ax, core)
    
    # Draw group bounding boxes
    for i, placement in enumerate(placements):
        color = self.colors[i % len(self.colors)]
        self._draw_group_box(ax, placement, color, alpha=0.3)
    
    # Draw flylines for connectivity
    group_centers = self._calculate_group_centers(placements)
    self._draw_flylines(ax, group_centers, connectivity)
    
    # Draw IO pins
    self._draw_io_pins(ax, io_pins, core)
    
    # Create legend
    self._create_group_legend(ax, placements, self.colors)
    
    # Format axes
    self._format_axes(ax, core)
    
    # Save
    output_path = self.output_dir / "group_place" / f"{iteration:02d}_group.png"
    plt.savefig(output_path, dpi=self.config.visualization.dpi, 
                bbox_inches='tight', facecolor='white')
    plt.close(fig)
    
    return output_path
```

---

## Drawing Methods

### Core Boundary

```python
def _draw_core_boundary(self, ax, core: Dict):
    """Draw the core boundary rectangle."""
    width = core["urx"] - core["llx"]
    height = core["ury"] - core["lly"]
    
    rect = patches.Rectangle(
        (core["llx"], core["lly"]),
        width, height,
        linewidth=3,
        edgecolor='black',
        facecolor='none',
        linestyle='-',
        label='Core Boundary'
    )
    ax.add_patch(rect)
```

### Group Bounding Boxes

```python
def _draw_group_box(self, ax, placement: Dict, color: str, alpha: float = 0.3):
    """Draw a group bounding box with label."""
    width = placement["urx"] - placement["llx"]
    height = placement["ury"] - placement["lly"]
    
    # Draw rectangle
    rect = patches.Rectangle(
        (placement["llx"], placement["lly"]),
        width, height,
        linewidth=2,
        edgecolor=color,
        facecolor=color,
        alpha=alpha
    )
    ax.add_patch(rect)
    
    # Add label at center
    center_x = (placement["llx"] + placement["urx"]) / 2
    center_y = (placement["lly"] + placement["ury"]) / 2
    
    # Shorten label for display
    label = self._shorten_label(placement["id"])
    
    ax.text(
        center_x, center_y,
        label,
        fontsize=8,
        ha='center',
        va='center',
        color='black',
        weight='bold'
    )
```

### Flylines (Connectivity)

```python
def _draw_flylines(self, ax, group_centers: Dict, connectivity: Dict):
    """Draw flylines between connected groups."""
    drawn = set()
    
    for g1, connections in connectivity.get("group_connectivity", {}).items():
        for g2, weight in connections.items():
            if g1 >= g2:  # Avoid duplicates
                continue
            
            pair_key = tuple(sorted([g1, g2]))
            if pair_key in drawn:
                continue
            drawn.add(pair_key)
            
            if g1 not in group_centers or g2 not in group_centers:
                continue
            
            c1 = group_centers[g1]
            c2 = group_centers[g2]
            
            # Line width based on connection weight
            line_width = min(3, max(0.5, weight / 100))
            
            ax.plot(
                [c1["x"], c2["x"]],
                [c1["y"], c2["y"]],
                color='red',
                linewidth=line_width,
                alpha=0.5,
                zorder=1  # Behind boxes
            )
            
            # Label for significant connections
            if weight > 500:
                mid_x = (c1["x"] + c2["x"]) / 2
                mid_y = (c1["y"] + c2["y"]) / 2
                ax.text(mid_x, mid_y, str(weight), fontsize=6, color='red')
```

### IO Pins

```python
def _draw_io_pins(self, ax, io_pins: List[Dict], core: Dict):
    """Draw IO pin markers."""
    for pin in io_pins:
        x, y = pin["x"], pin["y"]
        
        # Determine edge and direction
        direction = self._get_io_direction(x, y, core)
        
        # Draw triangle marker pointing inward
        if direction == "N":
            marker = 'v'
        elif direction == "S":
            marker = '^'
        elif direction == "E":
            marker = '<'
        else:
            marker = '>'
        
        ax.plot(x, y, marker, markersize=5, color='green', alpha=0.7)
```

### Macro Rectangles

```python
def _draw_macro(self, ax, placement: Dict, color: str, show_orientation: bool = True):
    """Draw a macro rectangle with orientation indicator."""
    
    rect = patches.Rectangle(
        (placement["llx"], placement["lly"]),
        placement["width"],
        placement["height"],
        linewidth=1,
        edgecolor='black',
        facecolor=color,
        alpha=0.6
    )
    ax.add_patch(rect)
    
    if show_orientation:
        # Draw orientation indicator (arrow or marker)
        orient = placement.get("orientation", "R0")
        self._draw_orientation_indicator(ax, placement, orient)
```

### Orientation Indicators

```python
def _draw_orientation_indicator(self, ax, placement: Dict, orient: str):
    """Draw an arrow indicating pin direction based on orientation."""
    cx = placement["llx"] + placement["width"] / 2
    cy = placement["lly"] + placement["height"] / 2
    
    arrow_len = min(placement["width"], placement["height"]) * 0.3
    
    # Arrow direction based on orientation (pins assumed on right for R0)
    if orient == "R0":
        dx, dy = arrow_len, 0
    elif orient == "MY":
        dx, dy = -arrow_len, 0
    elif orient == "MX":
        dx, dy = arrow_len, 0
    elif orient == "R180":
        dx, dy = -arrow_len, 0
    
    ax.arrow(cx, cy, dx, dy, head_width=5, head_length=3, fc='black', ec='black')
```

---

## Legend Generation

```python
def _create_group_legend(self, ax, placements: List[Dict], colors: List[str]):
    """Create a legend for group colors."""
    legend_elements = []
    
    for i, placement in enumerate(placements[:12]):  # Max 12 in legend
        color = colors[i % len(colors)]
        label = self._shorten_label(placement["id"])
        
        patch = patches.Patch(
            facecolor=color,
            edgecolor='black',
            alpha=0.5,
            label=label
        )
        legend_elements.append(patch)
    
    ax.legend(
        handles=legend_elements,
        loc='upper left',
        bbox_to_anchor=(1.02, 1),
        fontsize=8,
        framealpha=0.9
    )
```

---

## Axis Formatting

```python
def _format_axes(self, ax, core: Dict):
    """Format axes with proper labels and limits."""
    
    # Set limits with padding
    padding = 100
    ax.set_xlim(core["llx"] - padding, core["urx"] + padding)
    ax.set_ylim(core["lly"] - padding, core["ury"] + padding)
    
    # Labels
    ax.set_xlabel('X (μm)', fontsize=12)
    ax.set_ylabel('Y (μm)', fontsize=12)
    
    # Title
    ax.set_title(f'Macro Placement - {self.design_name}', fontsize=14, weight='bold')
    
    # Equal aspect ratio
    ax.set_aspect('equal')
    
    # Grid
    ax.grid(True, alpha=0.3, linestyle='--')
```

---

## Color Palette

Default colors optimized for visibility:

```python
DEFAULT_COLORS = [
    "#1f77b4",  # Blue
    "#ff7f0e",  # Orange
    "#2ca02c",  # Green
    "#d62728",  # Red
    "#9467bd",  # Purple
    "#8c564b",  # Brown
    "#e377c2",  # Pink
    "#7f7f7f",  # Gray
    "#bcbd22",  # Yellow-green
    "#17becf",  # Cyan
]
```

---

## Output Structure

```
output/run1/
├── group_place/
│   ├── 01_group.png
│   ├── 02_group.png
│   ├── 03_group.png
│   └── ...
└── macro_place/
    ├── 01_macro.png
    ├── 02_macro.png
    └── ...
```

---

## Usage Example

```python
visualizer = VisualizerAgent(state_manager, claude, config)

# Generate group visualization
result = visualizer.execute({
    "type": "group",
    "iteration": 3
})

# Generate macro visualization
result = visualizer.execute({
    "type": "macro",
    "iteration": 1
})

print(f"Saved to: {result['visualization_path']}")
```
