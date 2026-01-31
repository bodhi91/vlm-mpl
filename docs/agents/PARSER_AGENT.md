# Parser Agent

## Overview

The `ParserAgent` is the first agent in the workflow pipeline. It parses design input files (CSV format) and builds structured data representations that all subsequent agents depend on.

**Source File**: `agents/parser_agent.py`

---

## Responsibilities

1. **Floorplan Parsing** - Extract core and die boundaries
2. **Macro Extraction** - Parse macro instances with dimensions
3. **IO Pin Parsing** - Extract IO locations with edge classification
4. **Master Cell Data** - Parse dimensions and pin locations
5. **Connectivity Summary** - Build group-level connectivity graph
6. **Hierarchy Extraction** - Parse hierarchical instance names

---

## Input Files

The parser expects these CSV files in the design directory:

| File Pattern | Required | Description |
|--------------|----------|-------------|
| `{design}_fp.csv` | Yes | Floorplan boundaries |
| `{design}_macro.csv` | Yes | Macro instances |
| `{design}_io.csv` | Yes | IO pin locations |
| `{design}_nets.csv` | Optional | Net connectivity |
| `{design}_master_dims.csv` | Optional | Master dimensions |
| `{design}_master_pins.csv` | Optional | Master pin locations |

---

## Output Data

### `design_analysis.json`

The primary output containing all parsed design data:

```json
{
  "design_name": "bsg_chip",
  "core_boundary": {
    "llx": 0.0, "lly": 0.0, "urx": 2907.19, "ury": 2906.4
  },
  "die_boundary": {
    "llx": 0.0, "lly": 0.0, "urx": 2907.19, "ury": 2906.4
  },
  "macros": [
    {
      "name": "0__tile_node/.../macro_mem00/rmod_a",
      "master": "SRAM_64x124_1rw",
      "width": 100.0,
      "height": 127.0,
      "initial_x": 0.0,
      "initial_y": 0.0,
      "orientation": "R0",
      "hierarchy": ["0__tile_node", "tile", "core", "...]
    }
  ],
  "io_pins": [
    {"name": "clk", "x": 0.0, "y": 1453.0, "edge": "left"}
  ],
  "master_dimensions": {
    "SRAM_64x124_1rw": {"width": 100.0, "height": 127.0}
  },
  "master_pins": {
    "SRAM_64x124_1rw": [{"pin": "D0", "x": 5.0, "y": 10.0}]
  },
  "statistics": {
    "total_macros": 220,
    "total_io_pins": 135,
    "total_macro_area": 6500000.0,
    "core_area": 8453000.0,
    "macro_utilization": 0.77,
    "macros_by_master": {"SRAM_64x124_1rw": 44, ...},
    "unique_masters": 6
  }
}
```

### `connectivity_summary.json`

Group-level connectivity (avoiding 2GB+ instance-level files):

```json
{
  "group_connectivity": {
    "y_0__x_0_dcache_data": {"y_0__x_0_dcache_tag": 1500, ...}
  },
  "io_connections": {
    "y_0__x_0_dcache_data": ["io_data_0", "io_data_1", ...]
  },
  "statistics": {
    "total_nets": 998751,
    "processed_nets": 998751,
    "high_fanout_filtered": 150,
    "unique_groups": 32,
    "groups_with_io": 8
  }
}
```

---

## Key Methods

### `execute()`

Main entry point called by WorkflowEngine:

```python
def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
    design_name = context.get("design_name", "")
    design_dir = Path(context.get("design_dir", self.design_dir))
    
    # Parse all design files
    design_analysis = self._parse_design(design_name, design_dir)
    
    # Build connectivity summary at group level
    connectivity_summary = self._build_connectivity_summary(
        design_name, design_dir, design_analysis.get("macros", [])
    )
    
    # Save results
    self.state_manager.save_json("design_analysis.json", design_analysis)
    self.state_manager.save_json("connectivity_summary.json", connectivity_summary)
    
    return {"success": True, "total_macros": len(design_analysis["macros"])}
```

### `_parse_floorplan()`

```python
def _parse_floorplan(self, fp_file: Path) -> tuple:
    """Parse floorplan CSV to extract boundaries."""
    df = pd.read_csv(fp_file)
    
    for _, row in df.iterrows():
        row_type = str(row.get("Type", "")).lower()
        
        if row_type == "core":
            core = {
                "llx": float(row.get("llx", 0)),
                "lly": float(row.get("lly", 0)),
                "urx": float(row.get("urx", 0)),
                "ury": float(row.get("ury", 0))
            }
        elif row_type == "die":
            die = {...}
    
    return core, die
```

### `_parse_macros()`

