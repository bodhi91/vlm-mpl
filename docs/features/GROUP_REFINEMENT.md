# Group Refinement

## Overview

Group Refinement is a dynamic mechanism that allows the framework to reconsider its initial grouping decisions when placement proves difficult. This feature implements a "reflect and refine" loop inspired by human engineering processes.

---

## The Problem

Initial grouping may not always be optimal for placement:

1. **Too Many Groups** - Many small groups create excessive bounding box overhead
2. **Too Few Groups** - Large groups may not fit in available space
3. **Wrong Granularity** - Grouping doesn't match physical constraints
4. **Utilization Issues** - Total group area exceeds core area

---

## Solution: Reflection-Based Refinement

The framework implements a three-layer detection system:

```
┌───────────────────────────────────────────────────────────────────┐
│                    Group Refinement Pipeline                       │
│                                                                    │
│  Layer 1: Proactive Area Check (GroupPlacerAgent)                 │
│           ↓                                                        │
│           Total group area > 95% core area?                       │
│           YES → trigger regrouping with merge suggestions         │
│                                                                    │
│  Layer 2: Visual Analysis (CriticAgent)                           │
│           ↓                                                        │
│           LLM says "impossible/cannot fit/too large"?             │
│           YES → trigger regrouping with merge/split suggestions   │
│                                                                    │
│  Layer 3: Persistent Overlap Detection (CriticAgent)              │
│           ↓                                                        │
│           Overlaps not improving after 3+ iterations?             │
│           YES → trigger regrouping with auto-merge suggestions    │
│                                                                    │
└───────────────────────────────────────────────────────────────────┘
```

---

## Workflow State Machine

```
                        ┌──────────────┐
                        │   GROUPED    │
                        └──────┬───────┘
                               │
                               ▼
                     ┌──────────────────┐
                     │  PLACING_GROUPS  │◄──────────────────────────┐
                     └────────┬─────────┘                           │
                              │                                     │
          ┌───────────────────┼───────────────────┐                │
          │                   │                   │                │
          ▼                   ▼                   ▼                │
   ┌────────────┐    ┌──────────────┐    ┌───────────────┐        │
   │area check  │    │  placement   │    │   placement   │        │
   │  failed    │    │   success    │    │   failed      │        │
   └─────┬──────┘    └──────┬───────┘    └───────┬───────┘        │
         │                  │                    │                │
         │                  ▼                    │                │
         │         ┌──────────────┐              │                │
         │         │GROUPS_PLACED │              │                │
         │         └──────┬───────┘              │                │
         │                │                      │                │
         │                ▼                      │                │
         │       ┌────────────────────┐          │                │
         │       │  REVIEWING_GROUPS  │          │                │
         │       └─────────┬──────────┘          │                │
         │                 │                     │                │
         │    ┌────────────┼────────────┐        │                │
         │    │            │            │        │                │
         │    ▼            ▼            ▼        │                │
         │ acceptable  needs_iter  needs_regroup │                │
         │    │            │            │        │                │
         │    │            │            │        │                │
         │    │            └────────────┼────────┘                │
         │    │                         │                         │
         │    │                         ▼                         │
         │    │              ┌───────────────────┐                │
         │    │              │  REFINING_GROUPS  │────────────────┘
         │    │              └───────────────────┘
         │    │
         │    ▼
         │  PLACING_MACROS
         │
         └─────► REFINING_GROUPS ──────► PLACING_GROUPS
```

---

## Detection Mechanisms

### Layer 1: Proactive Area Check

Before attempting placement, check if groups can fit:

```python
# In GroupPlacerAgent._check_area_feasibility()

total_min_area = 0
for group in groups:
    min_width, min_height = self._calculate_min_bbox(group_macros)
    total_min_area += (min_width + 2*margin) * (min_height + 2*margin)

utilization = total_min_area / core_area
UTILIZATION_THRESHOLD = 0.95  # 95%

if utilization > UTILIZATION_THRESHOLD:
    return {
        "needs_regrouping": True,
        "reason": f"Groups need {utilization:.1%} of core area (max {UTILIZATION_THRESHOLD:.0%})",
        "merge_suggestions": self._generate_merge_suggestions(groups)
    }
```

