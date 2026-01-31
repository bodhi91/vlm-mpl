# VLM-MPL: Vision-Language Model Macro Placement Framework

## Overview

VLM-MPL is a multi-agent framework for automated macro placement in chip floorplanning. It leverages Large Language Models (LLMs) with vision capabilities to achieve human-like placement quality through iterative refinement and visual feedback.

---

## Table of Contents

### Core Components
- [Workflow Engine](./WORKFLOW_ENGINE.md) - Central orchestrator and state machine
- [State Manager](./STATE_MANAGER.md) - Shared state and persistence
- [Claude Interface](./CLAUDE_INTERFACE.md) - LLM invocation wrapper
- [Configuration](./CONFIGURATION.md) - YAML configuration system

### Agent Documentation
- [Parser Agent](./agents/PARSER_AGENT.md) - Design input parsing
- [Grouper Agent](./agents/GROUPER_AGENT.md) - Macro clustering
- [Group Placer Agent](./agents/GROUP_PLACER_AGENT.md) - Group bounding box allocation
- [Macro Placer Agent](./agents/MACRO_PLACER_AGENT.md) - Individual macro positioning
- [Visualizer Agent](./agents/VISUALIZER_AGENT.md) - Visualization generation
- [Validator Agent](./agents/VALIDATOR_AGENT.md) - Constraint checking
- [Critic Agent](./agents/CRITIC_AGENT.md) - Quality review and feedback

### Key Features
- [Visual Feedback Loop](./features/VISUAL_FEEDBACK.md) - LLM vision-based review
- [Group Refinement](./features/GROUP_REFINEMENT.md) - Dynamic regrouping mechanism

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                           VLM-MPL Architecture                                │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │                        WorkflowEngine                                │    │
│  │                    (State Machine Orchestrator)                      │    │
│  └───────────────────────────────┬─────────────────────────────────────┘    │
│                                  │                                          │
│  ┌───────────────────────────────┴──────────────────────────────────────┐   │
│  │                          StateManager                                 │   │
│  │                  (Shared State & Persistence)                         │   │
│  └───────────────────────────────┬──────────────────────────────────────┘   │
│                                  │                                          │
│  ┌────────┬────────┬────────┬────┴────┬────────┬────────┬────────┐         │
│  │        │        │        │         │        │        │        │         │
│  │ Parser │ Grouper│ Group  │  Macro  │ Visual │ Valid  │ Critic │         │
│  │  Agent │  Agent │ Placer │  Placer │ -izer  │ -ator  │  Agent │         │
│  │        │        │  Agent │   Agent │  Agent │  Agent │        │         │
│  └───┬────┴───┬────┴───┬────┴────┬────┴───┬────┴───┬────┴───┬────┘         │
│      │        │        │         │        │        │        │               │
│  ┌───┴────────┴────────┴─────────┴────────┴────────┴────────┴───┐          │
│  │                        ClaudeInterface                        │          │
│  │                    (LLM Invocation Layer)                     │          │
│  └───────────────────────────────────────────────────────────────┘          │
│                                                                              │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Workflow Overview

### Phase 1: Design Parsing

```
Input Files (CSV) → ParserAgent → design_analysis.json
                                → connectivity_summary.json
```

### Phase 2: Macro Grouping

```
design_analysis.json → GrouperAgent → groups.json
                                    → similar_groups.json
```

### Phase 3: Group Placement (Iterative)

```
                    ┌─────────────────────────────────────┐
                    │                                     │
                    ▼                                     │
groups.json → GroupPlacerAgent → group_placements.json   │
                    │                                     │
                    ▼                                     │
            VisualizerAgent → group_place/XX_group.png   │
                    │                                     │
                    ▼                                     │
              CriticAgent → decision ────────────────────┘
                    │                    (needs_iteration)
                    │ (acceptable)
                    ▼
```

### Phase 4: Macro Placement (Iterative)

```
group_placements.json → MacroPlacerAgent → macro_placements.json
                              │
                              ▼
                      VisualizerAgent → macro_place/XX_macro.png
                              │
                              ▼
                        ValidatorAgent → validation_report.json
                              │
                              ▼
                          CriticAgent → decision
```

### Phase 5: Output Generation

```
macro_placements.json → final_placement.tcl
                      → final_report.md
```

---

## Quick Start

### Prerequisites

- Python 3.8+
- Claude CLI authenticated (`claude --version`)
- Required packages: `pip install -r requirements.txt`

### Basic Usage

```bash
# Activate virtual environment
source /home/fetzfs_projects/EoH/bodhi/branch_agents/bo_env311/bin/activate

# Run placement
python run_placement.py \
    --design bsg_chip \
    --design-dir /path/to/design/data \
    --output-dir ./output/run1

# With custom config
python run_placement.py \
    --design ariane \
    --design-dir /path/to/ariane \
    --output-dir ./output/ariane_run1 \
    --config ./config/custom_config.yaml
```

### Command Line Options

| Option | Description | Default |
|--------|-------------|---------|
| `--design` | Design name | Required |
| `--design-dir` | Path to design CSV files | Required |
| `--output-dir` | Output directory | `./output` |
| `--config` | Configuration YAML file | `config/default_config.yaml` |
| `--max-group-iter` | Max group placement iterations | 5 |
| `--max-macro-iter` | Max macro placement iterations | 10 |

---

## Input File Format

### `{design}_macro.csv`

