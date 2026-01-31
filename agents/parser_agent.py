"""
Parser Agent for the Multi-Agent Macro Placement Framework.

Parses design input files (CSV) and builds structured data representations.
"""

import csv
from typing import Dict, Any, List, Optional
from pathlib import Path
import logging
from collections import defaultdict

import pandas as pd
import numpy as np

from agents.base_agent import BaseAgent
from core.state_manager import StateManager
from core.claude_interface import ClaudeInterface
from core.config import Config

logger = logging.getLogger(__name__)


class ParserAgent(BaseAgent):
    """
    Parses design input files and builds structured data.
    
    Handles:
    - Macro CSV parsing
    - Floorplan boundary extraction
    - IO pin location parsing
    - Net connectivity graph building
    - Hierarchy extraction from instance names
    """
    
    def __init__(
        self,
        state_manager: StateManager,
        claude: ClaudeInterface,
        config: Config,
        design_dir: Path
    ):
        """
        Initialize the parser agent.
        
        Args:
            state_manager: Shared state manager
            claude: Claude CLI interface
            config: Configuration object
            design_dir: Directory containing design CSV files
        """
        super().__init__(
            name="parser",
            state_manager=state_manager,
            claude=claude,
            config=config,
            prompt_file="parser_prompt.md"
        )
        self.design_dir = Path(design_dir)
    
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute the parsing task.
        
        Args:
            context: Contains 'design_name' and optionally 'design_dir'
        
        Returns:
            Result with 'success' key and parsed data summary
        """
        design_name = context.get("design_name", "")
        design_dir = Path(context.get("design_dir", self.design_dir))
        
        self.log_action("parse_start", "started", {"design_name": design_name})
        
        try:
            # Parse all design files
            design_analysis = self._parse_design(design_name, design_dir)
            
            # Save results
            self.state_manager.save_json("design_analysis.json", design_analysis)
            
            # Build lightweight connectivity summary (group-level, not instance-level)
            # This avoids the 2GB+ file problem while providing useful connectivity info
            connectivity_summary = self._build_connectivity_summary(
                design_name, design_dir, design_analysis.get("macros", [])
            )
            self.state_manager.save_json("connectivity_summary.json", connectivity_summary)
            logger.info(f"Built connectivity summary: {len(connectivity_summary.get('group_connectivity', {}))} group pairs")
            
            # Update metrics
            self.state_manager.update_metrics(
                total_macros=design_analysis["statistics"]["total_macros"],
                total_io_pins=design_analysis["statistics"]["total_io_pins"]
            )
            
            self.log_action("parse_complete", "success", {
                "total_macros": design_analysis["statistics"]["total_macros"],
                "total_io_pins": design_analysis["statistics"]["total_io_pins"]
            })
            
            return {
                "success": True,
                "total_macros": design_analysis["statistics"]["total_macros"],
                "total_io_pins": design_analysis["statistics"]["total_io_pins"]
            }
            
        except Exception as e:
            logger.error(f"Parsing failed: {e}")
            self.log_action("parse_complete", "failed", {"error": str(e)})
            return {"success": False, "error": str(e)}
    
    def _parse_design(self, design_name: str, design_dir: Path) -> Dict[str, Any]:
        """Parse all design files and build analysis structure."""
        
        analysis = {
            "design_name": design_name,
            "core_boundary": {},
            "die_boundary": {},
            "macros": [],
            "io_pins": [],
            "master_dimensions": {},
            "master_pins": {},
            "statistics": {}
        }
        
        # Parse floorplan boundaries
        fp_file = design_dir / f"{design_name}_fp.csv"
        if fp_file.exists():
            analysis["core_boundary"], analysis["die_boundary"] = self._parse_floorplan(fp_file)
        
        # Parse macros
        macro_file = design_dir / f"{design_name}_macro.csv"
        if macro_file.exists():
            analysis["macros"] = self._parse_macros(macro_file)
        
        # Parse IO pins
        io_file = design_dir / f"{design_name}_io.csv"
        if io_file.exists():
            analysis["io_pins"] = self._parse_io_pins(
                io_file,
                analysis.get("die_boundary", {})
            )
        
        # Parse master dimensions
        master_dims_file = design_dir / f"{design_name}_master_dims.csv"
        if master_dims_file.exists():
            analysis["master_dimensions"] = self._parse_master_dims(master_dims_file)
        
        # Parse master pins
        master_pins_file = design_dir / f"{design_name}_master_pins.csv"
        if master_pins_file.exists():
            analysis["master_pins"] = self._parse_master_pins(master_pins_file)
        
        # Calculate statistics
        analysis["statistics"] = self._calculate_statistics(analysis)
        
        return analysis
    
    def _parse_floorplan(self, fp_file: Path) -> tuple:
        """Parse floorplan CSV to extract boundaries."""
        core = {}
        die = {}
        
        try:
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
                    die = {
                        "llx": float(row.get("llx", 0)),
                        "lly": float(row.get("lly", 0)),
                        "urx": float(row.get("urx", 0)),
                        "ury": float(row.get("ury", 0))
                    }
            
            logger.info(f"Parsed floorplan: core={core}, die={die}")
            
        except Exception as e:
            logger.error(f"Error parsing floorplan: {e}")
        
        return core, die
    
    def _parse_macros(self, macro_file: Path) -> List[Dict]:
        """Parse macro CSV to extract macro information."""
        macros = []
        
        try:
            df = pd.read_csv(macro_file)
            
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
            
            logger.info(f"Parsed {len(macros)} macros")
            
        except Exception as e:
            logger.error(f"Error parsing macros: {e}")
        
        return macros
    
    def _extract_hierarchy(self, name: str) -> List[str]:
        """Extract hierarchy levels from instance name."""
        # Split by / and filter empty parts
        parts = [p for p in name.split("/") if p]
        return parts[:-1] if len(parts) > 1 else parts
    
    def _parse_io_pins(self, io_file: Path, die_boundary: Dict) -> List[Dict]:
        """Parse IO pins and classify by edge."""
        io_pins = []
        
        try:
            df = pd.read_csv(io_file)
            
            # Get die boundaries for edge classification
            die_width = die_boundary.get("urx", 0) - die_boundary.get("llx", 0)
            die_height = die_boundary.get("ury", 0) - die_boundary.get("lly", 0)
            
            for _, row in df.iterrows():
                x = float(row.get("X", 0))
                y = float(row.get("Y", 0))
                
                # Classify edge
                edge = self._classify_io_edge(
                    x, y,
                    die_boundary.get("llx", 0),
                    die_boundary.get("lly", 0),
                    die_boundary.get("urx", die_width),
                    die_boundary.get("ury", die_height)
                )
                
                io_pins.append({
                    "name": str(row.get("Name", "")),
                    "x": x,
                    "y": y,
                    "edge": edge
                })
            
            logger.info(f"Parsed {len(io_pins)} IO pins")
            
        except Exception as e:
            logger.error(f"Error parsing IO pins: {e}")
        
        return io_pins
    
    def _classify_io_edge(
        self, x: float, y: float,
        llx: float, lly: float, urx: float, ury: float
    ) -> str:
        """Classify which edge an IO pin is on."""
        # Calculate distances to each edge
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
    
    def _parse_master_dims(self, dims_file: Path) -> Dict[str, Dict]:
        """Parse master cell dimensions."""
        dimensions = {}
        
        try:
            df = pd.read_csv(dims_file)
            
            for _, row in df.iterrows():
                master = str(row.get("Master", ""))
                dimensions[master] = {
                    "width": float(row.get("Width", 0)),
                    "height": float(row.get("Height", 0))
                }
            
            logger.info(f"Parsed dimensions for {len(dimensions)} masters")
            
        except Exception as e:
            logger.error(f"Error parsing master dimensions: {e}")
        
        return dimensions
    
    def _parse_master_pins(self, pins_file: Path) -> Dict[str, List[Dict]]:
        """Parse master cell pin locations."""
        pins = defaultdict(list)
        
        try:
            df = pd.read_csv(pins_file)
            
            for _, row in df.iterrows():
                master = str(row.get("Master", ""))
                pins[master].append({
                    "pin": str(row.get("Pin", "")),
                    "x": float(row.get("X", 0)),
                    "y": float(row.get("Y", 0))
                })
            
            logger.info(f"Parsed pins for {len(pins)} masters")
            
        except Exception as e:
            logger.error(f"Error parsing master pins: {e}")
        
        return dict(pins)
    
    def _build_connectivity(self, design_name: str, design_dir: Path) -> Dict[str, Any]:
        """Build connectivity graph from nets file."""
        # Use defaultdicts for efficient counting
        instance_connections = defaultdict(lambda: defaultdict(int))
        io_connections = defaultdict(set)
        high_fanout_count = 0
        total_nets = 0
        
        nets_file = design_dir / f"{design_name}_nets.csv"
        if not nets_file.exists():
            logger.warning(f"Nets file not found: {nets_file}")
            return {
                "instance_connections": {},
                "io_connections": {},
                "high_fanout_count": 0,
                "total_nets": 0
            }
        
        try:
            with open(nets_file, 'r') as f:
                reader = csv.reader(f)
                
                for row in reader:
                    if not row:
                        continue
                    
                    total_nets += 1
                    connections = row[1:]
                    fanout = len(connections)
                    
                    # Skip high fanout nets
                    if fanout > self.config.constraints.high_fanout_threshold:
                        high_fanout_count += 1
                        continue
                    
                    # Parse connections - only track macro instances
                    instances = []
                    io_connected = False
                    io_name = None
                    
                    for conn in connections:
                        parts = conn.strip().split()
                        if len(parts) >= 2:
                            inst = parts[0]
                            pin = parts[1]
                            
                            if pin == "_IO_":
                                io_connected = True
                                io_name = inst
                            else:
                                instances.append(inst)
                    
                    # Build pairwise connections (only between macros we care about)
                    # Limit to first few instances to avoid O(n^2) explosion
                    instances = instances[:50]  # Limit per-net connections
                    
                    for i, inst1 in enumerate(instances):
                        for inst2 in instances[i+1:]:
                            instance_connections[inst1][inst2] += 1
                            instance_connections[inst2][inst1] += 1
                        
                        if io_connected and io_name:
                            io_connections[inst1].add(io_name)
            
            # Convert to regular dicts with limited entries
            connectivity = {
                "instance_connections": {
                    k: dict(v) for k, v in instance_connections.items()
                },
                "io_connections": {
                    k: list(v) for k, v in io_connections.items()
                },
                "high_fanout_count": high_fanout_count,
                "total_nets": total_nets
            }
            
            logger.info(
                f"Built connectivity: {total_nets} nets, "
                f"{high_fanout_count} high-fanout filtered"
            )
            
            return connectivity
            
        except Exception as e:
            logger.error(f"Error building connectivity: {e}")
            return {
                "instance_connections": {},
                "io_connections": {},
                "high_fanout_count": 0,
                "total_nets": 0
            }
    
    def _build_connectivity_summary(
        self, 
        design_name: str, 
        design_dir: Path,
        macros: List[Dict]
    ) -> Dict[str, Any]:
        """
        Build lightweight connectivity summary at GROUP level.
        
        Instead of storing instance-to-instance connections (2GB+),
        we compute group-to-group connectivity directly.
        
        Returns:
            - group_connectivity: {group1: {group2: count, ...}, ...}
            - io_connections: {group: [io_pin1, io_pin2, ...], ...}
            - statistics: summary stats
        """
        import re
        
        # Build macro-to-group mapping using tile/component pattern
        macro_to_group = {}
        tile_pattern = re.compile(r'(y_\d+__x_\d+)')
        
        for macro in macros:
            name = macro.get("name", "")
            # Extract tile ID
            tile_match = tile_pattern.search(name)
            tile = tile_match.group(1) if tile_match else "unknown"
            
            # Extract component - look for known component patterns in the path
            # Common components: int_regfile, dcache_data, dcache_tag, icache_data, icache_tag, cce, l2s, etc.
            component = "other"
            component_patterns = [
                r'(int_regfile)', r'(fp_regfile)',
                r'(dcache_data)', r'(dcache_tag)', 
                r'(icache_data)', r'(icache_tag)',
                r'(cce)', r'(l2s)', r'(btb)', r'(directory)'
            ]
            for pat in component_patterns:
                comp_match = re.search(pat, name)
                if comp_match:
                    component = comp_match.group(1)
                    break
            
            # Fallback: try to extract from path segments after tile
            if component == "other" and tile_match:
                # Split path after tile and look for meaningful segment
                after_tile = name[tile_match.end():]
                segments = [s for s in re.split(r'[/_]+', after_tile) if s and len(s) > 2]
                # Skip generic segments like 'tile', 'core', 'be', 'rf', 'mem', 'macro'
                skip_segments = {'tile', 'core', 'be', 'rf', 'mem', 'macro', 'synth', 'node', 'data', 'tag'}
                for seg in segments:
                    if seg.lower() not in skip_segments and not seg.startswith('macro_'):
                        component = seg
                        break
            
            group_id = f"{tile}_{component}"
            macro_to_group[name] = group_id
        
        logger.info(f"Built macro-to-group mapping for {len(macro_to_group)} macros")
        
        # Initialize counters
        group_connectivity = defaultdict(lambda: defaultdict(int))
        io_connections = defaultdict(set)
        high_fanout_count = 0
        total_nets = 0
        processed_nets = 0
        
        nets_file = design_dir / f"{design_name}_nets.csv"
        if not nets_file.exists():
            logger.warning(f"Nets file not found: {nets_file}")
            return {
                "group_connectivity": {},
                "io_connections": {},
                "statistics": {"total_nets": 0, "high_fanout_filtered": 0}
            }
        
        try:
            with open(nets_file, 'r') as f:
                reader = csv.reader(f)
                
                for row in reader:
                    if not row:
                        continue
                    
                    total_nets += 1
                    connections = row[1:]
                    fanout = len(connections)
                    
                    # Skip high fanout nets (clock, power, etc.)
                    if fanout > self.config.constraints.high_fanout_threshold:
                        high_fanout_count += 1
                        continue
                    
                    # Parse connections
                    groups_in_net = set()
                    io_pins_in_net = []
                    macro_matches = 0
                    
                    for conn in connections:
                        parts = conn.strip().split()
                        if len(parts) >= 2:
                            inst = parts[0]
                            pin = parts[1]
                            
                            if pin == "_IO_":
                                io_pins_in_net.append(inst)
                            elif inst in macro_to_group:
                                groups_in_net.add(macro_to_group[inst])
                                macro_matches += 1
                    
                    
                    # Update group-to-group connectivity
                    groups_list = list(groups_in_net)
                    for i, g1 in enumerate(groups_list):
                        for g2 in groups_list[i+1:]:
                            group_connectivity[g1][g2] += 1
                            group_connectivity[g2][g1] += 1
                        
                        # Track IO connections per group
                        for io_pin in io_pins_in_net:
                            io_connections[g1].add(io_pin)
                    
                    processed_nets += 1
            
            # Convert to regular dicts
            result = {
                "group_connectivity": {
                    k: dict(v) for k, v in group_connectivity.items()
                },
                "io_connections": {
                    k: list(v) for k, v in io_connections.items()
                },
                "statistics": {
                    "total_nets": total_nets,
                    "processed_nets": processed_nets,
                    "high_fanout_filtered": high_fanout_count,
                    "unique_groups": len(set(macro_to_group.values())),
                    "groups_with_io": len(io_connections)
                }
            }
            
            logger.info(
                f"Built connectivity summary: {total_nets} nets, "
                f"{len(group_connectivity)} groups with connections, "
                f"{len(io_connections)} groups with IO"
            )
            
            return result
            
        except Exception as e:
            logger.error(f"Error building connectivity summary: {e}")
            return {
                "group_connectivity": {},
                "io_connections": {},
                "statistics": {"error": str(e)}
            }
    
    def _calculate_statistics(self, analysis: Dict) -> Dict:
        """Calculate design statistics."""
        macros = analysis.get("macros", [])
        core = analysis.get("core_boundary", {})
        
        # Calculate total macro area
        total_macro_area = sum(m["width"] * m["height"] for m in macros)
        
        # Calculate core area
        core_area = (
            (core.get("urx", 0) - core.get("llx", 0)) *
            (core.get("ury", 0) - core.get("lly", 0))
        )
        
        # Group macros by master
        masters = defaultdict(int)
        for m in macros:
            masters[m["master"]] += 1
        
        return {
            "total_macros": len(macros),
            "total_io_pins": len(analysis.get("io_pins", [])),
            "total_macro_area": total_macro_area,
            "core_area": core_area,
            "macro_utilization": total_macro_area / core_area if core_area > 0 else 0,
            "macros_by_master": dict(masters),
            "unique_masters": len(masters)
        }
