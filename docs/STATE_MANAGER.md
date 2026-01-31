# State Manager

## Overview

The `StateManager` is the central coordination hub for shared state between all agents. It handles workflow state transitions, iteration tracking, persistent storage, and issue management across the multi-agent system.

**Source File**: `core/state_manager.py`

---

## Key Responsibilities

1. **Workflow State Transitions** - Managing the finite state machine
2. **Iteration Counters** - Tracking group and macro placement iterations
3. **Agent History** - Logging all agent actions with timestamps
4. **Persistent Storage** - JSON and markdown file management
5. **Issue Tracking** - Passing feedback between agents
6. **Metrics Collection** - Aggregating placement statistics

---

## Workflow States

The `WorkflowState` enum defines all possible workflow states:

```python
class WorkflowState(Enum):
    INITIALIZED = "initialized"
    PARSING = "parsing"
    PARSED = "parsed"
    GROUPING = "grouping"
    GROUPED = "grouped"
    PLACING_GROUPS = "placing_groups"
    GROUPS_PLACED = "groups_placed"
    REVIEWING_GROUPS = "reviewing_groups"
    REFINING_GROUPS = "refining_groups"    # Merge/split operations
    PLACING_MACROS = "placing_macros"
    MACROS_PLACED = "macros_placed"
    VALIDATING = "validating"
    VALIDATED = "validated"
    REVIEWING_MACROS = "reviewing_macros"
    GENERATING_OUTPUT = "generating_output"
    COMPLETED = "completed"
    FAILED = "failed"
```

---

## State Structure

The internal state is a dictionary persisted to `workflow_state.json`:

```python
{
    "design_name": "bsg_chip",
    "design_dir": "/path/to/design",
    "output_dir": "/path/to/output",
    "current_state": "placing_groups",
    "group_iteration": 3,
    "macro_iteration": 0,
    "timestamps": {
        "started": "2026-01-31T10:00:00",
        "last_updated": "2026-01-31T10:30:00"
    },
    "agent_history": [...],
    "current_issues": [...],
    "iteration_history": [...],
    "decisions": {},
    "metrics": {
        "total_macros": 220,
        "total_groups": 28,
        "validation_errors": 0
    }
}
```

---

## Core Methods

### State Transitions

```python
def transition_to(self, new_state: WorkflowState) -> None:
    """Transition to a new workflow state."""
    old_state = self.state["current_state"]
    self.state["current_state"] = new_state.value
    self.save()
    logger.info(f"State transition: {old_state} -> {new_state.value}")

def get_state(self) -> WorkflowState:
    """Get current workflow state."""
    return WorkflowState(self.state["current_state"])
```

### Iteration Management

```python
def increment_group_iteration(self) -> int:
    """Increment group placement iteration counter."""
    self.state["group_iteration"] += 1
    self.save()
    return self.state["group_iteration"]

def increment_macro_iteration(self) -> int:
    """Increment macro placement iteration counter."""
    self.state["macro_iteration"] += 1
    self.save()
    return self.state["macro_iteration"]

def get_group_iteration(self) -> int:
    """Get current group iteration number."""
    return self.state["group_iteration"]

def get_macro_iteration(self) -> int:
    """Get current macro iteration number."""
    return self.state["macro_iteration"]
```

### Agent Action Logging

```python
def log_agent_action(
    self,
    agent: str,
    action: str,
    status: str,
    details: Optional[Dict] = None
) -> None:
    """Log an agent action to the history."""
    entry = {
        "agent": agent,
        "action": action,
        "status": status,
        "timestamp": datetime.utcnow().isoformat(),
        "details": details or {}
    }
    self.state["agent_history"].append(entry)
    self.save()
```

---

## Issue Management

Issues are the primary mechanism for passing feedback between the Critic and placement agents:

```python
def set_issues(self, issues: List[str]) -> None:
    """Set current issues list for iteration feedback."""
    self.state["current_issues"] = issues
    self.save()

def get_issues(self) -> List[str]:
    """Get current issues list."""
    return self.state.get("current_issues", [])

def clear_issues(self) -> None:
    """Clear the current issues list."""
    self.state["current_issues"] = []
    self.save()
```

---

## Iteration History

For accumulated learning across iterations:

