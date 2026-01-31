# Workflow Engine

## Overview

The `WorkflowEngine` is the central orchestrator of the VLM-MPL framework. It implements a finite state machine that manages transitions between workflow phases, coordinates agent execution, and handles iterative refinement loops.

**Source File**: `core/workflow_engine.py`

---

## State Machine

### Workflow States

The engine manages 16 distinct states defined in `WorkflowState` enum:

```
INITIALIZED → PARSING → PARSED → GROUPING → GROUPED
                                      ↓
                              PLACING_GROUPS
                                      ↓
                              GROUPS_PLACED
                                      ↓
                              REVIEWING_GROUPS ←──────┐
                                      ↓               │
                          ┌─── [decision] ───┐        │
                          ↓                  ↓        │
                  REFINING_GROUPS    PLACING_MACROS   │
                          ↓                  ↓        │
                          └─────────────────►│        │
                                             ↓        │
                                      MACROS_PLACED   │
                                             ↓        │
                                      VALIDATING      │
                                             ↓        │
                                      VALIDATED       │
                                             ↓        │
                                   REVIEWING_MACROS ──┘
                                             ↓
                                   [acceptable]
                                             ↓
                                  GENERATING_OUTPUT
                                             ↓
                                      COMPLETED
```

### State Transitions

| Current State | Agent | Next State(s) | Condition |
|--------------|-------|---------------|-----------|
| `INITIALIZED` | - | `PARSING` | Always |
| `PARSING` | ParserAgent | `PARSED` / `FAILED` | Success/failure |
| `PARSED` | - | `GROUPING` | Always |
| `GROUPING` | GrouperAgent | `GROUPED` / `FAILED` | Success/failure |
| `GROUPED` | - | `PLACING_GROUPS` | Always (increments iteration) |
| `PLACING_GROUPS` | GroupPlacerAgent | `GROUPS_PLACED` / `REFINING_GROUPS` | Success / area check failed |
| `GROUPS_PLACED` | - | `REVIEWING_GROUPS` | Always |
| `REVIEWING_GROUPS` | CriticAgent | `PLACING_MACROS` / `PLACING_GROUPS` / `REFINING_GROUPS` | Decision-based |
| `REFINING_GROUPS` | GrouperAgent | `PLACING_GROUPS` | After merge/split |
| `PLACING_MACROS` | MacroPlacerAgent | `MACROS_PLACED` / `FAILED` | Success/failure |
| `MACROS_PLACED` | - | `VALIDATING` | Always |
| `VALIDATING` | ValidatorAgent | `VALIDATED` | Always |
| `VALIDATED` | - | `REVIEWING_MACROS` | Always |
| `REVIEWING_MACROS` | CriticAgent | `GENERATING_OUTPUT` / `PLACING_MACROS` / `PLACING_GROUPS` | Decision-based |
| `GENERATING_OUTPUT` | - | `COMPLETED` | Always |

---

## Key Methods

### `run()`

Main workflow execution loop:

```python
def run(self) -> bool:
    """Run the workflow until completion or failure."""
    self._init_agents()
    
    while iteration < max_iterations:
        current_state = self.state_manager.get_state()
        
        if current_state == WorkflowState.COMPLETED:
            return True
        if current_state == WorkflowState.FAILED:
            return False
        
        handler = self._handlers.get(current_state)
        handler()  # Execute state handler
        
        iteration += 1
```

### State Handlers

Each state has a dedicated handler method:

```python
self._handlers = {
    WorkflowState.INITIALIZED: self._handle_initialized,
    WorkflowState.PARSING: self._handle_parsing,
    WorkflowState.GROUPED: self._handle_grouped,
    WorkflowState.PLACING_GROUPS: self._handle_placing_groups,
    WorkflowState.REVIEWING_GROUPS: self._handle_reviewing_groups,
    WorkflowState.REFINING_GROUPS: self._handle_refining_groups,
    # ... more handlers
}
```

---

## Iteration Control

### Group Placement Iteration

The engine supports iterative refinement of group placement:

```python
def _handle_reviewing_groups(self):
    result = self._agents["critic"].execute({
        "type": "group",
        "iteration": iteration,
        "max_iterations": max_iterations
    })
    
    decision = result.get("decision", "acceptable")
    
    if decision == "acceptable":
        # Proceed to macro placement
        self.state_manager.transition_to(WorkflowState.PLACING_MACROS)
    elif decision == "needs_regrouping":
        # Store merge/split suggestions
        self.state_manager.state["pending_refinement"] = {...}
        self.state_manager.transition_to(WorkflowState.REFINING_GROUPS)
    else:  # needs_iteration
        # Iterate on group placement
        self.state_manager.increment_group_iteration()
        self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
```

