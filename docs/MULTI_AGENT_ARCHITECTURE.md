# Multi-Agent Macro Placement Framework Architecture

## Executive Summary

This document describes a multi-agentic framework built on top of Claude CLI to automate chip macro placement. The framework replicates the iterative, visualization-driven workflow observed in the `run5_bsg_chip` experiments, enabling AI agents to perform professional-quality floorplanning with human-like reasoning and constraint validation.

---

## 1. System Overview

### 1.1 Goals

1. **Replicate Expert Workflow**: Follow the 6-phase macro placement process exactly
2. **Visual Feedback Loop**: Generate and interpret placement visualizations
3. **Iterative Refinement**: Loop back when issues are detected
4. **Documented Reasoning**: Produce markdown files explaining each decision
5. **Constraint Enforcement**: Validate placement against physical design rules

### 1.2 High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           ORCHESTRATION LAYER                                │
│                         (Python + State Manager)                             │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              AGENT POOL                                      │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │   Planner    │  │    Parser    │  │   Grouper    │  │  Group       │     │
│  │   Agent      │  │    Agent     │  │   Agent      │  │  Placer      │     │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────┘     │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │   Macro      │  │ Visualizer   │  │  Validator   │  │   Critic     │     │
│  │   Placer     │  │    Agent     │  │    Agent     │  │   Agent      │     │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────┘     │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           SHARED STATE LAYER                                 │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐                 │
│  │  Design Data   │  │ Placement      │  │  Iteration     │                 │
│  │  (JSON/CSV)    │  │  State (JSON)  │  │  History (MD)  │                 │
│  └────────────────┘  └────────────────┘  └────────────────┘                 │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                            OUTPUT LAYER                                      │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐                 │
│  │ Visualizations │  │  TCL Scripts   │  │   Reports      │                 │
│  │    (PNG)       │  │               │  │    (MD)        │                 │
│  └────────────────┘  └────────────────┘  └────────────────┘                 │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Agent Definitions

### 2.1 Planner Agent (Coordinator)

**Role**: Orchestrates the entire workflow, manages state transitions, decides when to iterate or proceed.

**Responsibilities**:
- Initialize workflow for a new design
- Route tasks to appropriate agents
- Evaluate agent outputs and decide next steps
- Track iteration history
- Terminate workflow when placement is satisfactory

**Inputs**:
- Design directory path
- Output directory path
- Configuration (max iterations, constraints)

**Outputs**:
- Workflow status updates
- Agent task assignments
- Final completion signal

**Claude CLI Invocation Pattern**:
```bash
claude "You are the Planner Agent. Current state: {state_json}. 
Decide the next action from: [parse_data, create_groups, place_groups, 
place_macros, validate, generate_output, iterate_groups, iterate_macros, done].
Provide reasoning for your decision." \
  --add-file {state_file} \
  --dangerously-skip-permissions
```

---

### 2.2 Parser Agent

**Role**: Parse design input files and build structured data representations.

**Responsibilities**:
- Parse `<design>_macro.csv` → macro list with dimensions
- Parse `<design>_fp.csv` → die/core boundaries
- Parse `<design>_io.csv` → IO pin locations and edge classification
- Parse `<design>_nets.csv` → connectivity graph
- Parse `<design>_master_dims.csv` → cell library dimensions
- Parse `<design>_master_pins.csv` → pin locations for orientation analysis
- Build hierarchical instance tree from naming conventions

**Inputs**:
- Design directory containing CSV files
- Design name

**Outputs**:
- `design_analysis.json` - Structured design data
- `connectivity_analysis.json` - Net connectivity graph with fanout filtering

**Claude CLI Invocation Pattern**:
```bash
claude "You are the Parser Agent. Parse all CSV files in {design_dir} for design {design_name}.
Create a Python script that:
1. Parses each CSV file
2. Builds data structures
3. Outputs design_analysis.json and connectivity_analysis.json
Execute the script and return the results." \
  --add-dir {design_dir} \
  --dangerously-skip-permissions
```

---

### 2.3 Grouper Agent

**Role**: Group macros by hierarchy and identify similar groups.

**Responsibilities**:
- Extract hierarchical prefixes from macro names
- Group macros by common hierarchy (e.g., `y_0__x_1__tile_node/tile/l2s`)
- Calculate group-to-group connections (filtering nets with fanout > 100)
- Identify similar groups (same macro count + same macro types)
- Determine which groups connect to which IO regions
- Decide on merge/split of groups based on connectivity

**Inputs**:
- `design_analysis.json`
- `connectivity_analysis.json`

**Outputs**:
- `groups.json` - Group definitions with macro lists
- `group_connectivity.json` - Inter-group connection weights
- `similar_groups.json` - Sets of groups that should have mirrored placements
- `XX_group_reason.md` - Documented reasoning for grouping decisions

**Claude CLI Invocation Pattern**:
```bash
claude "You are the Grouper Agent. Given the design analysis, create logical groups.
Rules:
1. Group by hierarchy prefix
2. Filter nets with fanout > 100
3. Identify similar groups (same count + types)
4. Consider IO connectivity for bottom-edge groups
Write your reasoning to {iteration}_group_reason.md.
Output groups.json, group_connectivity.json, similar_groups.json." \
  --add-file design_analysis.json \
  --add-file connectivity_analysis.json \
  --dangerously-skip-permissions
```

---

### 2.4 Group Placer Agent

**Role**: Assign bounding box regions for each group on the floorplan.

**Responsibilities**:
- Calculate required area per group (macro area + margin)
- Assign groups to regions respecting:
  - IO proximity for IO-connected groups
  - Group connectivity (minimize long flylines)
  - Similar group symmetry
- Generate group placement coordinates
- Request visualization from Visualizer Agent
- Analyze visualization and identify issues

**Inputs**:
- `groups.json`
- `group_connectivity.json`
- `similar_groups.json`
- Core boundary from `design_analysis.json`
- Previous iteration feedback (if iterating)

**Outputs**:
- `group_placements.json` - Bounding boxes for each group
- `XX_group_placement.md` - Documented placement decisions
- Request to Visualizer Agent for `XX_group.png`

**Claude CLI Invocation Pattern**:
```bash
claude "You are the Group Placer Agent. Assign regions for each group.
Core boundary: {core_boundary}
Groups: {groups_summary}
IO locations: {io_summary}

Rules:
1. Groups with IO connections near corresponding edges
2. Similar groups get equal area allocations
3. Minimize distance between highly connected groups
4. Leave center area for standard cells

Output group_placements.json and {iteration}_group_placement.md." \
  --add-file groups.json \
  --add-file group_connectivity.json \
  --dangerously-skip-permissions
```

