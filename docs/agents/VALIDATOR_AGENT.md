# Validator Agent

## Overview

The `ValidatorAgent` performs comprehensive constraint checking on macro placements. It validates physical design rules and generates a detailed report of all violations.

**Source File**: `agents/validator_agent.py`

---

## Responsibilities

1. **Overlap Detection** - Check for macro-to-macro overlaps
2. **Boundary Checking** - Ensure macros are within core
3. **IO Keepout** - Verify macros respect IO pin clearance
4. **Channel Spacing** - Validate routing channels between stacks
5. **Stacking Rules** - Check vertical and back-to-back stacking
6. **Orientation Validation** - Verify orientations are valid

---

## Constraint Types

### 1. Overlap Detection

```python
def _check_overlaps(self, placements: List[Dict]) -> List[Dict]:
    """Check for overlapping macros."""
    violations = []
    
    for i, p1 in enumerate(placements):
        for p2 in placements[i+1:]:
            # Calculate overlap
            ox = min(p1["urx"], p2["urx"]) - max(p1["llx"], p2["llx"])
            oy = min(p1["ury"], p2["ury"]) - max(p1["lly"], p2["lly"])
            
            # Check if overlapping (with small tolerance)
            if ox > 0.1 and oy > 0.1:  # 0.1μm tolerance
                violations.append({
                    "type": "overlap",
                    "severity": "critical",
                    "macro1": p1["macro_name"],
                    "macro2": p2["macro_name"],
                    "overlap_area": ox * oy,
                    "overlap_dims": {"x": ox, "y": oy},
                    "message": f"Overlap: {p1['macro_name']} and {p2['macro_name']} by {ox:.1f}x{oy:.1f}μm"
                })
    
    return violations
```

### 2. Boundary Violations

```python
def _check_boundaries(self, placements: List[Dict], core: Dict, margin: float) -> List[Dict]:
    """Check if all macros are within the core boundary."""
    violations = []
    
    for p in placements:
        issues = []
        
        # Check each edge with margin
        if p["llx"] < core["llx"] + margin:
            issues.append(f"left edge {core['llx'] + margin - p['llx']:.1f}μm beyond margin")
        if p["lly"] < core["lly"] + margin:
            issues.append(f"bottom edge {core['lly'] + margin - p['lly']:.1f}μm beyond margin")
        if p["urx"] > core["urx"] - margin:
            issues.append(f"right edge {p['urx'] - (core['urx'] - margin):.1f}μm beyond margin")
        if p["ury"] > core["ury"] - margin:
            issues.append(f"top edge {p['ury'] - (core['ury'] - margin):.1f}μm beyond margin")
        
        if issues:
            violations.append({
                "type": "boundary",
                "severity": "critical",
                "macro": p["macro_name"],
                "issues": issues,
                "message": f"Boundary violation: {p['macro_name']} - {', '.join(issues)}"
            })
    
    return violations
```

### 3. IO Keepout

```python
def _check_io_keepout(self, placements: List[Dict], io_pins: List[Dict], 
                      keepout_min: float, keepout_max: float) -> List[Dict]:
    """Check macro clearance from IO pins."""
    violations = []
    
    for pin in io_pins:
        px, py = pin["x"], pin["y"]
        
        for p in placements:
            # Calculate distance from pin to macro edges
            if p["llx"] <= px <= p["urx"] and p["lly"] <= py <= p["ury"]:
                # Pin is inside macro - critical violation
                violations.append({
                    "type": "io_keepout",
                    "severity": "critical",
                    "macro": p["macro_name"],
                    "io_pin": pin["name"],
                    "message": f"IO pin {pin['name']} inside macro {p['macro_name']}"
                })
            else:
                # Check distance to nearest edge
                dist = self._point_to_rect_distance(px, py, p)
                
                if dist < keepout_min:
                    violations.append({
                        "type": "io_keepout",
                        "severity": "warning",
                        "macro": p["macro_name"],
                        "io_pin": pin["name"],
                        "distance": dist,
                        "required": keepout_min,
                        "message": f"IO keepout violation: {pin['name']} is {dist:.1f}μm from {p['macro_name']} (min: {keepout_min})"
                    })
    
    return violations
```

### 4. Channel Spacing

```python
def _check_channel_spacing(self, placements: List[Dict], 
                           channel_width: float) -> List[Dict]:
    """Check for proper routing channel spacing between stacks."""
    violations = []
    
    # Group macros by row (similar Y coordinates)
    rows = self._group_by_rows(placements)
    
    for row_macros in rows.values():
        sorted_macros = sorted(row_macros, key=lambda p: p["llx"])
        
        for i in range(len(sorted_macros) - 1):
            m1 = sorted_macros[i]
            m2 = sorted_macros[i + 1]
            
            gap = m2["llx"] - m1["urx"]
            
            # Check if this is a back-to-back pair
            if self._is_back_to_back_pair(m1, m2):
                # Allow zero gap for back-to-back
                if gap > 0.1:
                    violations.append({
                        "type": "channel",
                        "severity": "warning",
                        "macro1": m1["macro_name"],
                        "macro2": m2["macro_name"],
                        "gap": gap,
                        "message": f"Unexpected gap {gap:.1f}μm in back-to-back pair"
                    })
            else:
                # Require channel width
                if gap > 0 and gap < channel_width - 0.1:
                    violations.append({
                        "type": "channel",
                        "severity": "warning",
                        "macro1": m1["macro_name"],
                        "macro2": m2["macro_name"],
                        "gap": gap,
                        "required": channel_width,
                        "message": f"Insufficient channel: {gap:.1f}μm (need {channel_width}μm)"
                    })
    
    return violations
```

### 5. Stacking Validation

