# Configuration System

## Overview

The VLM-MPL framework uses a YAML-based configuration system with typed dataclasses for validation and access. Configuration can be loaded from files or set programmatically.

**Source Files**: 
- `core/config.py` - Configuration classes
- `config/default_config.yaml` - Default configuration

---

## Configuration File

### Location

Default configuration: `config/default_config.yaml`

Custom configuration can be specified via command line:
```bash
python run_placement.py --config /path/to/custom_config.yaml ...
```

---

## Configuration Sections

### Workflow Configuration

Controls iteration limits and workflow behavior:

```yaml
workflow:
  max_group_iterations: 5      # Maximum group placement refinement cycles
  max_macro_iterations: 10     # Maximum macro placement refinement cycles
  max_total_iterations: 50     # Safety limit for entire workflow
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `max_group_iterations` | int | 5 | Maximum times to retry group placement |
| `max_macro_iterations` | int | 10 | Maximum times to retry macro placement |
| `max_total_iterations` | int | 50 | Maximum total state transitions |

### Placement Constraints

Physical design constraints:

```yaml
constraints:
  io_keepout_min: 20.0         # Minimum IO keepout distance (μm)
  io_keepout_max: 30.0         # Maximum IO keepout distance (μm)
  channel_width: 20.0          # Required channel width between stacks (μm)
  high_fanout_threshold: 100   # Nets with fanout > this are filtered
  boundary_margin: 20.0        # Margin from core boundary (μm)
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `io_keepout_min` | float | 20.0 | Minimum distance from macros to IO pins |
| `io_keepout_max` | float | 30.0 | Maximum preferred IO distance |
| `channel_width` | float | 20.0 | Routing channel width between macro stacks |
| `high_fanout_threshold` | int | 100 | Ignore nets with higher fanout (clock, power) |
| `boundary_margin` | float | 20.0 | Minimum margin from core edges |

### Stacking Rules

Macro stacking constraints:

```yaml
stacking:
  vertical_same_width_gap: 0.0    # Gap for same-width vertical stacking (μm)
  horizontal_back_to_back_gap: 0.0  # Gap for back-to-back pairs (μm)
  inter_stack_channel: 20.0       # Channel between different stacks (μm)
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `vertical_same_width_gap` | float | 0.0 | Gap between vertically stacked macros |
| `horizontal_back_to_back_gap` | float | 0.0 | Gap in back-to-back pairs |
| `inter_stack_channel` | float | 20.0 | Channel between different stacks |

### Orientation Rules

Valid orientations and back-to-back pairs:

```yaml
orientations:
  valid:
    - "R0"
    - "MX"
    - "MY"
    - "R180"
  back_to_back_pairs:
    - ["R0", "MY"]
    - ["MX", "R180"]
```

### Transformation Rules

For mirroring placements across tiles:

```yaml
transforms:
  mirror_y:
    R0: "MY"
    MY: "R0"
    MX: "R180"
    R180: "MX"
  mirror_x:
    R0: "MX"
    MX: "R0"
    MY: "R180"
    R180: "MY"
  rotate_180:
    R0: "R180"
    R180: "R0"
    MX: "MY"
    MY: "MX"
```

### Claude Configuration

LLM invocation settings:

```yaml
claude:
  timeout: 1800                # Timeout for Claude CLI calls (seconds)
  output_format: "text"        # Output format (text, json, stream-json)
  model: null                  # Model override (null = use default)
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `timeout` | int | 1800 | Maximum time for Claude CLI calls (30 min) |
| `output_format` | str | "text" | Response format |
| `model` | str | null | Model name override |

### Visualization Configuration

Image generation settings:

```yaml
visualization:
  dpi: 150                     # DPI for saved images
  figure_size: [14, 14]        # Figure size for group visualizations
  macro_figure_size: [16, 16]  # Figure size for macro visualizations
  group_colors:
    - "#1f77b4"  # Blue
    - "#ff7f0e"  # Orange
    - "#2ca02c"  # Green
    - "#d62728"  # Red
    - "#9467bd"  # Purple
    - "#8c564b"  # Brown
    - "#e377c2"  # Pink
    - "#7f7f7f"  # Gray
    - "#bcbd22"  # Yellow-green
    - "#17becf"  # Cyan
```