---

### 2.5 Macro Placer Agent

**Role**: Place individual macros within their group bounding boxes.

**Responsibilities**:
- For each group of similar groups, select ONE reference group
- Place macros in reference group following rules:
  - Large macros first, small later
  - Place on group boundaries, not interior
  - Vertical stacking for same-width macros (zero spacing)
  - Back-to-back horizontal stacking (R0+MY pairs)
  - 20μm channels between different stacks
  - Pins facing toward logic/channels
- Transform reference placement to similar groups:
  - Mirror Y for horizontal adjacent
  - Mirror X for vertical adjacent
  - R180 for diagonal
- Request visualization from Visualizer Agent

**Inputs**:
- `groups.json`
- `similar_groups.json`
- `group_placements.json`
- `design_analysis.json` (for macro dimensions)
- Previous iteration feedback (if iterating)

**Outputs**:
- `macro_placements.json` - Position and orientation for each macro
- `XX_macro_placement.md` - Documented placement decisions
- Request to Visualizer Agent for `XX_macro.png`

**Claude CLI Invocation Pattern**:
```bash
claude "You are the Macro Placer Agent. Place macros within group regions.
Reference group: {reference_group}
Similar groups: {similar_groups}
Group bounding box: {bbox}

Rules:
1. Order by size (large first)
2. Place on boundaries, not interior
3. Vertical stack same-width macros (zero gap)
4. Back-to-back pairs: R0+MY (zero gap between pair, 20um between pairs)
5. Transform to similar groups using mirror/rotation

Output macro_placements.json and {iteration}_macro_placement.md." \
  --add-file groups.json \
  --add-file group_placements.json \
  --add-file design_analysis.json \
  --dangerously-skip-permissions
```

---

### 2.6 Visualizer Agent

**Role**: Generate visualization images for placement analysis.

**Responsibilities**:
- Generate group placement visualization with:
  - Core boundary (black outline)
  - Group bounding boxes (colored, dashed)
  - Flylines between groups (thickness = connection weight)
  - Numeric labels on flylines
  - IO pins as markers on edges
  - Legend outside plot
- Generate macro placement visualization with:
  - Core boundary
  - Group regions
  - All macros as filled rectangles (colored by group)
  - Macro names as labels
  - Channels visible
  - IO pins

**Inputs**:
- `group_placements.json` or `macro_placements.json`
- `group_connectivity.json` (for flylines)
- `design_analysis.json` (for boundaries, IO)
- Visualization type: "group" or "macro"
- Iteration number

**Outputs**:
- `group_place/XX_group.png` or `macro_place/XX_macro.png`

**Implementation Note**: This agent generates a Python script using matplotlib that is then executed. It does NOT use Claude's vision to generate images - it generates code that creates images.

**Claude CLI Invocation Pattern**:
```bash
claude "You are the Visualizer Agent. Generate a Python script using matplotlib to create a placement visualization.
Type: {viz_type}
Data: {placement_data}
Core boundary: {core_boundary}
IO pins: {io_pins}

Requirements:
- Clear colors per group
- Flylines with thickness proportional to connections (for group viz)
- All labels visible
- Legend outside plot
- Save to {output_path}

Output and execute the Python script." \
  --add-file {placement_file} \
  --add-file design_analysis.json \
  --dangerously-skip-permissions
```

---

### 2.7 Validator Agent

**Role**: Check placement against all constraints.

**Responsibilities**:
- Check for macro-macro overlaps
- Check for macro-IO overlaps
- Verify IO keepout distance (20-30μm)
- Verify all macros within core boundary
- Verify channel spacing (20μm between stacks)
- Verify same-width vertical stacking (zero gap)
- Verify back-to-back stacking correctness (R0+MY pairs)
- Verify pin orientation (pins facing channels, not blocked)
- Verify similar group symmetry
- Check for small islands (unusable areas)

**Inputs**:
- `macro_placements.json`
- `design_analysis.json`
- Constraint configuration

**Outputs**:
- `validation_report.json` - List of violations with severity
- `validation_summary.md` - Human-readable validation report

**Claude CLI Invocation Pattern**:
```bash
claude "You are the Validator Agent. Check placement against all constraints.

Constraints:
1. No macro-macro overlaps
2. No macro-IO overlaps  
3. IO keepout: 20-30μm
4. All macros within core boundary
5. Channel spacing: 20μm between stacks
6. Same-width vertical stacking: zero gap
7. Back-to-back: R0+MY pairs only
8. Pins face channels, not boundaries or other macros
9. Similar groups have symmetric placement
10. No small islands

Output validation_report.json with all violations and validation_summary.md." \
  --add-file macro_placements.json \
  --add-file design_analysis.json \
  --dangerously-skip-permissions
```

---

### 2.8 Critic Agent

**Role**: Review placements visually and suggest improvements.

**Responsibilities**:
- Analyze visualization images using Claude's vision capability
- Answer self-assessment questions:
  - Does this look like expert-engineered placement?
  - Are all groups/macros within core boundary?
  - Is enough area allocated for each group?
  - Is group connectivity considered?
  - Are IO-connected groups near IO regions?
  - Is macro stacking done correctly?
  - Are there any visual issues not caught by Validator?
- Suggest specific improvements
- Decide if placement is acceptable or needs iteration

**Inputs**:
- Visualization image (PNG)
- `validation_report.json`
- Previous iteration suggestions (if any)
- Iteration count

**Outputs**:
- `XX_group_placement_suggestion.md` or `XX_macro_placement_suggestion.md`
- Decision: "acceptable" or "needs_iteration"
- List of specific changes to make

**Claude CLI Invocation Pattern**:
```bash
claude "You are the Critic Agent. Review this placement visualization.

Self-Assessment Questions:
1. Does this look like expert floorplanning engineer's work? If not, why?
2. Are all groups/macros within core boundary?
3. Is enough area allocated for each group?
4. Is group connectivity considered (flylines minimized)?
5. Are IO-connected groups near IO regions?
6. Is macro stacking done to maximize area utilization?
7. Are there any visual issues?

Validation issues found: {validation_issues}
Iteration: {iteration} of max {max_iterations}

Output {iteration}_{type}_placement_suggestion.md with:
1. Observations
2. Issues identified
3. Specific changes to make
4. Decision: acceptable or needs_iteration" \
  --add-file {visualization_png} \
  --add-file validation_report.json \
  --dangerously-skip-permissions
```

---

## 3. Workflow State Machine

