# Grouper Agent

## Overview

The `GrouperAgent` clusters macros into logical groups based on hierarchical naming and LLM-guided analysis. It also identifies similar groups that should have symmetric placements and can refine groups based on Critic feedback.

**Source File**: `agents/grouper_agent.py`

---

## Responsibilities

1. **Hierarchical Grouping** - Cluster macros by tile and component
2. **LLM-Guided Analysis** - Use Claude to understand hierarchy patterns
3. **Similar Group Detection** - Find groups with identical compositions
4. **IO Connection Enrichment** - Track which groups connect to IO pins
5. **Group Refinement** - Merge/split groups based on Critic feedback

---

## Grouping Strategy

### Placement-Aware Grouping Principles

The LLM is guided to create groups optimized for physical placement:

```
1. Size Balancing   - Split large groups (>50 macros) for symmetric placement
2. Symmetric Ops    - If subsystem has N blocks, group into top/bottom or left/right
3. Functional Cohesion - Keep related macros together (data+tag of same cache)
4. Outliers Separate  - Single macros as separate groups for flexible placement
```

### Tile-Component Pattern

Groups are identified using a tile_component naming convention:

```
Macro: 0__y_0__x_1__tile_node/tile/core/be/.../dcache/data/macro_mem01
                 ↓                                    ↓
         Tile: y_0__x_1                    Component: dcache_data
                           ↓
              Group: y_0__x_1_dcache_data
```

---

## Key Methods

### `execute()`

Main grouping flow:

```python
def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
    # Load design analysis
    design_analysis = self.load_design_analysis()
    
    # Use Claude LLM to analyze hierarchy and create groups
    groups = self._create_groups_with_llm(design_analysis)
    
    # Load pre-computed connectivity from parser
    connectivity_summary = self.state_manager.load_json("connectivity_summary.json")
    
    # Identify similar groups (same macro count and types)
    similar_groups = self._identify_similar_groups(groups)
    
    # Enrich IO connections with positions
    io_connections = self._enrich_io_connections(groups, io_connections_from_nets, io_pins)
    
    # Save results
    self.state_manager.save_json("groups.json", groups_data)
    self.state_manager.save_json("similar_groups.json", similar_data)
    
    return {"success": True, "total_groups": len(groups)}
```

### `_create_groups_with_llm()`

LLM-guided group creation:

```python
def _create_groups_with_llm(self, design_analysis):
    # Pre-extract tiles from macro names
    tile_pattern = r'(y_\d+__x_\d+)'
    tiles_found = set()
    for m in macros:
        match = re.search(tile_pattern, m["name"])
        if match:
            tiles_found.add(match.group(1))
    
    # Build sample with macros from EACH tile
    sample_names = []
    for tile in tiles_found:
        sample_names.extend(macros_by_tile[tile][:10])
    
    prompt = f"""Analyze these macro names for PLACEMENT-AWARE GROUPING.

## Design Info
- Total macros: {len(macros)}
- Pre-extracted Tiles: {tiles_found}

## Sample Macro Names
{sample_names[:50]}

## Grouping Principles
1. Size Balancing: Split large groups (>50 macros)
2. Symmetric Opportunities: Group into top/bottom halves
3. Functional Cohesion: Keep data+tag together
4. Outliers Separate: Single macros in their own groups

Output JSON:
{{
  "tile_pattern": "regex",
  "tiles_found": [...],
  "component_patterns": {{"comp_name": "regex"}},
  "groups": [
    {{"name": "group_name", "pattern": "regex", "expected_count": N, "rationale": "why"}}
  ],
  "grouping_strategy": "overall strategy"
}}"""
    
    response = self.invoke_claude(prompt)
    analysis = json.loads(response)
    return self._apply_llm_grouping(macros, analysis)
```

---

## Similar Group Detection

Similar groups have identical macro compositions and should be placed symmetrically:

