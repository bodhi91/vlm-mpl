# Macro Placer Agent

## Overview

The `MacroPlacerAgent` places individual macros within their group bounding boxes. It uses a "reference + transform" strategy where reference groups are placed first (using LLM guidance), then similar groups receive transformed copies.

**Source File**: `agents/macro_placer_agent.py`

---

## Responsibilities

1. **Reference Group Placement** - Place macros in reference groups with LLM guidance
2. **Transform Placement** - Mirror/rotate placements for similar groups
3. **Back-to-Back Stacking** - Pair macros as R0+MY for routing optimization
4. **Vertical Stacking** - Stack same-width macros with zero gap
5. **Channel Enforcement** - Maintain routing channels between stacks

---

## Placement Strategy

### Reference + Transform Approach

```
┌─────────────────────────────────────────────────────────────────────┐
│                  Reference + Transform Strategy                      │
│                                                                      │
│   Similar Group Set: [y_0__x_0_dcache, y_0__x_1_dcache,             │
│                       y_1__x_0_dcache, y_1__x_1_dcache]              │
│                                                                      │
│   1. Place reference: y_0__x_0_dcache (LLM or algorithmic)          │
│   2. Transform to y_0__x_1_dcache (mirror_y)                        │
│   3. Transform to y_1__x_0_dcache (mirror_x)                        │
│   4. Transform to y_1__x_1_dcache (rotate_180)                      │
│                                                                      │
│   ┌─────────────┬─────────────┐                                     │
│   │ y_1__x_1    │ y_1__x_0    │                                     │
│   │ (rotate_180)│ (mirror_x)  │                                     │
│   ├─────────────┼─────────────┤                                     │
│   │ y_0__x_1    │ y_0__x_0    │                                     │
│   │ (mirror_y)  │ (reference) │                                     │
│   └─────────────┴─────────────┘                                     │
└─────────────────────────────────────────────────────────────────────┘
```

### Back-to-Back Stacking

```
┌──────────────────────────────────────────┐
│         Back-to-Back Stacking            │
│                                          │
│   ┌─────────┐┌─────────┐                │
│   │   R0    ││   MY    │   ← Zero gap    │
│   │   →     ││   ←     │   ← Pins face   │
│   │  pins   ││  pins   │     outward     │
│   └─────────┘└─────────┘                │
│                                          │
│   Benefits:                              │
│   - Pins face routing channels           │
│   - Maximum area utilization             │
│   - Symmetric connectivity               │
└──────────────────────────────────────────┘
```

---

## Key Methods

### `execute()`

Main entry point:

```python
def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
    iteration = context.get("iteration", 1)
    
    # Load required data
    design_analysis = self.load_design_analysis()
    groups_data = self.load_groups()
    group_placements = self.load_group_placements()
    similar_data = self.state_manager.load_json("similar_groups.json")
    
    # Use Claude LLM for intelligent macro placement
    macro_placements = self._place_macros_with_llm(
        macros=macros,
        groups=groups,
        group_placements=g_placements,
        similar_sets=similar_sets,
        core_boundary=core,
        issues=issues,
        validation=validation,
        iteration=iteration
    )
    
    # Save placements
    self.state_manager.save_json("macro_placements.json", placement_data)
    
    return {"success": True, "macros_placed": len(macro_placements)}
```

### `_place_macros_with_llm()`

LLM-guided placement for reference groups:

```python
def _place_macros_with_llm(self, ...):
    # Identify reference groups
    reference_groups = set()
    for sim_set in similar_sets:
        reference_groups.add(sim_set["reference"])
    
    # For groups not in any similar set, they are their own reference
    all_similar_groups = set()
    for sim_set in similar_sets:
        all_similar_groups.update(sim_set["groups"])
    
    for g in groups:
        if g["id"] not in all_similar_groups:
            reference_groups.add(g["id"])
    
    # Pick one reference group to place with LLM
    target_group = ref_group_info[0]
    
    prompt = f"""You are an expert chip floorplanning engineer.

## YOUR TASK: Place macros for group "{target_group['id']}"

### Bounding Box
LLX: {bbox_llx}, LLY: {bbox_lly}, URX: {bbox_urx}, URY: {bbox_ury}

### Macros to Place ({len(macros)} total)
- macro1: 100.0 x 127.0
- macro2: 100.0 x 127.0
...

### Placement Rules
1. Back-to-back stacking: Pair as R0 + MY, placed horizontally with 0 gap
2. Vertical stacking: Stack pairs with 0 gap between same-width macros
3. Channel spacing: 20μm between different stacks
4. Boundary margin: 20μm from bounding box edges

### Output Format
```json
[
  {{"name": "macro1", "llx": 20.0, "lly": 20.0, "orient": "R0"}},
  ...
]
```"""
    
    response = self.invoke_claude(prompt)
    placements = self._extract_json_array(response)
    
    return self._complete_placement_with_llm_guidance(
        macros, groups, group_placements, similar_sets, 
        core_boundary, placements
    )
```