```python
def add_iteration_history(
    self, 
    phase: str, 
    iteration: int, 
    summary: str, 
    issues: List[str]
) -> None:
    """Add an entry to iteration history for accumulated learning."""
    self.state["iteration_history"].append({
        "phase": phase,
        "iteration": iteration,
        "summary": summary,
        "issues": issues[:5],  # Keep top 5 issues
        "timestamp": datetime.now().isoformat()
    })
    self.save()

def get_iteration_history(self, phase: str = None) -> List[Dict]:
    """Get iteration history, optionally filtered by phase."""
    history = self.state.get("iteration_history", [])
    if phase:
        history = [h for h in history if h.get("phase") == phase]
    return history

def get_issue_history(self, phase: str = None, limit: int = 5) -> List[Dict]:
    """Get issue history from past iterations."""
    history = self.get_iteration_history(phase=phase)
    return history[-limit:] if len(history) > limit else history
```

---

## File I/O Methods

### JSON Files

```python
def load_json(self, filename: str) -> Dict:
    """Load a JSON file from output directory."""
    path = self.output_dir / filename
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return {}

def save_json(self, filename: str, data: Dict) -> Path:
    """Save data to a JSON file in output directory."""
    path = self.output_dir / filename
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
    return path
```

### Markdown Files

```python
def save_markdown(self, filename: str, content: str) -> Path:
    """Save markdown content to output directory."""
    path = self.output_dir / filename
    with open(path, "w") as f:
        f.write(content)
    return path

def read_markdown(self, filename: str) -> str:
    """Read markdown file from output directory."""
    path = self.output_dir / filename
    if path.exists():
        with open(path) as f:
            return f.read()
    return ""
```

---

## Visualization Paths

```python
def get_visualization_path(self, viz_type: str, iteration: int) -> Path:
    """Get the path for a visualization file."""
    if viz_type == "group":
        return self.output_dir / "group_place" / f"{iteration:02d}_group.png"
    return self.output_dir / "macro_place" / f"{iteration:02d}_macro.png"

def get_iteration_prefix(self, iteration_type: str = "macro") -> str:
    """Get the current iteration prefix for file naming."""
    if iteration_type == "group":
        return f"{self.state['group_iteration']:02d}"
    return f"{self.state['macro_iteration']:02d}"
```

---

## Decisions and Metrics

### Decision Storage

```python
def set_decision(self, key: str, value: Any) -> None:
    """Store a decision for later reference."""
    self.state["decisions"][key] = value
    self.save()

def get_decision(self, key: str, default: Any = None) -> Any:
    """Get a stored decision."""
    return self.state["decisions"].get(key, default)
```

### Metrics Update

```python
def update_metrics(self, **kwargs) -> None:
    """Update metrics."""
    self.state["metrics"].update(kwargs)
    self.save()
```

---

## Directory Structure

The StateManager creates this directory structure:

```
output_dir/
├── workflow_state.json      # Persistent state
├── design_analysis.json     # Parsed design data
├── groups.json              # Group definitions
├── group_connectivity.json  # Inter-group connections
├── similar_groups.json      # Similar group sets
├── group_placements.json    # Group bounding boxes
├── macro_placements.json    # Individual macro positions
├── validation_report.json   # Constraint check results
├── 00_group_reason.md       # Grouping documentation
├── 01_group_placement.md    # Placement documentation
├── group_place/             # Group visualizations
│   ├── 01_group.png
│   ├── 02_group.png
│   └── ...
└── macro_place/             # Macro visualizations
    ├── 01_macro.png
    ├── 02_macro.png
    └── ...
```

---

## Initialization

```python
def __init__(self, output_dir: Path, design_name: str = "", design_dir: Path = None):
    self.output_dir = Path(output_dir)
    self.design_name = design_name
    self.design_dir = Path(design_dir) if design_dir else None
    self.state_file = self.output_dir / "workflow_state.json"
    
    # Ensure output directories exist
    self.output_dir.mkdir(parents=True, exist_ok=True)
    (self.output_dir / "group_place").mkdir(exist_ok=True)
    (self.output_dir / "macro_place").mkdir(exist_ok=True)
    
    # Load or create state
    self.state = self._load_or_create_state()
```

---

## Usage Example

```python
from core.state_manager import StateManager, WorkflowState

# Initialize
state_manager = StateManager(
    output_dir=Path("./output/run1"),
    design_name="bsg_chip",
    design_dir=Path("/path/to/design")
)

# State transitions
state_manager.transition_to(WorkflowState.PARSING)

# Save data
state_manager.save_json("design_analysis.json", design_data)

# Track iterations
iteration = state_manager.increment_group_iteration()

# Log actions
state_manager.log_agent_action(
    agent="parser",
    action="parse_complete",
    status="success",
    details={"macros": 220}
)

# Pass issues to next iteration
state_manager.set_issues([
    "CRITICAL: 5 group overlaps",
    "Move y_0__x_0_dcache up by 100μm"
])

# Get summary
summary = state_manager.get_summary()
```