```python
def _identify_similar_groups(self, groups: List[Dict]) -> List[Dict]:
    """Identify sets of similar groups (same macro count and types)."""
    
    def get_signature(group):
        masters = tuple(sorted(group["master_types"].items()))
        return (group["macro_count"], masters)
    
    # Group by signature
    signature_groups = defaultdict(list)
    for group in groups:
        sig = get_signature(group)
        signature_groups[sig].append(group["id"])
    
    # Create similar sets (2+ members)
    similar_sets = []
    for sig, group_ids in signature_groups.items():
        if len(group_ids) > 1:
            similar_sets.append({
                "set_id": f"similar_{len(similar_sets)}",
                "groups": sorted(group_ids),
                "reference": sorted(group_ids)[0],  # First alphabetically
                "macro_count": sig[0],
                "master_types": dict(sig[1])
            })
    
    return similar_sets
```

### Similar Groups Example

```json
{
  "similar_group_sets": [
    {
      "set_id": "similar_0",
      "groups": ["y_0__x_0_dcache_data", "y_0__x_1_dcache_data", 
                 "y_1__x_0_dcache_data", "y_1__x_1_dcache_data"],
      "reference": "y_0__x_0_dcache_data",
      "macro_count": 22,
      "master_types": {"SRAM_64x124_1rw": 22}
    }
  ]
}
```

---

## Group Refinement

The Grouper can refine existing groups based on Critic feedback:

### `refine_groups()`

```python
def refine_groups(self, context: Dict[str, Any]) -> Dict[str, Any]:
    """Refine groups based on merge/split suggestions."""
    
    merge_suggestions = context.get("merge_suggestions", [])
    split_suggestions = context.get("split_suggestions", [])
    
    groups = self.state_manager.load_json("groups.json").get("groups", [])
    changes_made = []
    
    # Process merges
    for merge in merge_suggestions:
        g1 = self._find_group_by_name(groups, merge["group1"])
        g2 = self._find_group_by_name(groups, merge["group2"])
        
        if g1 and g2 and g1 != g2:
            merged = self._merge_groups(g1, g2)
            groups = [g for g in groups if g["id"] not in [g1["id"], g2["id"]]]
            groups.append(merged)
            changes_made.append(f"Merged {g1['id']} + {g2['id']} -> {merged['id']}")
    
    # Process splits
    for split in split_suggestions:
        g = self._find_group_by_name(groups, split["group"])
        if g and g["macro_count"] > 10:
            split_groups = self._split_group(g, macros)
            groups = [grp for grp in groups if grp["id"] != g["id"]]
            groups.extend(split_groups)
            changes_made.append(f"Split {g['id']}")
    
    # Save updated groups
    if changes_made:
        self.state_manager.save_json("groups.json", {"groups": groups})
    
    return {"success": True, "changes": changes_made}
```

### Merge Operation

```python
def _merge_groups(self, g1: Dict, g2: Dict) -> Dict:
    """Merge two groups into one."""
    merged_id = f"{g1['component']}_{g2['component']}"
    
    # If same component, simplify ID
    if g1.get('component') == g2.get('component'):
        merged_id = g1.get('component', g1['id'])
    
    merged_macros = g1["macros"] + g2["macros"]
    
    # Combine master types
    master_types = defaultdict(int)
    for mt, count in g1.get("master_types", {}).items():
        master_types[mt] += count
    for mt, count in g2.get("master_types", {}).items():
        master_types[mt] += count
    
    return {
        "id": merged_id,
        "tile": g1.get("tile", "") or g2.get("tile", ""),
        "component": merged_id,
        "macros": merged_macros,
        "macro_count": len(merged_macros),
        "total_area": g1["total_area"] + g2["total_area"],
        "master_types": dict(master_types),
        "merged_from": [g1["id"], g2["id"]]
    }
```

### Split Operation

