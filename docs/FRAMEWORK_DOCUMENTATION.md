# VLM-MPL: Vision-Language Model Multi-Agent Macro Placement Framework

## Overview

VLM-MPL is a sophisticated multi-agent system for automated macro placement in chip floorplanning. The framework leverages Large Language Models (specifically Claude) with vision capabilities to perform intelligent, iterative placement optimization through a coordinated team of specialized agents.

**Key Innovation**: Unlike traditional algorithmic approaches, VLM-MPL uses natural language reasoning and visual feedback loops to make placement decisions, enabling human-like understanding of design intent and quality assessment.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Detailed Documentation](#detailed-documentation)
3. [Getting Started](#getting-started)
4. [Configuration](#configuration)
5. [Output Files](#output-files)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           VLM-MPL Framework                                  │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌─────────────────────┐     ┌─────────────────────────────────────────┐   │
│  │   Workflow Engine   │────▶│            State Manager                │   │
│  │  (Orchestration)    │◀────│  (Persistence & Coordination)           │   │
│  └─────────────────────┘     └─────────────────────────────────────────┘   │
│            │                                                                │
│            ▼                                                                │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                        Agent Layer                                   │   │
│  │  ┌──────────┐ ┌──────────┐ ┌─────────────┐ ┌─────────────────┐      │   │
│  │  │ Parser   │ │ Grouper  │ │ GroupPlacer │ │  MacroPlacer    │      │   │
│  │  │ Agent    │ │ Agent    │ │ Agent       │ │  Agent          │      │   │
│  │  └──────────┘ └──────────┘ └─────────────┘ └─────────────────┘      │   │
│  │  ┌──────────┐ ┌──────────┐ ┌─────────────┐                          │   │
│  │  │Visualizer│ │Validator │ │   Critic    │                          │   │
│  │  │ Agent    │ │ Agent    │ │   Agent     │                          │   │
│  │  └──────────┘ └──────────┘ └─────────────┘                          │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│            │                                                                │
│            ▼                                                                │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                     Claude Interface                                 │   │
│  │           (LLM Invocation with Vision Support)                       │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Workflow Phases

The framework operates in five major phases:

| Phase | Primary Agent | Description |
|-------|--------------|-------------|
| **1. Parsing** | ParserAgent | Extract design data from CSV files |
| **2. Grouping** | GrouperAgent | Cluster macros into logical groups |
| **3. Group Placement** | GroupPlacerAgent + CriticAgent | Place group bounding boxes |
| **4. Macro Placement** | MacroPlacerAgent + CriticAgent | Place individual macros |
| **5. Validation & Output** | ValidatorAgent | Validate and generate TCL |

---

## Detailed Documentation

### Core Components

| Document | Description |
|----------|-------------|
| [Workflow Engine](./WORKFLOW_ENGINE.md) | State machine orchestration, phase transitions, iteration control |
| [State Manager](./STATE_MANAGER.md) | Shared state, persistence, iteration tracking |
| [Claude Interface](./CLAUDE_INTERFACE.md) | LLM invocation, vision support, timeout handling |
| [Configuration System](./CONFIGURATION.md) | YAML configuration, constraints, parameters |

### Agent Documentation

| Agent | Document | Primary Responsibility |
|-------|----------|----------------------|
| Parser | [Parser Agent](./agents/PARSER_AGENT.md) | Design file parsing, connectivity extraction |
| Grouper | [Grouper Agent](./agents/GROUPER_AGENT.md) | Macro clustering, similarity detection |
| GroupPlacer | [Group Placer Agent](./agents/GROUP_PLACER_AGENT.md) | Bounding box allocation |
| MacroPlacer | [Macro Placer Agent](./agents/MACRO_PLACER_AGENT.md) | Individual macro positioning |
| Visualizer | [Visualizer Agent](./agents/VISUALIZER_AGENT.md) | PNG generation for feedback |
| Validator | [Validator Agent](./agents/VALIDATOR_AGENT.md) | Constraint checking |
| Critic | [Critic Agent](./agents/CRITIC_AGENT.md) | Visual review, quality scoring |

### Key Features

| Feature | Document | Description |
|---------|----------|-------------|
| Visual Feedback Loop | [VISUAL_FEEDBACK.md](./features/VISUAL_FEEDBACK.md) | LLM-based image analysis |
| Group Refinement | [GROUP_REFINEMENT.md](./features/GROUP_REFINEMENT.md) | Merge/split operations |
| Quality Scoring | [QUALITY_SCORING.md](./features/QUALITY_SCORING.md) | Symmetry, compactness metrics |
| Constraint System | [CONSTRAINTS.md](./features/CONSTRAINTS.md) | Overlap, IO, channel checks |

---

## Getting Started

### Prerequisites

- Python 3.11+
- Claude CLI installed and authenticated
- Required Python packages (see `requirements.txt`)

### Installation

```bash
# Clone and setup
cd vlm-mpl
pip install -r requirements.txt

# Verify Claude CLI
claude --version
```

### Basic Usage

```bash
# Run placement for a design
python run_placement.py \
    --design bsg_chip \
    --design-dir /path/to/design/data \
    --output-dir ./output/run1

# Resume interrupted run
python run_placement.py \
    --output-dir ./output/run1 \
    --resume

# Dry run (no Claude CLI)
python run_placement.py \
    --design bsg_chip \
    --design-dir /path/to/data \
    --output-dir ./output/test \
    --dry-run
```

### Input Files

The framework expects these CSV files in the design directory:

| File | Description |
|------|-------------|
| `{design}_fp.csv` | Floorplan boundaries (core, die) |
| `{design}_macro.csv` | Macro instances with dimensions |
| `{design}_io.csv` | IO pin locations |
| `{design}_nets.csv` | Net connectivity |
| `{design}_master_dims.csv` | Master cell dimensions |
| `{design}_master_pins.csv` | Master cell pin locations |

---

## Configuration

See [Configuration System](./CONFIGURATION.md) for full details.

### Key Configuration Parameters

```yaml
workflow:
  max_group_iterations: 5      # Group placement refinement limit
  max_macro_iterations: 10     # Macro placement refinement limit

constraints:
  io_keepout_min: 20.0         # Minimum IO clearance (μm)
  channel_width: 20.0          # Routing channel width (μm)
  boundary_margin: 20.0        # Core boundary margin (μm)

claude:
  timeout: 1800                # 30 minutes per LLM call
```

---

## Output Files

After a successful run, the output directory contains:

| File | Description |
|------|-------------|
| `macro_placement.tcl` | Final placement TCL script |
| `macro_placements.json` | Machine-readable placements |
| `placement_report.md` | Human-readable summary |
| `validation_report.json` | Constraint check results |
| `group_place/` | Group placement visualizations |
| `macro_place/` | Macro placement visualizations |

---

## Contributing

See the detailed documentation for each component to understand the implementation details before contributing.

---

## License

[Add license information here]