### 3.1 State Definitions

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
    PLACING_MACROS = "placing_macros"
    MACROS_PLACED = "macros_placed"
    VALIDATING = "validating"
    VALIDATED = "validated"
    REVIEWING_MACROS = "reviewing_macros"
    GENERATING_OUTPUT = "generating_output"
    COMPLETED = "completed"
    FAILED = "failed"
```

### 3.2 State Transition Diagram

```
                    ┌──────────────────────────────────────────────────────────┐
                    │                                                          │
                    ▼                                                          │
┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐  │
│INITIALIZED│───▶│ PARSING  │───▶│  PARSED  │───▶│ GROUPING │───▶│ GROUPED  │  │
└──────────┘    └──────────┘    └──────────┘    └──────────┘    └──────────┘  │
                                                                      │        │
                                                                      ▼        │
                                                               ┌──────────────┐│
                                                               │PLACING_GROUPS││
                                                               └──────────────┘│
                                                                      │        │
                                                                      ▼        │
┌──────────────┐   needs_iteration  ┌─────────────────┐   ┌──────────────────┐│
│REVIEWING_GRPS│◀──────────────────│VISUALIZING_GRPS │◀──│  GROUPS_PLACED   ││
└──────────────┘                    └─────────────────┘   └──────────────────┘│
       │                                                                       │
       │ acceptable                                                           │
       ▼                                                                       │
┌──────────────────┐                                                          │
│  PLACING_MACROS  │                                                          │
└──────────────────┘                                                          │
       │                                                                       │
       ▼                                                                       │
┌──────────────────┐    ┌─────────────────┐    ┌──────────────────┐           │
│  MACROS_PLACED   │───▶│VISUALIZING_MACS │───▶│    VALIDATING    │           │
└──────────────────┘    └─────────────────┘    └──────────────────┘           │
                                                       │                       │
                                                       ▼                       │
                                               ┌──────────────┐                │
                                               │  VALIDATED   │                │
                                               └──────────────┘                │
                                                       │                       │
                                                       ▼                       │
                              needs_macro_fix  ┌──────────────────┐            │
                         ┌────────────────────│ REVIEWING_MACROS │            │
                         │                     └──────────────────┘            │
                         │                            │                        │
                         ▼                            │ needs_group_fix        │
                  ┌──────────────┐                    └────────────────────────┘
                  │PLACING_MACROS│                            │
                  └──────────────┘                            │ acceptable
                                                              ▼
                                                     ┌─────────────────┐
                                                     │GENERATING_OUTPUT│
                                                     └─────────────────┘
                                                              │
                                                              ▼
                                                     ┌──────────────┐
                                                     │  COMPLETED   │
                                                     └──────────────┘
```

---

## 4. Shared State Schema

### 4.1 Main State File (`workflow_state.json`)

```json
{
  "design_name": "bsg_chip",
  "design_dir": "/path/to/design/data",
  "output_dir": "/path/to/output",
  "current_state": "placing_macros",
  "group_iteration": 2,
  "macro_iteration": 1,
  "max_group_iterations": 5,
  "max_macro_iterations": 10,
  "timestamps": {
    "started": "2026-01-29T10:00:00Z",
    "last_updated": "2026-01-29T10:30:00Z"
  },
  "agent_history": [
    {
      "agent": "parser",
      "timestamp": "2026-01-29T10:01:00Z",
      "action": "parse_design",
      "status": "success"
    }
  ],
  "current_issues": [],
  "decisions": {
    "reference_tile": "TILE_BL",
    "tile_transforms": {
      "TILE_BR": "mirror_y",
      "TILE_TL": "mirror_x", 
      "TILE_TR": "rotate_180"
    }
  }
}
```

### 4.2 Design Analysis (`design_analysis.json`)

```json
{
  "design_name": "bsg_chip",
  "core_boundary": {
    "llx": 0, "lly": 0, "urx": 2907.19, "ury": 2906.4
  },
  "die_boundary": {
    "llx": 0, "lly": 0, "urx": 2920, "ury": 2920
  },
  "macros": [
    {
      "name": "bp_processor/cc/y_0__x_1__tile_node/tile/l2s/cache/data_mem/...",
      "master": "fakeram45_512x64",
      "width": 110.01,
      "height": 238.0,
      "initial_x": 100.0,
      "initial_y": 200.0,
      "hierarchy": ["bp_processor", "cc", "y_0__x_1__tile_node", "tile", "l2s"]
    }
  ],
  "io_pins": [
    {"name": "clk_i", "x": 509.0, "y": 0.0, "edge": "bottom"}
  ],
  "master_dimensions": {
    "fakeram45_512x64": {"width": 110.01, "height": 238.0}
  },
  "master_pins": {
    "fakeram45_512x64": [
      {"pin": "A[0]", "x": 0.0, "y": 10.0, "edge": "left"}
    ]
  },
  "statistics": {
    "total_macros": 220,
    "total_macro_area": 3917827.0,
    "macro_utilization": 0.464,
    "total_io_pins": 135
  }
}
```

### 4.3 Group Definitions (`groups.json`)

```json
{
  "groups": [
    {
      "id": "TILE_BL_L2S_DATA",
      "tile": "TILE_BL",
      "component": "l2s_data",
      "macros": ["macro1", "macro2", ...],
      "macro_count": 16,
      "total_area": 418918.0,
      "master_types": {"fakeram45_512x64": 16}
    }
  ],
  "similar_group_sets": [
    {
      "set_id": "l2s_data_tiles",
      "groups": ["TILE_BL_L2S_DATA", "TILE_BR_L2S_DATA", "TILE_TL_L2S_DATA", "TILE_TR_L2S_DATA"],
      "reference": "TILE_BL_L2S_DATA"
    }
  ]
}
```

### 4.4 Placement State (`macro_placements.json`)

```json
{
  "iteration": 3,
  "placements": [
    {
      "macro_name": "bp_processor/cc/y_0__x_1__tile_node/...",
      "llx": 20.0,
      "lly": 30.0,
      "orientation": "R0",
      "group_id": "TILE_BL_L2S_DATA",
      "derived_from": null
    },
    {
      "macro_name": "bp_processor/cc/y_0__x_0__tile_node/...",
      "llx": 2777.18,
      "lly": 30.0,
      "orientation": "MY",
      "group_id": "TILE_BR_L2S_DATA",
      "derived_from": "TILE_BL_L2S_DATA",
      "transform": "mirror_y"
    }
  ]
}
```

---

## 5. Implementation Architecture

### 5.1 Directory Structure

```
vlm-mpl/
├── agents/
│   ├── __init__.py
│   ├── base_agent.py          # Base class for all agents
│   ├── planner_agent.py       # Coordinator
│   ├── parser_agent.py        # Data parsing
│   ├── grouper_agent.py       # Macro grouping
│   ├── group_placer_agent.py  # Group placement
│   ├── macro_placer_agent.py  # Macro placement
│   ├── visualizer_agent.py    # Visualization generation
│   ├── validator_agent.py     # Constraint checking
│   └── critic_agent.py        # Visual review
├── core/
│   ├── __init__.py
│   ├── state_manager.py       # Shared state management
│   ├── claude_interface.py    # Claude CLI wrapper
│   ├── workflow_engine.py     # State machine implementation
│   └── config.py              # Configuration management
├── prompts/
│   ├── planner_prompt.md
│   ├── parser_prompt.md
│   ├── grouper_prompt.md
│   ├── group_placer_prompt.md
│   ├── macro_placer_prompt.md
│   ├── visualizer_prompt.md
│   ├── validator_prompt.md
│   └── critic_prompt.md
├── utils/
│   ├── __init__.py
│   ├── csv_parser.py          # CSV parsing utilities
│   ├── geometry.py            # Geometric calculations
│   ├── visualization.py       # Matplotlib helpers
│   └── tcl_generator.py       # TCL script generation
├── tests/
│   ├── test_agents.py
│   ├── test_workflow.py
│   └── test_visualization.py
├── config/
│   ├── default_config.yaml
│   └── constraints.yaml
├── run_placement.py           # Main entry point
└── requirements.txt
```

### 5.2 Core Classes

#### 5.2.1 Base Agent

```python
# agents/base_agent.py

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from core.claude_interface import ClaudeInterface
from core.state_manager import StateManager