```csv
Name,Master,Width,Height,X,Y,Orient
macro_instance_1,SRAM_64x124_1rw,100.0,127.0,0,0,R0
macro_instance_2,SRAM_64x124_1rw,100.0,127.0,0,0,R0
```

### `{design}_fp.csv`

```csv
Type,llx,lly,urx,ury
core,0,0,2907.19,2906.4
die,0,0,2907.19,2906.4
```

### `{design}_io.csv`

```csv
Name,X,Y
clk,0,1453.0
reset,0,1200.0
data_in_0,100.5,0
```

---

## Output Structure

```
output/run1/
├── workflow_state.json          # Persistent state
├── design_analysis.json         # Parsed design data
├── groups.json                  # Group definitions
├── similar_groups.json          # Similar group sets
├── connectivity_summary.json    # Group-level connectivity
├── group_placements.json        # Group bounding boxes
├── macro_placements.json        # Individual macro positions
├── validation_report.json       # Constraint check results
├── 00_group_reason.md           # Grouping documentation
├── 01_group_placement.md        # Placement documentation
├── final_placement.tcl          # TCL placement script
├── final_report.md              # Summary report
├── group_place/                 # Group visualizations
│   ├── 01_group.png
│   ├── 02_group.png
│   └── ...
└── macro_place/                 # Macro visualizations
    ├── 01_macro.png
    ├── 02_macro.png
    └── ...
```

---

## Key Innovations

### 1. Visual Feedback Loop

Instead of numerical metrics alone, the Critic Agent analyzes placement **images** using Claude's vision:

```python
# Critic reviews placement visually
result = critic.invoke_with_image(
    prompt="Review this placement for quality issues",
    image_path="group_place/03_group.png"
)
```

**Benefits:**
- Human-like quality assessment
- Natural language feedback
- Context-aware suggestions

[Learn more →](./features/VISUAL_FEEDBACK.md)

### 2. Self-Assessment Questions

Each review includes structured self-assessment:

```
1. Does this look like expert placement? YES/NO
2. Are all groups within core boundary? YES/NO
3. Is enough area allocated? YES/NO
4. Is connectivity considered? YES/NO
5. Are IO groups near edges? YES/NO
```

### 3. Dynamic Group Refinement

When placement proves difficult, the framework can **regroup**:

- Merge similar groups to reduce overhead
- Split large groups that don't fit
- Adapt to physical constraints dynamically

[Learn more →](./features/GROUP_REFINEMENT.md)

### 4. Reference + Transform Strategy

For symmetric designs, only **reference groups** are placed with LLM guidance. Similar groups receive **transformed copies**:

```
Reference: y_0__x_0_dcache  (placed by LLM)
           ↓ mirror_y
           y_0__x_1_dcache
           ↓ mirror_x
           y_1__x_0_dcache
           ↓ rotate_180
           y_1__x_1_dcache
```

---

## Configuration

### Key Configuration Options

```yaml
workflow:
  max_group_iterations: 5      # Group placement retries
  max_macro_iterations: 10     # Macro placement retries

constraints:
  boundary_margin: 20.0        # Core edge margin (μm)
  channel_width: 20.0          # Routing channel width (μm)
  io_keepout_min: 20.0         # IO clearance (μm)

claude:
  timeout: 1800                # CLI timeout (seconds)
```

[Full configuration reference →](./CONFIGURATION.md)

---

## Agent Summary

| Agent | Role | LLM Usage |
|-------|------|-----------|
| **Parser** | Parse CSV files, build connectivity | No |
| **Grouper** | Cluster macros, find similar groups | Yes (analysis) |
| **GroupPlacer** | Allocate group bounding boxes | Yes (placement) |
| **MacroPlacer** | Position individual macros | Yes (placement) |
| **Visualizer** | Generate PNG visualizations | No |
| **Validator** | Check constraint violations | No |
| **Critic** | Review placements, provide feedback | Yes (vision) |

---

## Logging

The framework uses Python logging with timestamps:

```
2026-01-31 10:00:00,000 - agents.parser_agent - INFO - Parsed 220 macros
2026-01-31 10:00:05,000 - agents.grouper_agent - INFO - Created 28 groups
2026-01-31 10:00:30,000 - core.claude_interface - INFO - Claude CLI completed in 25.3s
2026-01-31 10:00:35,000 - core.workflow_engine - INFO - State transition: placing_groups -> groups_placed
```

---

## Troubleshooting

### Claude CLI Timeout

**Symptom:** "Claude CLI timed out after 600 seconds"

**Solution:** Increase timeout in config:
```yaml
claude:
  timeout: 1800  # 30 minutes
```

### Infinite Regrouping Loop

**Symptom:** "Area check failed, triggering regrouping" repeating

**Solution:** The framework automatically bypasses after 3 failed refinement attempts. If persistent, check if design has feasible macro utilization.

### JSON Parse Error

**Symptom:** "JSON parse error: Extra data"

**Solution:** The framework uses robust JSON extraction that handles LLM explanatory text. If persistent, check Claude CLI output format.

---

## Development

### Adding a New Agent

1. Create `agents/new_agent.py` extending `BaseAgent`
2. Implement `execute(context)` method
3. Register in `WorkflowEngine._init_agents()`
4. Add state transitions in `_handlers`

### Running Tests

```bash
pytest tests/ -v
```

---

## License

[Specify license]

---

## Contributors

[Specify contributors]