```python
def _parse_macros(self, macro_file: Path) -> List[Dict]:
    """Parse macro CSV to extract macro information."""
    df = pd.read_csv(macro_file)
    
    macros = []
    for _, row in df.iterrows():
        name = str(row.get("Name", ""))
        macro = {
            "name": name,
            "master": str(row.get("Master", "")),
            "width": float(row.get("Width", 0)),
            "height": float(row.get("Height", 0)),
            "initial_x": float(row.get("X", 0)),
            "initial_y": float(row.get("Y", 0)),
            "orientation": str(row.get("Orient", "R0")),
            "hierarchy": self._extract_hierarchy(name)
        }
        macros.append(macro)
    
    return macros
```

---

## Connectivity Summary Building

The connectivity summary is built at **group level** to avoid memory issues with large designs:

### Macro-to-Group Mapping

```python
def _build_connectivity_summary(self, design_name, design_dir, macros):
    # Build macro-to-group mapping using tile/component pattern
    tile_pattern = re.compile(r'(y_\d+__x_\d+)')
    
    for macro in macros:
        name = macro.get("name", "")
        tile_match = tile_pattern.search(name)
        tile = tile_match.group(1) if tile_match else "unknown"
        
        # Extract component from known patterns
        component = self._extract_component_from_name(name)
        
        group_id = f"{tile}_{component}"
        macro_to_group[name] = group_id
```

### Net Processing

```python
# For each net, find connected groups
for net in nets:
    connections = net[1:]  # Skip net name
    
    if len(connections) > HIGH_FANOUT_THRESHOLD:
        high_fanout_count += 1
        continue  # Skip clock/power nets
    
    groups_in_net = set()
    io_pins_in_net = []
    
    for connection in connections:
        inst, pin = parse_connection(connection)
        
        if pin == "_IO_":
            io_pins_in_net.append(inst)
        elif inst in macro_to_group:
            groups_in_net.add(macro_to_group[inst])
    
    # Update group-to-group connectivity
    for g1 in groups_in_net:
        for g2 in groups_in_net:
            if g1 != g2:
                group_connectivity[g1][g2] += 1
        
        # Track IO connections per group
        for io_pin in io_pins_in_net:
            io_connections[g1].add(io_pin)
```

---

## Hierarchy Extraction

The parser extracts hierarchy from instance paths:

```python
def _extract_hierarchy(self, name: str) -> List[str]:
    """Extract hierarchy levels from instance name."""
    # Split by / and filter empty parts
    parts = [p for p in name.split("/") if p]
    return parts[:-1] if len(parts) > 1 else parts
```

Example:
- Input: `0__tile_node/tile/core/be/be_checker/scheduler/int_regfile/rf/macro_mem00/rmod_a`
- Output: `["0__tile_node", "tile", "core", "be", "be_checker", "scheduler", "int_regfile", "rf", "macro_mem00"]`

---

## IO Edge Classification

IO pins are classified by their proximity to core edges:

```python
def _classify_io_edge(self, x, y, llx, lly, urx, ury) -> str:
    """Classify which edge an IO pin is on."""
    dist_left = abs(x - llx)
    dist_right = abs(x - urx)
    dist_bottom = abs(y - lly)
    dist_top = abs(y - ury)
    
    min_dist = min(dist_left, dist_right, dist_bottom, dist_top)
    
    if min_dist == dist_left:
        return "left"
    elif min_dist == dist_right:
        return "right"
    elif min_dist == dist_bottom:
        return "bottom"
    else:
        return "top"
```

---

## Statistics Calculation

```python
def _calculate_statistics(self, analysis: Dict) -> Dict:
    macros = analysis.get("macros", [])
    core = analysis.get("core_boundary", {})
    
    total_macro_area = sum(m["width"] * m["height"] for m in macros)
    core_area = (core["urx"] - core["llx"]) * (core["ury"] - core["lly"])
    
    # Group by master type
    masters = defaultdict(int)
    for m in macros:
        masters[m["master"]] += 1
    
    return {
        "total_macros": len(macros),
        "total_io_pins": len(analysis.get("io_pins", [])),
        "total_macro_area": total_macro_area,
        "core_area": core_area,
        "macro_utilization": total_macro_area / core_area,
        "macros_by_master": dict(masters),
        "unique_masters": len(masters)
    }
```

---

## Error Handling

The parser includes robust error handling for missing or malformed files:

```python
try:
    df = pd.read_csv(fp_file)
except Exception as e:
    logger.error(f"Error parsing floorplan: {e}")
    return {}, {}  # Return empty boundaries
```

This allows the workflow to continue even if some optional files are missing.