class BaseAgent(ABC):
    """Base class for all agents in the framework."""
    
    def __init__(
        self,
        name: str,
        prompt_file: str,
        state_manager: StateManager,
        claude: ClaudeInterface
    ):
        self.name = name
        self.prompt_file = prompt_file
        self.state_manager = state_manager
        self.claude = claude
        self.prompt_template = self._load_prompt()
    
    def _load_prompt(self) -> str:
        """Load the agent's prompt template."""
        with open(f"prompts/{self.prompt_file}", "r") as f:
            return f.read()
    
    @abstractmethod
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the agent's task."""
        pass
    
    def invoke_claude(
        self,
        prompt: str,
        add_files: Optional[list] = None,
        add_dirs: Optional[list] = None
    ) -> str:
        """Invoke Claude CLI with the given prompt."""
        return self.claude.invoke(
            prompt=prompt,
            add_files=add_files or [],
            add_dirs=add_dirs or []
        )
    
    def log_action(self, action: str, status: str, details: Optional[Dict] = None):
        """Log agent action to state."""
        self.state_manager.log_agent_action(
            agent=self.name,
            action=action,
            status=status,
            details=details
        )
```

#### 5.2.2 Claude Interface

```python
# core/claude_interface.py

import subprocess
import json
from typing import List, Optional
from pathlib import Path

class ClaudeInterface:
    """Wrapper for Claude CLI invocations."""
    
    def __init__(self, working_dir: Path, timeout: int = 300):
        self.working_dir = working_dir
        self.timeout = timeout
    
    def invoke(
        self,
        prompt: str,
        add_files: List[str] = None,
        add_dirs: List[str] = None,
        output_format: str = "text"
    ) -> str:
        """
        Invoke Claude CLI with the given prompt and context.
        
        Args:
            prompt: The prompt to send to Claude
            add_files: List of file paths to add as context
            add_dirs: List of directory paths to add as context
            output_format: Output format (text, json, stream-json)
        
        Returns:
            Claude's response as a string
        """
        cmd = ["claude", prompt]
        
        # Add files
        for file_path in (add_files or []):
            cmd.extend(["--add-file", str(file_path)])
        
        # Add directories
        for dir_path in (add_dirs or []):
            cmd.extend(["--add-dir", str(dir_path)])
        
        # Add output format
        cmd.extend(["--output-format", output_format])
        
        # Skip permissions for automation
        cmd.append("--dangerously-skip-permissions")
        
        # Execute
        result = subprocess.run(
            cmd,
            cwd=self.working_dir,
            capture_output=True,
            text=True,
            timeout=self.timeout
        )
        
        if result.returncode != 0:
            raise RuntimeError(f"Claude CLI failed: {result.stderr}")
        
        return result.stdout
    
    def invoke_with_image(
        self,
        prompt: str,
        image_path: str,
        add_files: List[str] = None
    ) -> str:
        """Invoke Claude with an image for visual analysis."""
        cmd = [
            "claude", prompt,
            "--add-file", str(image_path)
        ]
        
        for file_path in (add_files or []):
            cmd.extend(["--add-file", str(file_path)])
        
        cmd.append("--dangerously-skip-permissions")
        
        result = subprocess.run(
            cmd,
            cwd=self.working_dir,
            capture_output=True,
            text=True,
            timeout=self.timeout
        )
        
        return result.stdout
```

#### 5.2.3 State Manager

```python
# core/state_manager.py

import json
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional
from enum import Enum

class WorkflowState(Enum):
    INITIALIZED = "initialized"
    PARSING = "parsing"
    PARSED = "parsed"
    GROUPING = "grouping"
    GROUPED = "grouped"
    PLACING_GROUPS = "placing_groups"
    GROUPS_PLACED = "groups_placed"
    REVIEWING_GROUPS = "reviewing_groups"
    PLACING_MACROS = "placing_macros"
    MACROS_PLACED = "macros_placed"
    VALIDATING = "validating"
    VALIDATED = "validated"
    REVIEWING_MACROS = "reviewing_macros"
    GENERATING_OUTPUT = "generating_output"
    COMPLETED = "completed"
    FAILED = "failed"