### Layer 2: Visual Analysis Keywords

The Critic detects LLM statements about impossibility:

```python
# In CriticAgent._parse_review_response()

impossibility_keywords = [
    "impossible", "cannot fit", "exceeds core", "too large to fit",
    "area exceeds", "physically impossible", "not enough space",
    "cannot be placed", "infeasible"
]

for keyword in impossibility_keywords:
    if keyword in response_lower and review_type == "group":
        decision = "needs_regrouping"
        merge_suggestions = self._suggest_merges_from_similar_groups()
        break
```

### Layer 3: Persistent Overlap Detection

After 3+ iterations without progress:

```python
# In CriticAgent._parse_review_response()

if iteration >= 3 and overlap_count > 0:
    prev_overlaps = self._get_previous_overlap_count()
    
    if prev_overlaps > 0:
        improvement = (prev_overlaps - overlap_count) / prev_overlaps
        
        if improvement < 0.2:  # Less than 20% improvement
            decision = "needs_regrouping"
            merge_suggestions = self._auto_generate_merge_suggestions()
```

---

## Merge Suggestion Generation

### From Similar Groups

Groups with identical compositions are good merge candidates:

```python
def _suggest_merges_from_similar_groups(self):
    similar_sets = self.state_manager.load_json("similar_groups.json")
    
    suggestions = []
    for group_set in similar_sets.get("similar_group_sets", []):
        groups = group_set.get("groups", [])
        if len(groups) >= 2:
            # Suggest merging first two groups in each set
            suggestions.append({
                "group1": groups[0],
                "group2": groups[1],
                "reason": f"Similar groups with {group_set['macro_count']} macros each"
            })
    
    return suggestions[:3]  # Limit to 3 suggestions
```

### From Size Analysis

Merge smallest groups first:

```python
def _auto_generate_merge_suggestions(self):
    groups = self.state_manager.load_json("groups.json").get("groups", [])
    
    # Sort by area
    sorted_groups = sorted(groups, key=lambda g: g.get("total_area", 0))
    
    suggestions = []
    if len(sorted_groups) >= 2:
        suggestions.append({
            "group1": sorted_groups[0]["id"],
            "group2": sorted_groups[1]["id"],
            "reason": "Smallest groups - merge to reduce overhead"
        })
    
    return suggestions
```

---

## Refinement Execution

### `refine_groups()` in GrouperAgent

```python
def refine_groups(self, context: Dict[str, Any]) -> Dict[str, Any]:
    merge_suggestions = context.get("merge_suggestions", [])
    split_suggestions = context.get("split_suggestions", [])
    
    current_groups = self.state_manager.load_json("groups.json").get("groups", [])
    changes_applied = []
    
    # Apply merges
    for suggestion in merge_suggestions:
        g1 = self._find_group(current_groups, suggestion["group1"])
        g2 = self._find_group(current_groups, suggestion["group2"])
        
        if g1 and g2 and g1 != g2:
            merged = self._merge_groups(g1, g2)
            current_groups = [g for g in current_groups if g["id"] not in [g1["id"], g2["id"]]]
            current_groups.append(merged)
            changes_applied.append(f"Merged {g1['id']} + {g2['id']} -> {merged['id']}")
    
    # Apply splits
    for suggestion in split_suggestions:
        g = self._find_group(current_groups, suggestion["group"])
        if g and g["macro_count"] > 10:
            split_groups = self._split_group(g)
            current_groups = [grp for grp in current_groups if grp["id"] != g["id"]]
            current_groups.extend(split_groups)
            changes_applied.append(f"Split {g['id']}")
    
    if changes_applied:
        # Save updated groups
        self.state_manager.save_json("groups.json", {
            "groups": current_groups,
            "group_count": len(current_groups)
        })
        
        # Re-identify similar groups
        similar_groups = self._identify_similar_groups(current_groups)
        self.state_manager.save_json("similar_groups.json", {...})
    
    return {"success": True, "changes": changes_applied}
```

