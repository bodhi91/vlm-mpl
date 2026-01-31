# Visual Feedback Loop

## Overview

The Visual Feedback Loop is the core innovation of VLM-MPL that differentiates it from traditional placement tools. Instead of relying solely on numerical metrics, the framework uses Claude's **vision capabilities** to analyze placement images like a human engineer would.

---

## The Problem with Traditional Approaches

Traditional macro placement evaluation relies on metrics like:
- Total wirelength
- Overlap count
- Boundary violations
- Congestion estimates

**Limitations**:
- Cannot capture "aesthetic" quality (symmetry, balance)
- Miss subtle issues visible to human experts
- Require hand-tuned thresholds
- Don't provide actionable feedback

---

## VLM-MPL's Visual Approach

### The Feedback Loop

```
┌─────────────────────────────────────────────────────────────────────┐
│                    Visual Feedback Loop                              │
│                                                                      │
│  ┌──────────────┐     ┌──────────────┐     ┌──────────────┐         │
│  │   Placer     │────▶│  Visualizer  │────▶│    Critic    │         │
│  │   Agent      │     │    Agent     │     │    Agent     │         │
│  └──────────────┘     └──────────────┘     └──────────────┘         │
│         ▲                                         │                  │
│         │                                         │                  │
│         │         ┌──────────────────┐           │                  │
│         │         │  Issues &        │           │                  │
│         └─────────│  Suggestions     │◀──────────┘                  │
│                   └──────────────────┘                               │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

### Step-by-Step Flow

1. **Placer Agent** generates a placement (group or macro positions)
2. **Visualizer Agent** renders the placement as a PNG image
3. **Critic Agent** analyzes the image using Claude's vision
4. **Critic** answers self-assessment questions
5. **Critic** identifies issues and suggests fixes
6. **Critic** makes a decision: `acceptable`, `needs_iteration`, or `needs_regrouping`
7. If iteration needed, issues are passed back to Placer for next attempt

---

## Image Generation

### Group Placement Visualization

The Visualizer creates annotated images showing:

```python
def _generate_group_visualization(self, iteration: int):
    # Create figure
    fig, ax = plt.subplots(figsize=(14, 14))
    
    # Draw core boundary (thick black line)
    self._draw_core_boundary(ax, core)
    
    # Draw group bounding boxes (colored, semi-transparent)
    for i, placement in enumerate(placements):
        color = self.colors[i % len(self.colors)]
        self._draw_group_box(ax, placement, color)
        # Add group ID label at center
    
    # Draw flylines (red lines between connected groups)
    self._draw_flylines(ax, group_centers, connectivity)
    
    # Draw IO pins (green triangles)
    self._draw_io_pins(ax, io_pins)
    
    # Save as PNG
    plt.savefig(output_path, dpi=150)
```

### Visualization Components

| Element | Visual | Purpose |
|---------|--------|---------|
| Core Boundary | Thick black rectangle | Shows placement area |
| Group Boxes | Colored semi-transparent rectangles | Shows group positions |
| Group Labels | Centered text in boxes | Identifies each group |
| Flylines | Red lines with weight labels | Shows connectivity |
| IO Pins | Green triangles | Shows IO locations |

---

## Vision-Based Review

### Prompt Structure

The Critic sends a structured prompt with the image:

```python
prompt = f"""You are the Critic Agent reviewing a {review_type} placement visualization.

## Self-Assessment Questions

Answer each question with YES or NO, followed by a brief explanation:

1. Does this group placement look like it was done by an expert floorplanning engineer?
2. Are all groups placed within the core boundary?
3. Is enough area allocated for each group?
4. Is group connectivity considered (highly connected groups close together)?
5. Are groups connected to IOs placed near the IO regions?

## CRITICAL: Group Overlap Status

- **Group Overlaps: 5**
- Overlapping groups:
  - y_0__x_0_dcache_data overlaps y_0__x_0_icache_data by 50x30μm

## Quality Assessment (if no overlaps)

Current Quality Score: 68.5/100

| Metric | Score |
|--------|-------|
| Symmetry | ⚠️ 65 |
| Compactness | ✅ 82 |
| Alignment | ❌ 45 |

## Context

- Current iteration: 3
- Maximum iterations: 5

## Your Task

1. Answer each self-assessment question
2. For any "NO" answer, provide a SPECIFIC, ACTIONABLE fix
3. Only mark "needs_iteration" if there are FIXABLE issues
4. Decision options: acceptable, needs_iteration, needs_regrouping

Output your decision as the last line: DECISION: <decision>
"""

# Send with image
response = self.invoke_with_image(prompt, str(viz_path))
```

### Image Invocation

```python
def invoke_with_image(self, prompt: str, image_path: str) -> str:
    """Invoke Claude with an image for visual analysis."""
    
    if not Path(image_path).exists():
        raise FileNotFoundError(f"Image not found: {image_path}")
    
    # Build file list with image first
    files = [str(image_path)]
    
    # Claude will analyze the image as part of its response
    return self.invoke(prompt=prompt, add_files=files)