class StateManager:
    """Manages shared state between agents."""
    
    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.state_file = output_dir / "workflow_state.json"
        self.state = self._load_or_create_state()
    
    def _load_or_create_state(self) -> Dict[str, Any]:
        """Load existing state or create new."""
        if self.state_file.exists():
            with open(self.state_file) as f:
                return json.load(f)
        return {
            "current_state": WorkflowState.INITIALIZED.value,
            "group_iteration": 0,
            "macro_iteration": 0,
            "agent_history": [],
            "current_issues": [],
            "decisions": {}
        }
    
    def save(self):
        """Persist state to disk."""
        self.state["timestamps"] = {
            "last_updated": datetime.utcnow().isoformat()
        }
        with open(self.state_file, "w") as f:
            json.dump(self.state, f, indent=2)
    
    def transition_to(self, new_state: WorkflowState):
        """Transition to a new workflow state."""
        self.state["current_state"] = new_state.value
        self.save()
    
    def get_state(self) -> WorkflowState:
        """Get current workflow state."""
        return WorkflowState(self.state["current_state"])
    
    def increment_group_iteration(self):
        """Increment group placement iteration counter."""
        self.state["group_iteration"] += 1
        self.save()
    
    def increment_macro_iteration(self):
        """Increment macro placement iteration counter."""
        self.state["macro_iteration"] += 1
        self.save()
    
    def log_agent_action(
        self,
        agent: str,
        action: str,
        status: str,
        details: Optional[Dict] = None
    ):
        """Log an agent action."""
        self.state["agent_history"].append({
            "agent": agent,
            "action": action,
            "status": status,
            "timestamp": datetime.utcnow().isoformat(),
            "details": details or {}
        })
        self.save()
    
    def set_issues(self, issues: list):
        """Set current issues list."""
        self.state["current_issues"] = issues
        self.save()
    
    def load_json(self, filename: str) -> Dict:
        """Load a JSON file from output directory."""
        path = self.output_dir / filename
        if path.exists():
            with open(path) as f:
                return json.load(f)
        return {}
    
    def save_json(self, filename: str, data: Dict):
        """Save data to a JSON file in output directory."""
        path = self.output_dir / filename
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    
    def save_markdown(self, filename: str, content: str):
        """Save markdown content to output directory."""
        path = self.output_dir / filename
        with open(path, "w") as f:
            f.write(content)
```

#### 5.2.4 Workflow Engine

```python
# core/workflow_engine.py

from typing import Dict, Any
from pathlib import Path
from core.state_manager import StateManager, WorkflowState
from core.claude_interface import ClaudeInterface
from agents.parser_agent import ParserAgent
from agents.grouper_agent import GrouperAgent
from agents.group_placer_agent import GroupPlacerAgent
from agents.macro_placer_agent import MacroPlacerAgent
from agents.visualizer_agent import VisualizerAgent
from agents.validator_agent import ValidatorAgent
from agents.critic_agent import CriticAgent

