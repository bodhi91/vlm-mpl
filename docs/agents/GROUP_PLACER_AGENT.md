# Group Placer Agent

## Overview

The `GroupPlacerAgent` assigns bounding box regions for each macro group on the floorplan. This is a critical step that determines the overall placement topology before individual macros are positioned.

**Source File**: `agents/group_placer_agent.py`

---

## Responsibilities

1. **Bounding Box Allocation** - Calculate and assign regions for each group
2. **Area Feasibility Check** - Verify groups can fit in core area
3. **Quadrant-Based Placement** - Place groups in their tile quadrants
4. **LLM-Guided Placement** - Use Claude for intelligent positioning
5. **Overlap Resolution** - Detect and report group overlaps
6. **Connectivity Optimization** - Place connected groups nearby

---

## Placement Strategy

### Two-Level Approach

1. **Proactive Area Check** - Before placement, verify feasibility
2. **LLM-Guided Placement** - Use Claude to generate positions

### Quadrant Rules

For tile-based designs, groups are placed in their corresponding quadrants:

```
┌─────────────────┬─────────────────┐
│                 │                 │
│   y_1__x_1_*    │   y_1__x_0_*    │
│   (Top-Left)    │   (Top-Right)   │
│                 │                 │
├─────────────────┼─────────────────┤
│                 │                 │
│   y_0__x_1_*    │   y_0__x_0_*    │
│  (Bottom-Left)  │ (Bottom-Right)  │
│                 │                 │
└─────────────────┴─────────────────┘
```

---

## Area Feasibility Check

Before attempting placement, the agent checks if groups can physically fit:

```python
def _check_area_feasibility(self, groups, core_boundary, macro_by_name):
    """Check if groups can feasibly fit in the core area."""
    core_area = core_width * core_height
    
    total_min_area = 0
    for group in groups:
        min_width, min_height = self._calculate_min_bbox(group_macros)
        min_width += 2 * boundary_margin
        min_height += 2 * boundary_margin
        total_min_area += min_width * min_height
    
    utilization = total_min_area / core_area
    UTILIZATION_THRESHOLD = 0.95
    
    if utilization > UTILIZATION_THRESHOLD:
        return {
            "needs_regrouping": True,
            "reason": f"Groups need {utilization:.1%} of core (max {UTILIZATION_THRESHOLD:.0%})",
            "merge_suggestions": self._generate_merge_suggestions(groups, similar_sets)
        }
    
    return {"needs_regrouping": False, "utilization": utilization}
```

### Merge Suggestion Generation

When area check fails:

```python
def _generate_merge_suggestions(self, groups, similar_sets, group_areas):
    """Generate merge suggestions from similar groups."""
    suggestions = []
    
    # Prioritize similar groups (same macro count/types)
    for group_set in sorted(similar_sets, key=lambda x: len(x["groups"]), reverse=True):
        set_groups = group_set.get("groups", [])
        if len(set_groups) >= 2:
            suggestions.append({
                "group1": set_groups[0],
                "group2": set_groups[1],
                "reason": f"Similar groups with {group_set['macro_count']} macros each"
            })
    
    # If no similar groups, merge smallest
    if not suggestions and len(groups) >= 2:
        sorted_groups = sorted(group_areas, key=lambda x: x["macro_count"])
        suggestions.append({
            "group1": sorted_groups[0]["id"],
            "group2": sorted_groups[1]["id"],
            "reason": "Smallest groups - merge to reduce total count"
        })
    
    return suggestions
```

---

## LLM-Guided Placement

### Prompt Construction