```python
def _check_stacking(self, placements: List[Dict]) -> List[Dict]:
    """Validate vertical and horizontal stacking rules."""
    violations = []
    
    # Group by column (similar X coordinates)
    columns = self._group_by_columns(placements)
    
    for col_macros in columns.values():
        sorted_macros = sorted(col_macros, key=lambda p: p["lly"])
        
        for i in range(len(sorted_macros) - 1):
            m1 = sorted_macros[i]
            m2 = sorted_macros[i + 1]
            
            gap = m2["lly"] - m1["ury"]
            
            # Same width should stack with zero gap
            if abs(m1["width"] - m2["width"]) < 0.1:
                if gap > 0.1:
                    violations.append({
                        "type": "stacking",
                        "severity": "warning",
                        "macro1": m1["macro_name"],
                        "macro2": m2["macro_name"],
                        "gap": gap,
                        "message": f"Vertical gap {gap:.1f}μm between same-width macros"
                    })
    
    return violations
```

### 6. Orientation Validation

```python
def _check_orientations(self, placements: List[Dict], 
                        valid_orientations: List[str]) -> List[Dict]:
    """Validate macro orientations."""
    violations = []
    
    for p in placements:
        orient = p.get("orientation", "R0")
        
        if orient not in valid_orientations:
            violations.append({
                "type": "orientation",
                "severity": "critical",
                "macro": p["macro_name"],
                "orientation": orient,
                "valid": valid_orientations,
                "message": f"Invalid orientation '{orient}' for {p['macro_name']}"
            })
    
    return violations
```

---

## Key Methods

### `execute()`

Main validation entry point:

```python
def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
    # Load data
    design_analysis = self.load_design_analysis()
    macro_placements = self.state_manager.load_json("macro_placements.json")
    
    core = design_analysis.get("core_boundary", {})
    io_pins = design_analysis.get("io_pins", [])
    placements = macro_placements.get("placements", [])
    
    # Run all checks
    all_violations = []
    
    all_violations.extend(self._check_overlaps(placements))
    all_violations.extend(self._check_boundaries(placements, core, margin))
    all_violations.extend(self._check_io_keepout(placements, io_pins, keepout_min, keepout_max))
    all_violations.extend(self._check_channel_spacing(placements, channel_width))
    all_violations.extend(self._check_stacking(placements))
    all_violations.extend(self._check_orientations(placements, valid_orientations))
    
    # Generate report
    report = self._generate_report(all_violations, placements, core)
    
    # Save report
    self.state_manager.save_json("validation_report.json", report)
    
    return {
        "success": True,
        "valid": len([v for v in all_violations if v["severity"] == "critical"]) == 0,
        "violations": all_violations,
        "summary": report["summary"]
    }
```

---

## Validation Report

### `validation_report.json`

```json
{
  "timestamp": "2026-01-31T10:30:00",
  "design_name": "bsg_chip",
  "summary": {
    "total_macros": 220,
    "total_violations": 5,
    "critical_violations": 2,
    "warning_violations": 3,
    "by_type": {
      "overlap": 2,
      "boundary": 0,
      "io_keepout": 1,
      "channel": 2,
      "stacking": 0,
      "orientation": 0
    }
  },
  "violations": [
    {
      "type": "overlap",
      "severity": "critical",
      "macro1": "macro_a",
      "macro2": "macro_b",
      "overlap_dims": {"x": 5.0, "y": 10.0},
      "message": "Overlap: macro_a and macro_b by 5.0x10.0μm"
    }
  ],
  "passed_checks": [
    "All orientations are valid",
    "All macros within core boundary"
  ]
}
```

---

## Helper Methods

### Distance Calculation

```python
def _point_to_rect_distance(self, px: float, py: float, rect: Dict) -> float:
    """Calculate minimum distance from point to rectangle."""
    dx = max(rect["llx"] - px, 0, px - rect["urx"])
    dy = max(rect["lly"] - py, 0, py - rect["ury"])
    return math.sqrt(dx*dx + dy*dy)
```

### Grouping by Position

```python
def _group_by_rows(self, placements: List[Dict], tolerance: float = 5.0) -> Dict:
    """Group macros by Y coordinate (row)."""
    rows = defaultdict(list)
    
    for p in placements:
        center_y = (p["lly"] + p["ury"]) / 2
        
        # Find existing row
        found = False
        for row_y in rows.keys():
            if abs(center_y - row_y) < tolerance:
                rows[row_y].append(p)
                found = True
                break
        
        if not found:
            rows[center_y].append(p)
    
    return rows
```

### Back-to-Back Detection

```python
def _is_back_to_back_pair(self, m1: Dict, m2: Dict) -> bool:
    """Check if two macros form a valid back-to-back pair."""
    # Must be horizontally adjacent
    if abs(m1["urx"] - m2["llx"]) > 0.1:
        return False
    
    # Must have same height
    if abs(m1["height"] - m2["height"]) > 0.1:
        return False
    
    # Must have complementary orientations
    valid_pairs = [("R0", "MY"), ("MY", "R0"), ("MX", "R180"), ("R180", "MX")]
    pair = (m1.get("orientation", "R0"), m2.get("orientation", "R0"))
    
    return pair in valid_pairs
```

---

## Severity Levels

| Severity | Description | Action |
|----------|-------------|--------|
| `critical` | Must be fixed before design acceptance | Triggers iteration |
| `warning` | Should be fixed but not blocking | Logged, may iterate |
| `info` | Informational, no action required | Logged only |

---

## Usage Example

```python
validator = ValidatorAgent(state_manager, claude, config)

result = validator.execute({})

if result["valid"]:
    print("Placement is valid!")
else:
    print(f"Found {len(result['violations'])} violations")
    for v in result["violations"]:
        if v["severity"] == "critical":
            print(f"  CRITICAL: {v['message']}")
```