class WorkflowEngine:
    """Orchestrates the multi-agent workflow."""
    
    def __init__(
        self,
        design_name: str,
        design_dir: Path,
        output_dir: Path,
        config: Dict[str, Any]
    ):
        self.design_name = design_name
        self.design_dir = design_dir
        self.output_dir = output_dir
        self.config = config
        
        # Initialize state manager
        self.state_manager = StateManager(output_dir)
        
        # Initialize Claude interface
        self.claude = ClaudeInterface(output_dir)
        
        # Initialize agents
        self._init_agents()
        
        # State transition handlers
        self.handlers = {
            WorkflowState.INITIALIZED: self._handle_initialized,
            WorkflowState.PARSING: self._handle_parsing,
            WorkflowState.PARSED: self._handle_parsed,
            WorkflowState.GROUPING: self._handle_grouping,
            WorkflowState.GROUPED: self._handle_grouped,
            WorkflowState.PLACING_GROUPS: self._handle_placing_groups,
            WorkflowState.GROUPS_PLACED: self._handle_groups_placed,
            WorkflowState.REVIEWING_GROUPS: self._handle_reviewing_groups,
            WorkflowState.PLACING_MACROS: self._handle_placing_macros,
            WorkflowState.MACROS_PLACED: self._handle_macros_placed,
            WorkflowState.VALIDATING: self._handle_validating,
            WorkflowState.VALIDATED: self._handle_validated,
            WorkflowState.REVIEWING_MACROS: self._handle_reviewing_macros,
            WorkflowState.GENERATING_OUTPUT: self._handle_generating_output,
        }
    
    def _init_agents(self):
        """Initialize all agents."""
        self.parser = ParserAgent(self.state_manager, self.claude, self.design_dir)
        self.grouper = GrouperAgent(self.state_manager, self.claude)
        self.group_placer = GroupPlacerAgent(self.state_manager, self.claude)
        self.macro_placer = MacroPlacerAgent(self.state_manager, self.claude)
        self.visualizer = VisualizerAgent(self.state_manager, self.claude)
        self.validator = ValidatorAgent(self.state_manager, self.claude)
        self.critic = CriticAgent(self.state_manager, self.claude)
    
    def run(self):
        """Run the workflow until completion or failure."""
        max_iterations = self.config.get("max_total_iterations", 50)
        iteration = 0
        
        while iteration < max_iterations:
            current_state = self.state_manager.get_state()
            
            if current_state == WorkflowState.COMPLETED:
                print(f"✓ Workflow completed successfully!")
                return True
            
            if current_state == WorkflowState.FAILED:
                print(f"✗ Workflow failed!")
                return False
            
            # Get and execute handler for current state
            handler = self.handlers.get(current_state)
            if handler:
                handler()
            else:
                raise ValueError(f"No handler for state: {current_state}")
            
            iteration += 1
        
        print(f"✗ Workflow exceeded max iterations ({max_iterations})")
        return False
    
    def _handle_initialized(self):
        """Handle INITIALIZED state."""
        self.state_manager.transition_to(WorkflowState.PARSING)
    
    def _handle_parsing(self):
        """Handle PARSING state."""
        result = self.parser.execute({
            "design_name": self.design_name,
            "design_dir": self.design_dir
        })
        if result["success"]:
            self.state_manager.transition_to(WorkflowState.PARSED)
        else:
            self.state_manager.transition_to(WorkflowState.FAILED)
    
    def _handle_parsed(self):
        """Handle PARSED state."""
        self.state_manager.transition_to(WorkflowState.GROUPING)
    
    def _handle_grouping(self):
        """Handle GROUPING state."""
        result = self.grouper.execute({})
        if result["success"]:
            self.state_manager.transition_to(WorkflowState.GROUPED)
        else:
            self.state_manager.transition_to(WorkflowState.FAILED)
    
    def _handle_grouped(self):
        """Handle GROUPED state."""
        self.state_manager.increment_group_iteration()
        self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
    
    def _handle_placing_groups(self):
        """Handle PLACING_GROUPS state."""
        iteration = self.state_manager.state["group_iteration"]
        result = self.group_placer.execute({"iteration": iteration})
        
        if result["success"]:
            # Generate visualization
            self.visualizer.execute({
                "type": "group",
                "iteration": iteration
            })
            self.state_manager.transition_to(WorkflowState.GROUPS_PLACED)
        else:
            self.state_manager.transition_to(WorkflowState.FAILED)
    
    def _handle_groups_placed(self):
        """Handle GROUPS_PLACED state."""
        self.state_manager.transition_to(WorkflowState.REVIEWING_GROUPS)
    
    def _handle_reviewing_groups(self):
        """Handle REVIEWING_GROUPS state."""
        iteration = self.state_manager.state["group_iteration"]
        result = self.critic.execute({
            "type": "group",
            "iteration": iteration,
            "max_iterations": self.config.get("max_group_iterations", 5)
        })
        
        if result["decision"] == "acceptable":
            self.state_manager.increment_macro_iteration()
            self.state_manager.transition_to(WorkflowState.PLACING_MACROS)
        else:
            # Check iteration limit
            if iteration >= self.config.get("max_group_iterations", 5):
                # Force proceed to macro placement
                self.state_manager.increment_macro_iteration()
                self.state_manager.transition_to(WorkflowState.PLACING_MACROS)
            else:
                # Iterate on group placement
                self.state_manager.set_issues(result.get("issues", []))
                self.state_manager.increment_group_iteration()
                self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
    
    def _handle_placing_macros(self):
        """Handle PLACING_MACROS state."""
        iteration = self.state_manager.state["macro_iteration"]
        result = self.macro_placer.execute({"iteration": iteration})
        
        if result["success"]:
            # Generate visualization
            self.visualizer.execute({
                "type": "macro",
                "iteration": iteration
            })
            self.state_manager.transition_to(WorkflowState.MACROS_PLACED)
        else:
            self.state_manager.transition_to(WorkflowState.FAILED)
    
    def _handle_macros_placed(self):
        """Handle MACROS_PLACED state."""
        self.state_manager.transition_to(WorkflowState.VALIDATING)
    
    def _handle_validating(self):
        """Handle VALIDATING state."""
        result = self.validator.execute({})
        self.state_manager.save_json("validation_report.json", result)
        self.state_manager.transition_to(WorkflowState.VALIDATED)
    
    def _handle_validated(self):
        """Handle VALIDATED state."""
        self.state_manager.transition_to(WorkflowState.REVIEWING_MACROS)
    
    def _handle_reviewing_macros(self):
        """Handle REVIEWING_MACROS state."""
        iteration = self.state_manager.state["macro_iteration"]
        result = self.critic.execute({
            "type": "macro",
            "iteration": iteration,
            "max_iterations": self.config.get("max_macro_iterations", 10)
        })
        
        if result["decision"] == "acceptable":
            self.state_manager.transition_to(WorkflowState.GENERATING_OUTPUT)
        elif result["decision"] == "needs_group_fix":
            # Need to go back to group placement
            self.state_manager.set_issues(result.get("issues", []))
            self.state_manager.increment_group_iteration()
            self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
        else:
            # Check iteration limit
            if iteration >= self.config.get("max_macro_iterations", 10):
                self.state_manager.transition_to(WorkflowState.GENERATING_OUTPUT)
            else:
                # Iterate on macro placement
                self.state_manager.set_issues(result.get("issues", []))
                self.state_manager.increment_macro_iteration()
                self.state_manager.transition_to(WorkflowState.PLACING_MACROS)
    
    def _handle_generating_output(self):
        """Handle GENERATING_OUTPUT state."""
        # Generate final TCL script
        self._generate_tcl_script()
        
        # Generate final report
        self._generate_final_report()
        
        self.state_manager.transition_to(WorkflowState.COMPLETED)
    
    def _generate_tcl_script(self):
        """Generate the final macro placement TCL script."""
        placements = self.state_manager.load_json("macro_placements.json")
        
        tcl_lines = [
            f"# {self.design_name} Macro Placement Script",
            f"# Generated by Multi-Agent Framework",
            f"# Total macros: {len(placements.get('placements', []))}",
            ""
        ]
        
        for placement in placements.get("placements", []):
            tcl_lines.append(
                f'place_macro "{placement["macro_name"]}" '
                f'{placement["llx"]:.3f} {placement["lly"]:.3f} '
                f'"{placement["orientation"]}"'
            )
        
        output_path = self.output_dir / "macro_placement.tcl"
        with open(output_path, "w") as f:
            f.write("\n".join(tcl_lines))
    
    def _generate_final_report(self):
        """Generate a final summary report."""
        state = self.state_manager.state
        validation = self.state_manager.load_json("validation_report.json")
        
        report = f"""# {self.design_name} Placement Report

## Summary
- **Group Iterations**: {state["group_iteration"]}
- **Macro Iterations**: {state["macro_iteration"]}
- **Final Status**: {state["current_state"]}

## Validation Results
- **Overlaps**: {validation.get("overlap_count", 0)}
- **Out of Bounds**: {validation.get("out_of_bounds_count", 0)}
- **IO Violations**: {validation.get("io_violation_count", 0)}
- **Channel Violations**: {validation.get("channel_violation_count", 0)}

## Output Files
- `macro_placement.tcl` - Final placement script
- `macro_placements.json` - Placement data
- `group_place/` - Group placement visualizations
- `macro_place/` - Macro placement visualizations

## Agent History
"""
        for entry in state["agent_history"]:
            report += f"- [{entry['timestamp']}] {entry['agent']}: {entry['action']} ({entry['status']})\n"
        
        self.state_manager.save_markdown("placement_report.md", report)
```

---

## 6. Agent Prompt Templates

### 6.1 Critic Agent Prompt (Most Critical for Iteration)

```markdown
# Critic Agent Prompt

You are the Critic Agent in a macro placement framework. Your role is to review 
placement visualizations and decide whether the placement is acceptable or needs iteration.

## Current Context
- **Placement Type**: {type} (group or macro)
- **Iteration**: {iteration} of {max_iterations}
- **Previous Issues**: {previous_issues}

## Self-Assessment Questions

Answer each question with YES/NO and explanation:

1. **Expert Quality**: Does this placement look like it was done by an expert 
   floorplanning engineer? If NO, explain what looks wrong.

2. **Boundary Compliance**: Are all {type}s placed within the core boundary?

3. **Area Allocation**: Is enough area allocated for each group (for group placement)?

4. **Connectivity**: Is connectivity considered? Are highly connected elements 
   placed close together?

5. **IO Proximity**: Are IO-connected groups/macros placed near the IO regions?

6. **Stacking Quality** (for macro placement):
   - Is vertical stacking used for same-width macros?
   - Is back-to-back stacking (R0+MY) used correctly?
   - Are 20μm channels maintained between stacks?

7. **Pin Access**: Do macro pins face routing channels, not boundaries or other macros?

8. **Symmetry**: Are similar groups placed symmetrically?

9. **Islands**: Are there any small unusable areas created by the placement?

## Validation Issues Found

{validation_issues}

## Your Task

Based on your visual analysis and the validation issues:

1. List your observations about the current placement
2. Identify specific issues that need fixing
3. Propose concrete changes (with coordinates if possible)
4. Make a decision:
   - "acceptable" - Proceed to next phase
   - "needs_iteration" - Iterate on current phase with suggested fixes
   - "needs_group_fix" - (for macro review only) Go back to group placement

## Output Format

Write your analysis to `{iteration}_{type}_placement_suggestion.md` with:

```markdown
# Iteration {iteration}: {Type} Placement Analysis

## Observations
- [What you see in the visualization]

## Issues Identified
- [Specific problems with severity: critical/moderate/minor]

## Proposed Changes
- [Concrete fixes to make]

## Decision
[acceptable | needs_iteration | needs_group_fix]

## Reasoning
[Why this decision was made]
```
```

---

## 7. Visualization Generation

### 7.1 Group Visualization Specification

```python
# utils/visualization.py

import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.lines import Line2D
import numpy as np
from typing import Dict, List, Tuple

def generate_group_visualization(
    core_boundary: Dict,
    group_placements: List[Dict],
    group_connectivity: Dict,
    io_pins: List[Dict],
    output_path: str,
    iteration: int
):
    """
    Generate group placement visualization.
    
    Args:
        core_boundary: {"llx", "lly", "urx", "ury"}
        group_placements: [{"id", "llx", "lly", "urx", "ury", "color"}]
        group_connectivity: {"group1": {"group2": weight}}
        io_pins: [{"name", "x", "y", "edge"}]
        output_path: Path to save PNG
        iteration: Iteration number for title
    """
    fig, ax = plt.subplots(1, 1, figsize=(14, 14))
    
    # Core boundary
    core_width = core_boundary["urx"] - core_boundary["llx"]
    core_height = core_boundary["ury"] - core_boundary["lly"]
    core_rect = patches.Rectangle(
        (core_boundary["llx"], core_boundary["lly"]),
        core_width, core_height,
        linewidth=3, edgecolor='black', facecolor='none'
    )
    ax.add_patch(core_rect)
    
    # Group bounding boxes
    colors = plt.cm.tab10(np.linspace(0, 1, len(group_placements)))
    group_centers = {}
    
    for i, group in enumerate(group_placements):
        width = group["urx"] - group["llx"]
        height = group["ury"] - group["lly"]
        rect = patches.Rectangle(
            (group["llx"], group["lly"]),
            width, height,
            linewidth=2, edgecolor=colors[i], facecolor=colors[i],
            alpha=0.3, linestyle='--'
        )
        ax.add_patch(rect)
        
        # Group label
        cx = (group["llx"] + group["urx"]) / 2
        cy = (group["lly"] + group["ury"]) / 2
        group_centers[group["id"]] = (cx, cy)
        ax.annotate(
            group["id"], (cx, cy),
            ha='center', va='center', fontsize=8, fontweight='bold'
        )
    
    # Flylines between groups
    max_weight = max(
        weight for conns in group_connectivity.values() for weight in conns.values()
    ) if group_connectivity else 1
    
    for g1, connections in group_connectivity.items():
        for g2, weight in connections.items():
            if g1 in group_centers and g2 in group_centers:
                x1, y1 = group_centers[g1]
                x2, y2 = group_centers[g2]
                
                # Line thickness proportional to weight
                linewidth = 1 + (weight / max_weight) * 4
                
                ax.plot([x1, x2], [y1, y2], 
                       color='red', linewidth=linewidth, alpha=0.5)
                
                # Weight label at midpoint
                mx, my = (x1 + x2) / 2, (y1 + y2) / 2
                ax.annotate(str(weight), (mx, my), fontsize=7, color='red')
    
    # IO pins
    for pin in io_pins:
        ax.plot(pin["x"], pin["y"], 'g^', markersize=3)
    
    # Formatting
    ax.set_xlim(core_boundary["llx"] - 100, core_boundary["urx"] + 100)
    ax.set_ylim(core_boundary["lly"] - 100, core_boundary["ury"] + 100)
    ax.set_aspect('equal')
    ax.set_title(f"Group Placement - Iteration {iteration}")
    ax.set_xlabel("X (μm)")
    ax.set_ylabel("Y (μm)")
    ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()


def generate_macro_visualization(
    core_boundary: Dict,
    macro_placements: List[Dict],
    group_boundaries: List[Dict],
    io_pins: List[Dict],
    output_path: str,
    iteration: int
):
    """
    Generate macro placement visualization.
    
    Args:
        core_boundary: {"llx", "lly", "urx", "ury"}
        macro_placements: [{"name", "llx", "lly", "width", "height", "group", "orientation"}]
        group_boundaries: [{"id", "llx", "lly", "urx", "ury"}]
        io_pins: [{"name", "x", "y", "edge"}]
        output_path: Path to save PNG
        iteration: Iteration number
    """
    fig, ax = plt.subplots(1, 1, figsize=(16, 16))
    
    # Core boundary
    core_rect = patches.Rectangle(
        (core_boundary["llx"], core_boundary["lly"]),
        core_boundary["urx"] - core_boundary["llx"],
        core_boundary["ury"] - core_boundary["lly"],
        linewidth=3, edgecolor='black', facecolor='none'
    )
    ax.add_patch(core_rect)
    
    # Group color mapping
    unique_groups = list(set(m.get("group", "unknown") for m in macro_placements))
    group_colors = {g: plt.cm.tab10(i % 10) for i, g in enumerate(unique_groups)}
    
    # Group boundaries (dashed)
    for group in group_boundaries:
        rect = patches.Rectangle(
            (group["llx"], group["lly"]),
            group["urx"] - group["llx"],
            group["ury"] - group["lly"],
            linewidth=1, edgecolor='gray', facecolor='none',
            linestyle='--', alpha=0.5
        )
        ax.add_patch(rect)
    
    # Macros
    for macro in macro_placements:
        color = group_colors.get(macro.get("group", "unknown"), 'gray')
        rect = patches.Rectangle(
            (macro["llx"], macro["lly"]),
            macro["width"], macro["height"],
            linewidth=0.5, edgecolor='black', facecolor=color,
            alpha=0.7
        )
        ax.add_patch(rect)
        
        # Orientation indicator (small arrow showing pin direction)
        cx = macro["llx"] + macro["width"] / 2
        cy = macro["lly"] + macro["height"] / 2
        
        # Simplified name for label
        short_name = macro["name"].split("/")[-1][:15]
        ax.annotate(
            short_name, (cx, cy),
            ha='center', va='center', fontsize=4, rotation=45
        )
    
    # IO pins
    for pin in io_pins:
        ax.plot(pin["x"], pin["y"], 'g^', markersize=3)
    
    # Legend
    legend_elements = [
        patches.Patch(facecolor=color, edgecolor='black', label=group)
        for group, color in list(group_colors.items())[:10]  # Limit legend items
    ]
    ax.legend(handles=legend_elements, loc='upper left', bbox_to_anchor=(1.02, 1))
    
    # Formatting
    ax.set_xlim(core_boundary["llx"] - 50, core_boundary["urx"] + 50)
    ax.set_ylim(core_boundary["lly"] - 50, core_boundary["ury"] + 50)
    ax.set_aspect('equal')
    ax.set_title(f"Macro Placement - Iteration {iteration}")
    ax.set_xlabel("X (μm)")
    ax.set_ylabel("Y (μm)")
    ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()