---

## Algorithmic Placement

### `_place_group_macros()`

Fallback algorithmic placement:

```python
def _place_group_macros(self, group_id, macros, bbox, core_boundary):
    """Place macros within a group using back-to-back stacking."""
    
    # Sort macros by size (larger first)
    sorted_macros = sorted(macros, key=lambda m: m["width"] * m["height"], reverse=True)
    
    # Group by width for vertical stacking
    by_width = defaultdict(list)
    for m in sorted_macros:
        by_width[round(m["width"], 2)].append(m)
    
    llx = bbox["llx"] + boundary_margin
    lly = bbox["lly"] + boundary_margin
    urx = bbox["urx"] - boundary_margin
    ury = bbox["ury"] - boundary_margin
    
    current_x = llx
    current_y = lly
    max_row_height = 0
    
    # Place in back-to-back pairs
    for width, width_macros in sorted(by_width.items(), key=lambda x: -x[0]):
        for i in range(0, len(width_macros), 2):
            m1 = width_macros[i]
            m2 = width_macros[i + 1] if i + 1 < len(width_macros) else None
            
            pair_width = m1["width"] + (m2["width"] if m2 else 0)
            
            # Check if we need new row
            if current_x + pair_width > urx and current_x > llx:
                current_x = llx
                current_y += max_row_height + channel_width
                max_row_height = 0
            
            # Place first macro (R0)
            placements.append({
                "macro_name": m1["name"],
                "llx": current_x,
                "lly": current_y,
                "width": m1["width"],
                "height": m1["height"],
                "orientation": "R0",
                "group_id": group_id
            })
            current_x += m1["width"]
            
            # Place second macro (MY) back-to-back
            if m2:
                placements.append({
                    "macro_name": m2["name"],
                    "llx": current_x,
                    "lly": current_y,
                    "orientation": "MY",
                    ...
                })
                current_x += m2["width"]
            
            current_x += channel_width
            max_row_height = max(max_row_height, m1["height"])
    
    return placements
```

---

## Transform Placement

### `_determine_transform()`

Determine transformation between tiles:

```python
def _determine_transform(self, ref_id: str, target_id: str) -> str:
    """Determine the transform type between reference and target group."""
    
    def get_coords(group_id):
        if "y_0__x_0" in group_id: return (0, 0)
        if "y_0__x_1" in group_id: return (1, 0)
        if "y_1__x_0" in group_id: return (0, 1)
        if "y_1__x_1" in group_id: return (1, 1)
        return (0, 0)
    
    ref_coords = get_coords(ref_id)
    target_coords = get_coords(target_id)
    
    dx = target_coords[0] - ref_coords[0]
    dy = target_coords[1] - ref_coords[1]
    
    if dx != 0 and dy != 0:
        return "rotate_180"
    elif dx != 0:
        return "mirror_y"
    elif dy != 0:
        return "mirror_x"
    return "copy"
```

### `_transform_placements()`

Apply transformation to reference placements:

```python
def _transform_placements(self, ref_placements, ref_bbox, target_bbox, 
                          transform, group_id, group_macros):
    """Transform reference placements to target group."""
    
    # Get bbox centers
    ref_cx = (ref_bbox["llx"] + ref_bbox["urx"]) / 2
    ref_cy = (ref_bbox["lly"] + ref_bbox["ury"]) / 2
    target_cx = (target_bbox["llx"] + target_bbox["urx"]) / 2
    target_cy = (target_bbox["lly"] + target_bbox["ury"]) / 2
    
    # Build macro name mapping
    macro_mapping = self._get_macro_mapping_with_llm(
        ref_macro_names, target_macro_names, ref_group_id, group_id
    )
    
    for ref_p in ref_placements:
        target_name = macro_mapping.get(ref_p["macro_name"])
        if not target_name:
            continue
        
        # Get relative position from reference center
        rel_x = ref_p["llx"] - ref_cx
        rel_y = ref_p["lly"] - ref_cy
        
        # Apply transformation
        if transform == "mirror_y":
            new_rel_x = -rel_x - ref_p["width"]
            new_rel_y = rel_y
            new_orient = config.get_transform("mirror_y", ref_p["orientation"])
        elif transform == "mirror_x":
            new_rel_x = rel_x
            new_rel_y = -rel_y - ref_p["height"]
            new_orient = config.get_transform("mirror_x", ref_p["orientation"])
        elif transform == "rotate_180":
            new_rel_x = -rel_x - ref_p["width"]
            new_rel_y = -rel_y - ref_p["height"]
            new_orient = config.get_transform("rotate_180", ref_p["orientation"])
        else:
            new_rel_x = rel_x
            new_rel_y = rel_y
            new_orient = ref_p["orientation"]
        
        # Calculate absolute position
        new_llx = target_cx + new_rel_x
        new_lly = target_cy + new_rel_y
        
        placements.append({
            "macro_name": target_name,
            "llx": new_llx,
            "lly": new_lly,
            "orientation": new_orient,
            "derived_from": ref_p["group_id"],
            "transform": transform
        })
```

---

## Macro Name Mapping

For transformed placements, macros must be mapped between reference and target:

```python
def _get_macro_mapping_with_llm(self, ref_names, target_names, ref_group_id, target_group_id):
    """Map reference macros to target macros."""
    
    # Try algorithmic mapping first (tile substitution)
    ref_tile = extract_tile(ref_group_id)   # e.g., "y_0__x_0"
    target_tile = extract_tile(target_group_id)  # e.g., "y_0__x_1"
    
    mapping = {}
    for ref_name in ref_names:
        target_name = ref_name.replace(ref_tile, target_tile)
        if target_name in target_names:
            mapping[ref_name] = target_name
    
    # If simple substitution worked for all, return
    if len(mapping) == len(ref_names):
        return mapping
    
    # Otherwise, use LLM for complex mapping
    prompt = f"""Map reference macros to target macros.
    
Reference: {ref_names[:20]}
Target: {target_names[:20]}

Output JSON: {{"ref_name": "target_name", ...}}"""
    
    response = self.invoke_claude(prompt)
    return json.loads(response)
```

---

## Output

### `macro_placements.json`

```json
{
  "iteration": 1,
  "placements": [
    {
      "macro_name": "0__tile_node/.../macro_mem00/rmod_a",
      "llx": 1483.6,
      "lly": 50.0,
      "width": 100.0,
      "height": 127.0,
      "orientation": "R0",
      "group_id": "y_0__x_0_dcache_data",
      "derived_from": null,
      "llm_placed": true
    },
    {
      "macro_name": "0__tile_node/.../macro_mem00/rmod_b",
      "llx": 1583.6,
      "lly": 50.0,
      "width": 100.0,
      "height": 127.0,
      "orientation": "MY",
      "group_id": "y_0__x_0_dcache_data",
      "derived_from": null
    }
  ],
  "core_boundary": {...}
}
```

### Placement Documentation

```markdown
# Iteration 1: Macro Placement

## Overview
- **Total Macros Placed**: 220
- **Groups**: 28

## Placement Strategy
1. Reference + Transform: Place reference groups, transform to similar
2. Back-to-back stacking: R0 + MY pairs with zero gap
3. Vertical stacking: Same-width macros with zero gap
4. Channel spacing: 20μm between stacks

## Orientation Transformations
| Transform | R0 → | MY → | MX → | R180 → |
|-----------|------|------|------|--------|
| Mirror Y  | MY   | R0   | R180 | MX     |
| Mirror X  | MX   | R180 | R0   | MY     |
| Rotate 180| R180 | MX   | MY   | R0     |
```

---

## Usage Example

```python
macro_placer = MacroPlacerAgent(state_manager, claude, config)

result = macro_placer.execute({
    "iteration": 1
})

if result["success"]:
    print(f"Placed {result['macros_placed']} macros")
```