```python
def _place_groups_with_llm(self, groups, core_boundary, similar_groups, 
                           connectivity, io_connections, io_pins, issues, macro_by_name):
    """Use Claude LLM for intelligent group placement."""
    
    # Build group summary with minimum dimensions
    group_summary = []
    for g in groups:
        min_width, min_height = self._calculate_min_bbox(group_macros)
        group_summary.append({
            "id": g["id"],
            "tile": g.get("tile", ""),
            "macro_count": g["macro_count"],
            "min_width": round(min_width, 0),
            "min_height": round(min_height, 0)
        })
    
    prompt = f"""You are an expert chip floorplanning engineer.

## Core Boundary: {core_width:.0f} x {core_height:.0f}

## Previous Placement (adjust from these - don't start over!)
{previous_positions}

## Overlaps to Fix
{issues_context}

## Groups (min_width x min_height required)
{json.dumps(group_summary)}

## Quadrant Rules
- y_0__x_0_* → BOTTOM-RIGHT (llx >= {half_width:.0f}, lly < {half_height:.0f})
- y_0__x_1_* → BOTTOM-LEFT (llx < {half_width:.0f}, lly < {half_height:.0f})
- y_1__x_0_* → TOP-RIGHT (llx >= {half_width:.0f}, lly >= {half_height:.0f})
- y_1__x_1_* → TOP-LEFT (llx < {half_width:.0f}, lly >= {half_height:.0f})

Output ONLY a JSON array:
[{{"id": "...", "llx": ..., "lly": ..., "urx": ..., "ury": ...}}, ...]"""
    
    response = self.invoke_claude(prompt)
    placements = self._extract_json_array(response)
    return placements
```

### Incremental Adjustment

When iterating, previous positions are provided as a starting point:

```python
if prev_placements:
    previous_positions_context = "\n## PREVIOUS PLACEMENT (ADJUST FROM THESE)\n"
    previous_positions_context += "Make INCREMENTAL adjustments, don't create completely new layout:\n"
    for p in prev:
        previous_positions_context += f"- {p['id']}: ({p['llx']:.0f},{p['lly']:.0f})-({p['urx']:.0f},{p['ury']:.0f})\n"
```

---

## Minimum Bounding Box Calculation

```python
def _calculate_min_bbox(self, macros, channel_width, boundary_margin) -> Tuple[float, float]:
    """Calculate minimum bounding box dimensions for a group of macros."""
    
    # Group by master type (same dimensions)
    by_master = defaultdict(list)
    for m in macros:
        key = (round(m["width"], 2), round(m["height"], 2))
        by_master[key].append(m)
    
    total_width = 0
    total_height = 0
    
    for (macro_width, macro_height), group_macros in by_master.items():
        n = len(group_macros)
        
        # Find optimal grid arrangement (minimize aspect ratio)
        for cols in range(1, n + 1):
            rows = math.ceil(n / cols)
            grid_width = cols * macro_width + (cols - 1) * channel_width
            grid_height = rows * macro_height + (rows - 1) * channel_width
            aspect = max(grid_width, grid_height) / min(grid_width, grid_height)
            
            # Prefer aspect ratios close to 1 (square)
            # Slight preference for even columns (back-to-back pairing)
            if cols % 2 == 0:
                aspect -= 0.1
        
        # Calculate dimensions with best layout
        group_width = best_cols * macro_width + (best_cols - 1) * channel_width
        group_height = best_rows * macro_height + (best_rows - 1) * channel_width
        
        total_width = max(total_width, group_width)
        total_height += group_height + channel_width
    
    return (total_width + 2 * boundary_margin, total_height + 2 * boundary_margin)
```

---

## Bounding Box Validation

After LLM placement, bounding boxes are validated and expanded if needed:

```python
def _validate_and_fix_bboxes(self, placements, groups, macro_by_name, core_boundary):
    """Validate and fix bounding boxes to ensure they fit all macros."""
    
    for placement in placements:
        group_macros = [macro_by_name[m] for m in group.get("macros", [])]
        
        min_width, min_height = self._calculate_min_bbox(group_macros)
        cur_width = placement["urx"] - placement["llx"]
        cur_height = placement["ury"] - placement["lly"]
        
        if cur_width < min_width or cur_height < min_height:
            # Expand from center
            center_x = (placement["llx"] + placement["urx"]) / 2
            center_y = (placement["lly"] + placement["ury"]) / 2
            
            new_llx = center_x - max(cur_width, min_width) / 2
            new_lly = center_y - max(cur_height, min_height) / 2
            # ... clamp to core boundary
            
            logger.info(f"Expanded {group_id} bbox from {cur_width}x{cur_height} to {new_width}x{new_height}")
```