---

## Exhaustion Handling

When all merge options are exhausted:

### Tracking Failed Attempts

```python
# In WorkflowEngine._handle_refining_groups()

if not changes_applied:
    failed_refinement_count = self.state_manager.state.get("failed_refinement_attempts", 0) + 1
    self.state_manager.state["failed_refinement_attempts"] = failed_refinement_count
    
    if failed_refinement_count >= 3:
        logger.warning("All merge options exhausted. Proceeding with bypass.")
        self.state_manager.state["bypass_area_check"] = True
```

### Bypass Area Check

```python
# In GroupPlacerAgent.execute()

if context.get("bypass_area_check"):
    logger.info("Bypassing area check - all merge options exhausted")
    # Proceed directly to LLM placement
else:
    # Normal area feasibility check
    feasibility = self._check_area_feasibility(...)
    if feasibility.get("needs_regrouping"):
        return feasibility
```

---

## Merge Operation Details

### ID Generation

```python
def _merge_groups(self, g1, g2):
    # If same component, just use that
    if g1.get('component') == g2.get('component'):
        merged_id = g1['component']
    else:
        merged_id = f"{g1['component']}_{g2['component']}"
```

### Property Aggregation

```python
    merged_macros = g1["macros"] + g2["macros"]
    
    # Combine master types
    master_types = defaultdict(int)
    for mt, count in g1.get("master_types", {}).items():
        master_types[mt] += count
    for mt, count in g2.get("master_types", {}).items():
        master_types[mt] += count
    
    return {
        "id": merged_id,
        "tile": g1.get("tile") or g2.get("tile"),
        "component": merged_id,
        "macros": merged_macros,
        "macro_count": len(merged_macros),
        "total_area": g1["total_area"] + g2["total_area"],
        "master_types": dict(master_types),
        "merged_from": [g1["id"], g2["id"]]
    }
```

---

## Split Operation Details

### Split by Sub-Hierarchy

```python
def _split_group(self, group):
    macros = group["macros"]
    
    # Try to find block numbers in names
    blocks = defaultdict(list)
    for macro_name in macros:
        block_match = re.search(r'block\[?(\d+)\]?', macro_name)
        if block_match:
            blocks[int(block_match.group(1))].append(macro_name)
        else:
            blocks["other"].append(macro_name)
    
    if len(blocks) >= 2:
        # Split first half vs second half of blocks
        block_nums = sorted([k for k in blocks.keys() if isinstance(k, int)])
        mid = len(block_nums) // 2
        
        first_half = [m for bn in block_nums[:mid] for m in blocks[bn]]
        second_half = [m for bn in block_nums[mid:] for m in blocks[bn]]
        
        return [
            create_group(group, first_half, "_top"),
            create_group(group, second_half, "_bottom")
        ]
    
    # Fallback: split in half
    mid = len(macros) // 2
    return [
        create_group(group, macros[:mid], "_part1"),
        create_group(group, macros[mid:], "_part2")
    ]
```

---

## Benefits

1. **Adaptive** - Responds to actual placement difficulties, not just heuristics
2. **LLM-Guided** - Uses visual analysis to identify when regrouping is needed
3. **Conservative** - Only regroups when necessary
4. **Recoverable** - Tracks what was tried to avoid infinite loops
5. **Exhaustion-Aware** - Knows when to stop trying and proceed

---

## Logging Example

```
INFO - Group area (1869709 μm²) exceeds 95% of core (1814274 μm²)
INFO - Area check failed, triggering regrouping
INFO - Merge suggestion: y_0__x_0_dcache_tag + y_0__x_0_icache_tag
INFO - State transition: placing_groups -> refining_groups
INFO - Merged groups: y_0__x_0_dcache_tag + y_0__x_0_icache_tag -> cache_tags
INFO - Group count reduced from 28 to 24
INFO - State transition: refining_groups -> placing_groups
INFO - Retrying group placement with merged groups
```