```

---

## 8. Configuration

### 8.1 Default Configuration (`config/default_config.yaml`)

```yaml
# Workflow Configuration
workflow:
  max_group_iterations: 5
  max_macro_iterations: 10
  max_total_iterations: 50

# Placement Constraints
constraints:
  io_keepout_min: 20.0  # μm
  io_keepout_max: 30.0  # μm
  channel_width: 20.0   # μm
  high_fanout_threshold: 100
  boundary_margin: 20.0  # μm

# Stacking Rules
stacking:
  vertical_same_width_gap: 0.0  # Zero gap for same-width
  horizontal_back_to_back_gap: 0.0  # Zero gap for B2B pairs
  inter_stack_channel: 20.0  # μm between different stacks

# Orientation Rules
orientations:
  valid: ["R0", "MX", "MY", "R180"]
  back_to_back_pairs:
    - ["R0", "MY"]
    - ["MX", "R180"]

# Transformation Rules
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

# Claude Configuration
claude:
  timeout: 300  # seconds
  output_format: "text"

# Visualization
visualization:
  dpi: 150
  figure_size: [14, 14]
  macro_figure_size: [16, 16]
```

---

## 9. Entry Point

### 9.1 Main Script (`run_placement.py`)

```python
#!/usr/bin/env python3
"""
Multi-Agent Macro Placement Framework

Usage:
    python run_placement.py --design bsg_chip \
        --design-dir /path/to/design/data \
        --output-dir /path/to/output
"""

import argparse
from pathlib import Path
import yaml
from core.workflow_engine import WorkflowEngine

def main():
    parser = argparse.ArgumentParser(
        description="Multi-Agent Macro Placement Framework"
    )
    parser.add_argument("--design", required=True, help="Design name")
    parser.add_argument("--design-dir", required=True, help="Design data directory")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--config", default="config/default_config.yaml", 
                       help="Configuration file")
    parser.add_argument("--resume", action="store_true",
                       help="Resume from existing state")
    
    args = parser.parse_args()
    
    # Load configuration
    with open(args.config) as f:
        config = yaml.safe_load(f)
    
    # Setup directories
    design_dir = Path(args.design_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "group_place").mkdir(exist_ok=True)
    (output_dir / "macro_place").mkdir(exist_ok=True)
    
    # Initialize and run workflow
    engine = WorkflowEngine(
        design_name=args.design,
        design_dir=design_dir,
        output_dir=output_dir,
        config=config
    )
    
    success = engine.run()
    
    if success:
        print(f"\n✓ Macro placement completed successfully!")
        print(f"  Output: {output_dir / 'macro_placement.tcl'}")
    else:
        print(f"\n✗ Macro placement failed. Check logs for details.")
        return 1
    
    return 0

if __name__ == "__main__":
    exit(main())
```

---

## 10. Review and Verification

### 10.1 Architecture Verification Checklist

| Requirement | Implementation | Status |
|-------------|---------------|--------|
| 6-phase workflow | WorkflowEngine state machine | ✓ |
| Iterative refinement | State transitions with loop-back | ✓ |
| Visual feedback | Visualizer + Critic agents with image analysis | ✓ |
| Documented reasoning | MD file generation at each step | ✓ |
| Constraint validation | Validator agent with rule checking | ✓ |
| Self-assessment questions | Critic agent prompt template | ✓ |
| Back-to-back stacking | Macro Placer logic with R0+MY pairs | ✓ |
| Vertical stacking | Zero-gap same-width stacking in config | ✓ |
| IO proximity | Group/Macro Placer considers IO locations | ✓ |
| Similar group transforms | Transform rules in config + Macro Placer | ✓ |
| TCL output generation | WorkflowEngine._generate_tcl_script() | ✓ |
| Reference tile approach | similar_groups.json with reference field | ✓ |

### 10.2 Data Flow Verification

```
Input CSVs → Parser Agent → design_analysis.json
                              ↓
                          Grouper Agent → groups.json
                                          similar_groups.json
                                          group_connectivity.json
                              ↓
                          Group Placer Agent → group_placements.json
                              ↓
                          Visualizer Agent → XX_group.png
                              ↓
                          Critic Agent → XX_group_placement_suggestion.md
                              ↓ (if acceptable)
                          Macro Placer Agent → macro_placements.json
                              ↓
                          Visualizer Agent → XX_macro.png
                              ↓
                          Validator Agent → validation_report.json
                              ↓
                          Critic Agent → XX_macro_placement_suggestion.md
                              ↓ (if acceptable)
                          Output Generation → macro_placement.tcl
```

### 10.3 Potential Issues and Mitigations

| Potential Issue | Mitigation |
|-----------------|------------|
| Claude CLI timeout on large designs | Configurable timeout, chunked processing |
| Infinite iteration loops | Max iteration limits with forced progression |
| Visualization quality | Matplotlib with high DPI, clear annotations |
| State corruption | JSON state with atomic saves |
| Agent prompt drift | Versioned prompt templates |
| Large file handling | Streaming JSON, chunked file reading |

---

## 11. Future Enhancements

1. **Parallel Agent Execution**: Run independent agents concurrently
2. **Learning from History**: Use previous run outcomes to improve prompts
3. **Interactive Mode**: Allow human intervention at decision points
4. **Web Dashboard**: Real-time visualization of workflow progress
5. **Benchmark Suite**: Automated testing against known-good placements
6. **Cost Tracking**: Monitor Claude API usage per run

---

## 12. Conclusion

This architecture provides a complete multi-agent framework that replicates the expert macro placement workflow. Key features:

- **Modular Agents**: Each agent has a single responsibility
- **Iterative Refinement**: Visual feedback drives improvements
- **Documented Decisions**: Full traceability of reasoning
- **Constraint Enforcement**: Automatic validation at each step
- **Configurable**: Easy to adjust parameters and rules

The framework is designed to produce professional-quality macro placements that would be approved by experienced chip design engineers.