---

## Python Configuration Classes

### Config Class

Main configuration class:

```python
class Config:
    def __init__(self, config_path: Optional[Path] = None):
        self.config_path = config_path or self.DEFAULT_CONFIG_PATH
        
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
```

### Dataclass Definitions

```python
@dataclass
class WorkflowConfig:
    max_group_iterations: int = 5
    max_macro_iterations: int = 10
    max_total_iterations: int = 50

@dataclass
class ConstraintConfig:
    io_keepout_min: float = 20.0
    io_keepout_max: float = 30.0
    channel_width: float = 20.0
    high_fanout_threshold: int = 100
    boundary_margin: float = 20.0

@dataclass
class StackingConfig:
    vertical_same_width_gap: float = 0.0
    horizontal_back_to_back_gap: float = 0.0
    inter_stack_channel: float = 20.0

@dataclass
class ClaudeConfig:
    timeout: int = 600
    output_format: str = "text"
    model: Optional[str] = None

@dataclass
class VisualizationConfig:
    dpi: int = 150
    figure_size: tuple = (14, 14)
    macro_figure_size: tuple = (16, 16)
    group_colors: List[str] = field(default_factory=lambda: [...])
```

---

## Helper Methods

### Transform Lookup

```python
def get_transform(self, transform_type: str, orientation: str) -> str:
    """Get the transformed orientation."""
    transform_map = {
        "mirror_y": self.transforms.mirror_y,
        "mirror_x": self.transforms.mirror_x,
        "rotate_180": self.transforms.rotate_180
    }
    return transform_map[transform_type].get(orientation, orientation)

# Usage
config.get_transform("mirror_y", "R0")  # Returns "MY"
```

### Orientation Validation

```python
def is_valid_orientation(self, orientation: str) -> bool:
    """Check if an orientation is valid."""
    return orientation in self.orientations.valid_orientations

def is_back_to_back_pair(self, orient1: str, orient2: str) -> bool:
    """Check if two orientations form a valid back-to-back pair."""
    for pair in self.orientations.back_to_back_pairs:
        if orient1 in pair and orient2 in pair and orient1 != orient2:
            return True
    return False

# Usage
config.is_back_to_back_pair("R0", "MY")  # Returns True
config.is_back_to_back_pair("R0", "MX")  # Returns False
```

---

## Command Line Overrides

Configuration can be overridden via command line:

```bash
python run_placement.py \
    --design bsg_chip \
    --design-dir /path/to/data \
    --output-dir ./output \
    --max-group-iter 10 \      # Override max_group_iterations
    --max-macro-iter 20        # Override max_macro_iterations
```

Implementation in `run_placement.py`:

```python
# Load configuration
config = Config(args.config)

# Apply command line overrides
if args.max_group_iter:
    config.workflow.max_group_iterations = args.max_group_iter
if args.max_macro_iter:
    config.workflow.max_macro_iterations = args.max_macro_iter
```

---

## Usage Example

```python
from core.config import Config

# Load default configuration
config = Config()

# Load custom configuration
config = Config(Path("/path/to/custom.yaml"))

# Access configuration values
timeout = config.claude.timeout
channel_width = config.constraints.channel_width

# Check orientation rules
if config.is_back_to_back_pair("R0", "MY"):
    print("Valid back-to-back pair")

# Get transformation
new_orient = config.get_transform("mirror_y", "R0")  # "MY"

# Save configuration
config.save(Path("./saved_config.yaml"))
```

---

## Saving Configuration

```python
def save(self, path: Path) -> None:
    """Save configuration to a YAML file."""
    with open(path, "w") as f:
        yaml.dump(self.to_dict(), f, default_flow_style=False)

def to_dict(self) -> Dict[str, Any]:
    """Convert configuration to dictionary."""
    return {
        "workflow": {...},
        "constraints": {...},
        "stacking": {...},
        "claude": {...}
    }
```