### Iteration Limits

| Parameter | Default | Purpose |
|-----------|---------|---------|
| `max_group_iterations` | 5 | Maximum group placement refinement cycles |
| `max_macro_iterations` | 10 | Maximum macro placement refinement cycles |
| `max_total_iterations` | 50 | Safety limit for entire workflow |

---

## Error Recovery

### Layer 1: Proactive Area Check

Before group placement, the engine checks if groups can fit:

```python
def _handle_placing_groups(self):
    if not bypass_area_check:
        result = self._agents["group_placer"].execute(...)
        
        if result.get("needs_regrouping"):
            # Area check failed, trigger regrouping
            self.state_manager.state["pending_refinement"] = {
                "merge_suggestions": result.get("merge_suggestions", [])
            }
            self.state_manager.transition_to(WorkflowState.REFINING_GROUPS)
            return
```

### Layer 2: Persistent Overlap Detection

After 3+ iterations without progress, automatic regrouping is triggered:

```python
if iteration >= 3:
    improvement = (prev_overlaps - current_overlaps) / max(prev_overlaps, 1)
    
    if current_overlaps > 0 and improvement < 0.2:
        # Less than 20% improvement, trigger regrouping
        merge_suggestions = self._generate_auto_merge_suggestions()
        self.state_manager.transition_to(WorkflowState.REFINING_GROUPS)
```

### Layer 3: Exhausted Merge Bypass

When all merge options are exhausted:

```python
def _handle_refining_groups(self):
    if not changes_applied:
        failed_refinement_count += 1
        
        if failed_refinement_count >= 3:
            # Exhausted all merge options
            self.state_manager.state["bypass_area_check"] = True
            # Continue with constrained placement
```

---

## Agent Initialization

Agents are initialized lazily on first workflow run:

```python
def _init_agents(self):
    if self._agents_initialized:
        return
    
    self._agents = {
        "parser": ParserAgent(state_manager, claude, config, design_dir),
        "grouper": GrouperAgent(state_manager, claude, config),
        "group_placer": GroupPlacerAgent(state_manager, claude, config),
        "macro_placer": MacroPlacerAgent(state_manager, claude, config),
        "visualizer": VisualizerAgent(state_manager, claude, config),
        "validator": ValidatorAgent(state_manager, claude, config),
        "critic": CriticAgent(state_manager, claude, config)
    }
    
    self._agents_initialized = True
```

---

## Output Generation

### TCL Script Generation

```python
def _generate_tcl_script(self):
    placements = self.state_manager.load_json("macro_placements.json")
    
    tcl_lines = [
        f"# {design_name} Macro Placement Script",
        f"# Generated by Multi-Agent Macro Placement Framework",
    ]
    
    for placement in placements.get("placements", []):
        tcl_lines.append(
            f'place_macro "{placement["macro_name"]}" '
            f'{placement["llx"]:.3f} {placement["lly"]:.3f} '
            f'"{placement["orientation"]}"'
        )
```

### Final Report

A markdown report is generated with:
- Design summary (macros, area, utilization)
- Workflow summary (iterations, timestamps)
- Validation results (overlaps, violations)
- Agent action history

---

## Resume Capability

The workflow can be resumed from any state:

```python
def resume(self) -> bool:
    current_state = self.state_manager.get_state()
    
    if current_state in (WorkflowState.COMPLETED, WorkflowState.FAILED):
        return False
    
    return self.run()  # Continue from current state
```

State is persisted to `workflow_state.json` after each transition.

---

## Sequence Diagram

```
┌──────────┐    ┌────────────┐    ┌─────────────┐    ┌──────────────┐
│  Engine  │    │   Parser   │    │   Grouper   │    │ GroupPlacer  │
└────┬─────┘    └─────┬──────┘    └──────┬──────┘    └──────┬───────┘
     │                │                  │                  │
     │  execute()     │                  │                  │
     │───────────────▶│                  │                  │
     │                │                  │                  │
     │  {success}     │                  │                  │
     │◀───────────────│                  │                  │
     │                │                  │                  │
     │                │   execute()      │                  │
     │────────────────┼─────────────────▶│                  │
     │                │                  │                  │
     │                │   {groups}       │                  │
     │◀───────────────┼──────────────────│                  │
     │                │                  │                  │
     │                │                  │   execute()      │
     │────────────────┼──────────────────┼─────────────────▶│
     │                │                  │                  │
     │                │                  │   {placements}   │
     │◀───────────────┼──────────────────┼──────────────────│
     │                │                  │                  │
     ▼                ▼                  ▼                  ▼
```