```python
def _split_group(self, group: Dict, all_macros: List[Dict]) -> List[Dict]:
    """Split a group into two balanced halves."""
    macros = group.get("macros", [])
    
    if len(macros) <= 10:
        return [group]  # Don't split small groups
    
    # Try to split by sub-hierarchy (block numbers)
    blocks = defaultdict(list)
    for m in macro_objs:
        block_match = re.search(r'block\[?(\d+)\]?', m["name"])
        if block_match:
            blocks[int(block_match.group(1))].append(m)
        else:
            blocks["other"].append(m)
    
    if len(blocks) >= 2:
        # Split first half vs second half of blocks
        mid = len(block_nums) // 2
        first_half = macros from blocks[:mid]
        second_half = macros from blocks[mid:]
        
        return [
            create_split_group(group, first_half, "top"),
            create_split_group(group, second_half, "bottom")
        ]
    
    # Fallback: split in half by list order
    mid = len(macros) // 2
    return [
        create_split_group(group, macros[:mid], "part1"),
        create_split_group(group, macros[mid:], "part2")
    ]
```

---

## IO Connection Enrichment

```python
def _enrich_io_connections(self, groups, io_connections_from_nets, io_pins):
    """Enrich IO connections with position and direction info."""
    
    # Build IO pin position lookup
    io_pin_positions = {
        pin["name"]: {"x": pin["x"], "y": pin["y"]}
        for pin in io_pins
    }
    
    def infer_direction(x, y):
        if y >= core_ury - margin:
            return "N"
        elif y <= core_lly + margin:
            return "S"
        elif x >= core_urx - margin:
            return "E"
        elif x <= core_llx + margin:
            return "W"
        return "?"
    
    result = {}
    for group in groups:
        io_names = io_connections_from_nets.get(group["id"], [])
        directions = defaultdict(int)
        
        for io_name in io_names:
            if io_name in io_pin_positions:
                pos = io_pin_positions[io_name]
                direction = infer_direction(pos["x"], pos["y"])
                directions[direction] += 1
        
        if io_names:
            result[group["id"]] = {
                "pins": io_names,
                "pin_count": len(io_names),
                "directions": dict(directions)
            }
    
    return result
```

---

## Output

### `groups.json`

```json
{
  "groups": [
    {
      "id": "y_0__x_0_dcache_data",
      "tile": "y_0__x_0",
      "component": "dcache_data",
      "macros": ["macro1", "macro2", ...],
      "macro_count": 22,
      "total_area": 280000.0,
      "master_types": {"SRAM_64x124_1rw": 22}
    }
  ],
  "group_count": 28,
  "io_connections": {
    "y_0__x_0_dcache_data": {
      "pins": ["io_d0", "io_d1"],
      "pin_count": 2,
      "directions": {"S": 2}
    }
  }
}
```

### Grouping Documentation

```markdown
# Iteration 1: Grouping Decisions

## Design Overview
- **Design**: bsg_chip
- **Total Macros**: 220
- **Macro Utilization**: 77%

## Grouping Summary
- **Total Groups**: 28
- **Similar Group Sets**: 5

## Group Details
| Group ID | Macros | Area (μm²) | Master Types |
|----------|--------|------------|--------------|
| y_0__x_0_dcache_data | 22 | 280000 | SRAM_64x124_1rw:22 |
...

## Similar Group Sets
Groups with identical macro configurations for symmetric placement:

### similar_0
- **Reference**: y_0__x_0_dcache_data
- **Groups**: y_0__x_0_dcache_data, y_0__x_1_dcache_data, y_1__x_0_dcache_data, y_1__x_1_dcache_data
- **Macro Count**: 22
```

---

## Usage Example

```python
grouper = GrouperAgent(state_manager, claude, config)

# Initial grouping
result = grouper.execute({})

# After Critic suggests refinement
refinement_result = grouper.refine_groups({
    "merge_suggestions": [
        {"group1": "y_0__x_0_dcache_tag", "group2": "y_0__x_0_icache_tag", "reason": "Adjacent, similar size"}
    ],
    "split_suggestions": [
        {"group": "y_0__x_0_l2s_data", "reason": "Too large to fit"}
    ]
})

print(f"Changes applied: {refinement_result['changes']}")
```