---

## JSON Array Extraction

Robust extraction of JSON from LLM responses:

```python
def _extract_json_array(self, text: str) -> Optional[List[Dict]]:
    """Extract a JSON array from text that may contain other content."""
    
    # Find the first '['
    start_idx = text.find('[')
    if start_idx == -1:
        return None
    
    # Find matching ']' by counting brackets
    bracket_count = 0
    for i in range(start_idx, len(text)):
        if text[i] == '[':
            bracket_count += 1
        elif text[i] == ']':
            bracket_count -= 1
            if bracket_count == 0:
                end_idx = i
                break
    
    json_str = text[start_idx:end_idx + 1]
    return json.loads(json_str)
```

---

## Fallback Placement

If LLM fails, algorithmic fallback is used:

### Tile-Based Fallback

```python
def _place_by_tiles(self, groups, tiles, core_boundary, io_pins):
    """Place groups organized by tile quadrants."""
    
    quadrants = {
        "y_0__x_0": {"llx": center_x, "lly": core_lly, "urx": core_urx, "ury": center_y},
        "y_0__x_1": {"llx": core_llx, "lly": core_lly, "urx": center_x, "ury": center_y},
        "y_1__x_0": {"llx": center_x, "lly": center_y, "urx": core_urx, "ury": core_ury},
        "y_1__x_1": {"llx": core_llx, "lly": center_y, "urx": center_x, "ury": core_ury},
    }
    
    for group in groups:
        quadrant = quadrants.get(group["tile"])
        placement = self._place_group_in_quadrant(group, quadrant, group["tile"])
        placements.append(placement)
```

### Generic Grid Fallback

```python
def _place_generic(self, groups, core_boundary, connectivity):
    """Generic placement for non-tile-based designs."""
    
    n_groups = len(groups)
    cols = math.ceil(math.sqrt(n_groups))
    rows = math.ceil(n_groups / cols)
    
    cell_width = core_width / cols
    cell_height = core_height / rows
    
    for i, group in enumerate(groups):
        col = i % cols
        row = i // cols
        
        placement = {
            "id": group["id"],
            "llx": core_llx + col * cell_width + margin,
            "lly": core_lly + row * cell_height + margin,
            "urx": core_llx + (col + 1) * cell_width - margin,
            "ury": core_lly + (row + 1) * cell_height - margin
        }
```

---

## Output

### `group_placements.json`

```json
{
  "iteration": 3,
  "placements": [
    {
      "id": "y_0__x_0_l2s_data",
      "llx": 1463.6,
      "lly": 30.0,
      "urx": 2263.6,
      "ury": 824.0
    },
    ...
  ],
  "core_boundary": {
    "llx": 0.0, "lly": 0.0, "urx": 2907.19, "ury": 2906.4
  }
}
```

### Placement Documentation

A markdown document is generated:

```markdown
# Iteration 3: Group Placement Plan

## Core Boundary
- **LLX, LLY**: (0, 0)
- **URX, URY**: (2907.19, 2906.4)

## Group Bounding Boxes

| Group ID | LLX | LLY | URX | URY | Width | Height |
|----------|-----|-----|-----|-----|-------|--------|
| y_0__x_0_l2s_data | 1463.6 | 30.0 | 2263.6 | 824.0 | 800.0 | 794.0 |
| y_0__x_0_dcache | 2268.6 | 30.0 | 2808.6 | 566.0 | 540.0 | 536.0 |
...
```

---

## Usage Example

```python
group_placer = GroupPlacerAgent(state_manager, claude, config)

result = group_placer.execute({
    "iteration": 3,
    "bypass_area_check": False  # Set True if all merges exhausted
})

if result.get("needs_regrouping"):
    # Area check failed - workflow should trigger regrouping
    merge_suggestions = result["merge_suggestions"]
elif result["success"]:
    # Placement succeeded
    groups_placed = result["groups_placed"]
```