```

---

## Claude's Visual Analysis

### What Claude Can "See"

1. **Spatial Relationships**
   - Group positions relative to core
   - Overlap between boxes
   - Quadrant organization

2. **Quality Aspects**
   - Symmetry of placement
   - Alignment of edges
   - Balance of sizes

3. **Design Intent**
   - Tile structure (2x2 arrangement)
   - Component clustering
   - IO proximity

### Example Claude Response

```
## Self-Assessment Questions

1. Does this look like expert placement? **NO** - The placement shows 
   significant overlaps between groups in the bottom-right quadrant.

2. Are all groups within core boundary? **YES** - All groups are 
   contained within the core area.

3. Is enough area allocated? **NO** - The y_0__x_0_dcache_data group 
   appears too small. It should be at least 540x536μm but is only 
   allocated 400x400μm.

4. Is connectivity considered? **YES** - Highly connected groups 
   (dcache_data and dcache_tag) are placed adjacent to each other.

5. Are IO groups near edges? **YES** - Groups with IO connections 
   are placed near the bottom edge where IO pins are located.

## Issues Identified

1. **CRITICAL OVERLAP**: y_0__x_0_dcache_data overlaps y_0__x_0_icache_data 
   by approximately 50μm in the X direction.
   - **FIX**: Move y_0__x_0_icache_data RIGHT by 60μm (set llx to 2328)

2. Symmetry issue: The y_0__x_1 quadrant groups are not mirroring 
   the y_0__x_0 arrangement.

DECISION: needs_iteration
```

---

## Accumulated Learning

The framework uses iteration history to avoid repeating mistakes:

```python
# Add to prompt
history = self.state_manager.get_issue_history(phase="group_placement", limit=3)

prompt += "\n## Previous Iterations (what's already been tried)\n"
for h in history:
    prompt += f"- Iteration {h['iteration']}: {', '.join(h['issues'][:3])}\n"

prompt += "\nIf the same issues keep appearing, consider marking 'acceptable' "
prompt += "- the issue may not be fixable at this stage.\n"
```

---

## Quality Score Integration

When no overlaps exist, the Critic calculates quality metrics:

```python
if overlap_count == 0:
    quality_score, breakdown = self._calculate_quality_score()
    
    if quality_score >= 80:
        prompt += """
**Quality is GOOD.** Mark as "acceptable" unless you see critical visual issues.
"""
    else:
        worst_metrics = sorted(breakdown.items(), key=lambda x: x[1])[:2]
        prompt += f"""
**Quality needs improvement.** Focus on:
- {worst_metrics[0][0]}: {quality_tips[worst_metrics[0][0]]}
- {worst_metrics[1][0]}: {quality_tips[worst_metrics[1][0]]}

Mark 'needs_iteration' ONLY if you can suggest SPECIFIC improvements.
"""
```

---

## Actionable Feedback

### Good vs Bad Feedback

**BAD Feedback** (vague):
- "The placement has issues"
- "Pins don't face routing channels"
- "Overlaps need to be fixed"

**GOOD Feedback** (actionable):
- "Move y_0__x_0_icache_data RIGHT by 60μm (set llx=2328)"
- "Shift y_0__x_0_dcache_tag UP by 100μm to create routing channel"
- "Merge y_0__x_0_dcache_tag with y_0__x_0_icache_tag - both too small alone"

The prompt explicitly guides Claude to provide actionable feedback:

```python
prompt += """
## Your Task

2. For any "NO" answer, provide a SPECIFIC, ACTIONABLE fix. Example:
   - BAD: "Pins don't face routing channels"
   - GOOD: "Move macro X 50μm left so its pins face the channel between groups A and B"
"""
```

---

## Benefits of Visual Feedback

### 1. Human-Like Understanding

Claude can understand design intent the way a human would:
- "This looks like a 2x2 tile structure"
- "The L2S modules are larger and should be on the edges"
- "Groups in the same tile should stay together"

### 2. Contextual Reasoning

Claude considers the full picture:
- Sees overlaps in context of overall layout
- Understands trade-offs (fix overlap vs maintain symmetry)
- Can prioritize critical issues

### 3. Natural Language Communication

Issues and fixes are expressed in plain English:
- Easy for humans to review
- Directly usable by LLM placement agents
- Creates human-readable documentation

### 4. Iteration Awareness

The feedback loop learns from history:
- Avoids suggesting already-tried fixes
- Knows when to accept "good enough"
- Escalates to regrouping when stuck

---

## Limitations and Mitigations

### LLM Limitations

| Limitation | Mitigation |
|------------|------------|
| May miss small overlaps | Supplement with algorithmic overlap detection |
| Inconsistent responses | Parse carefully, extract structured data |
| May hallucinate issues | Cross-check with validation agent |
| Slow (30+ seconds/call) | Timeout handling, caching, retry logic |

### Fallback Mechanism

If vision analysis fails, fall back to data-based review:

```python
if viz_path.exists():
    result = self._review_with_vision(...)
else:
    result = self._review_from_data(...)  # Use validation metrics only
```
