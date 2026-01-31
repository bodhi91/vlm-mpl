"""
Grouper Agent for the Multi-Agent Macro Placement Framework.

Groups macros by hierarchy and identifies similar groups.
"""

from typing import Dict, Any, List, Set, Tuple, Optional
from collections import defaultdict
import logging

from agents.base_agent import BaseAgent
from core.state_manager import StateManager
from core.claude_interface import ClaudeInterface
from core.config import Config

logger = logging.getLogger(__name__)


class GrouperAgent(BaseAgent):
    """
    Groups macros by hierarchy and identifies similar groups.
    
    Handles:
    - Hierarchical grouping based on instance names
    - Group connectivity calculation
    - Similar group identification (same macro count and types)
    - IO connectivity tracking per group
    """
    
    def __init__(
        self,
        state_manager: StateManager,
        claude: ClaudeInterface,
        config: Config
    ):
        """Initialize the grouper agent."""
        super().__init__(
            name="grouper",
            state_manager=state_manager,
            claude=claude,
            config=config,
            prompt_file="grouper_prompt.md"
        )
    
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute the grouping task.
        
        Args:
            context: Context dictionary (unused for grouping)
        
        Returns:
            Result with 'success' key and grouping summary
        """
        self.log_action("grouping_start", "started")
        
        try:
            # Load design analysis
            design_analysis = self.load_design_analysis()
            
            if not design_analysis.get("macros"):
                raise ValueError("No macros found in design analysis")
            
            # Use Claude LLM to analyze hierarchy and create groups
            groups = self._create_groups_with_llm(design_analysis)
            
            # Load pre-computed connectivity summary from parser
            connectivity_summary = self.state_manager.load_json("connectivity_summary.json") or {}
            group_connectivity = connectivity_summary.get("group_connectivity", {})
            io_connections_from_nets = connectivity_summary.get("io_connections", {})
            
            logger.info(f"Loaded connectivity summary: {len(group_connectivity)} group pairs, "
                       f"{len(io_connections_from_nets)} groups with IO connections")
            
            # Identify similar groups
            similar_groups = self._identify_similar_groups(groups)
            
            # Use IO connections from summary, enriched with IO pin positions
            io_connections = self._enrich_io_connections(
                groups, io_connections_from_nets, design_analysis.get("io_pins", [])
            )
            
            # Build output structure
            groups_data = {
                "groups": groups,
                "group_count": len(groups),
                "io_connections": io_connections
            }
            
            total_connections = sum(
                sum(v.values()) for v in group_connectivity.values()
            ) // 2 if group_connectivity else 0  # Divide by 2 since connections are bidirectional
            
            connectivity_data = {
                "group_connectivity": group_connectivity,
                "total_connections": total_connections
            }
            
            similar_data = {
                "similar_group_sets": similar_groups,
                "total_sets": len(similar_groups)
            }
            
            # Save results
            self.state_manager.save_json("groups.json", groups_data)
            self.state_manager.save_json("group_connectivity.json", connectivity_data)
            self.state_manager.save_json("similar_groups.json", similar_data)
            
            # Generate grouping reason document
            self._generate_grouping_reason(
                groups_data, connectivity_data, similar_data, design_analysis
            )
            
            # Update metrics
            self.state_manager.update_metrics(total_groups=len(groups))
            
            self.log_action("grouping_complete", "success", {
                "total_groups": len(groups),
                "similar_sets": len(similar_groups)
            })
            
            return {
                "success": True,
                "total_groups": len(groups),
                "similar_sets": len(similar_groups)
            }
            
        except Exception as e:
            logger.error(f"Grouping failed: {e}")
            self.log_action("grouping_complete", "failed", {"error": str(e)})
            return {"success": False, "error": str(e)}
    
    def refine_groups(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Refine existing groups based on critic feedback.
        
        Args:
            context: Contains 'merge_suggestions' and 'split_suggestions' from critic
        
        Returns:
            Result with 'success' key and refinement summary
        """
        self.log_action("refine_groups_start", "started")
        
        try:
            # Load existing groups
            groups_data = self.state_manager.load_json("groups.json")
            if not groups_data or not groups_data.get("groups"):
                return {"success": False, "error": "No existing groups to refine"}
            
            groups = groups_data["groups"]
            design_analysis = self.load_design_analysis()
            macros = design_analysis.get("macros", [])
            
            merge_suggestions = context.get("merge_suggestions", [])
            split_suggestions = context.get("split_suggestions", [])
            
            changes_made = []
            
            # Process merge suggestions
            for merge in merge_suggestions:
                group1_id = merge.get("group1", "")
                group2_id = merge.get("group2", "")
                reason = merge.get("reason", "")
                
                # Find matching groups (partial match)
                g1 = self._find_group_by_name(groups, group1_id)
                g2 = self._find_group_by_name(groups, group2_id)
                
                if g1 and g2 and g1 != g2:
                    logger.info(f"Merging groups: {g1['id']} + {g2['id']}")
                    merged = self._merge_groups(g1, g2)
                    groups = [g for g in groups if g["id"] not in [g1["id"], g2["id"]]]
                    groups.append(merged)
                    changes_made.append(f"Merged {g1['id']} + {g2['id']} -> {merged['id']}")
                else:
                    logger.warning(f"Could not find groups to merge: {group1_id}, {group2_id}")
            
            # Process split suggestions
            for split in split_suggestions:
                group_id = split.get("group", "")
                reason = split.get("reason", "")
                
                g = self._find_group_by_name(groups, group_id)
                
                if g and g["macro_count"] > 10:  # Only split if group is large enough
                    logger.info(f"Splitting group: {g['id']}")
                    split_groups = self._split_group(g, macros)
                    groups = [grp for grp in groups if grp["id"] != g["id"]]
                    groups.extend(split_groups)
                    changes_made.append(f"Split {g['id']} -> {[sg['id'] for sg in split_groups]}")
                else:
                    logger.warning(f"Could not split group: {group_id} (not found or too small)")
            
            if not changes_made:
                logger.info("No group refinement changes applied")
                return {"success": True, "changes": [], "message": "No refinement needed"}
            
            # Re-identify similar groups after refinement
            similar_groups = self._identify_similar_groups(groups)
            
            # Update groups data
            groups_data["groups"] = groups
            groups_data["group_count"] = len(groups)
            
            similar_data = {
                "similar_group_sets": similar_groups,
                "total_sets": len(similar_groups)
            }
            
            # Save updated groups
            self.state_manager.save_json("groups.json", groups_data)
            self.state_manager.save_json("similar_groups.json", similar_data)
            
            self.log_action("refine_groups_complete", "success", {
                "changes": len(changes_made),
                "new_group_count": len(groups)
            })
            
            return {
                "success": True,
                "changes": changes_made,
                "new_group_count": len(groups)
            }
            
        except Exception as e:
            logger.error(f"Group refinement failed: {e}")
            self.log_action("refine_groups_complete", "failed", {"error": str(e)})
            return {"success": False, "error": str(e)}
    
    def _find_group_by_name(self, groups: List[Dict], name: str) -> Optional[Dict]:
        """Find a group by partial name match."""
        name_lower = name.lower()
        
        # Try exact match first
        for g in groups:
            if g["id"].lower() == name_lower:
                return g
        
        # Try partial match
        for g in groups:
            if name_lower in g["id"].lower() or g["id"].lower() in name_lower:
                return g
        
        return None
    
    def _merge_groups(self, g1: Dict, g2: Dict) -> Dict:
        """Merge two groups into one."""
        # Create merged group with combined properties
        merged_id = f"{g1.get('component', g1['id'])}_{g2.get('component', g2['id'])}"
        
        # If they share a component name, use simpler ID
        if g1.get('component') == g2.get('component'):
            merged_id = g1.get('component', g1['id'])
        
        merged_macros = g1.get("macros", []) + g2.get("macros", [])
        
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
            "total_area": g1.get("total_area", 0) + g2.get("total_area", 0),
            "master_types": dict(master_types),
            "merged_from": [g1["id"], g2["id"]]
        }
    
    def _split_group(self, group: Dict, all_macros: List[Dict]) -> List[Dict]:
        """Split a group into two balanced halves."""
        macros = group.get("macros", [])
        
        if len(macros) <= 10:
            return [group]  # Don't split small groups
        
        # Find the actual macro objects
        macro_objs = [m for m in all_macros if m["name"] in macros]
        
        # Try to split by sub-hierarchy (e.g., block numbers)
        import re
        
        # Look for block numbers in macro names
        blocks = defaultdict(list)
        for m in macro_objs:
            block_match = re.search(r'block\[?(\d+)\]?|block_?(\d+)', m["name"], re.IGNORECASE)
            if block_match:
                block_num = int(block_match.group(1) or block_match.group(2))
                blocks[block_num].append(m)
            else:
                blocks["other"].append(m)
        
        if len(blocks) >= 2:
            # Split by blocks (first half vs second half)
            block_nums = sorted([k for k in blocks.keys() if isinstance(k, int)])
            if block_nums:
                mid = len(block_nums) // 2
                first_blocks = block_nums[:mid]
                second_blocks = block_nums[mid:]
                
                first_macros = []
                second_macros = []
                for bn in first_blocks:
                    first_macros.extend([m["name"] for m in blocks[bn]])
                for bn in second_blocks:
                    second_macros.extend([m["name"] for m in blocks[bn]])
                
                # Add "other" to the smaller half
                other_macros = [m["name"] for m in blocks.get("other", [])]
                if len(first_macros) <= len(second_macros):
                    first_macros.extend(other_macros)
                else:
                    second_macros.extend(other_macros)
                
                if first_macros and second_macros:
                    return [
                        self._create_split_group(group, first_macros, "top", macro_objs),
                        self._create_split_group(group, second_macros, "bottom", macro_objs)
                    ]
        
        # Fallback: split in half by list order
        mid = len(macros) // 2
        return [
            self._create_split_group(group, macros[:mid], "part1", macro_objs),
            self._create_split_group(group, macros[mid:], "part2", macro_objs)
        ]
    
    def _create_split_group(self, original: Dict, macro_names: List[str], suffix: str, all_macros: List[Dict]) -> Dict:
        """Create a new group from a subset of macros."""
        macro_objs = [m for m in all_macros if m["name"] in macro_names]
        
        total_area = sum(m.get("width", 0) * m.get("height", 0) for m in macro_objs)
        
        master_types = defaultdict(int)
        for m in macro_objs:
            master_types[m.get("master", "unknown")] += 1
        
        return {
            "id": f"{original['id']}_{suffix}",
            "tile": original.get("tile", ""),
            "component": f"{original.get('component', original['id'])}_{suffix}",
            "macros": macro_names,
            "macro_count": len(macro_names),
            "total_area": total_area,
            "master_types": dict(master_types),
            "split_from": original["id"]
        }
    
    def _create_groups_with_llm(self, design_analysis: Dict) -> List[Dict]:
        """Use Claude LLM to analyze hierarchy and create intelligent groups."""
        import re
        import json
        
        macros = design_analysis.get("macros", [])
        
        # Pre-extract tiles from macro names to ensure we find all of them
        tile_pattern = r'(y_\d+__x_\d+)'
        tiles_found = set()
        macros_by_tile = defaultdict(list)
        
        for m in macros:
            match = re.search(tile_pattern, m["name"])
            if match:
                tile = match.group(1)
                tiles_found.add(tile)
                macros_by_tile[tile].append(m["name"])
        
        tiles_found = sorted(tiles_found)
        logger.info(f"Pre-extracted {len(tiles_found)} tiles: {tiles_found}")
        
        # Build sample with macros from EACH tile (not just first 50)
        sample_names = []
        for tile in tiles_found:
            tile_macros = macros_by_tile[tile]
            # Take up to 10 samples per tile
            sample_names.extend(tile_macros[:10])
        
        # If no tiles found, use first 50
        if not sample_names:
            sample_names = [m["name"] for m in macros[:50]]
        
        # Create prompt for LLM with pre-extracted tile info
        # Calculate macro dimensions for context
        macro_dims = {}
        for m in macros:
            master = m.get("master", "unknown")
            if master not in macro_dims:
                macro_dims[master] = {"width": m.get("width", 0), "height": m.get("height", 0), "count": 0}
            macro_dims[master]["count"] += 1
        
        dims_summary = "\n".join([f"  - {k}: {v['width']:.1f}x{v['height']:.1f}μm, count={v['count']}" 
                                  for k, v in list(macro_dims.items())[:10]])
        
        prompt = f"""Analyze these macro instance names from a chip design for PLACEMENT-AWARE GROUPING.

## Design Info
- Total macros: {len(macros)}
- Macro types:
{dims_summary}

## Pre-extracted Tile Structure
{"I have identified " + str(len(tiles_found)) + " tiles: " + str(tiles_found) if tiles_found else "No tile structure detected (single-tile or flat design)"}

## Sample Macro Names
{chr(10).join(sample_names[:50])}

## Task: Create Placement-Aware Groups

Analyze the hierarchy and create groups optimized for PHYSICAL PLACEMENT, not just hierarchy.

**Grouping Principles:**
1. **Size Balancing**: Split large groups (>50 macros) into smaller balanced groups for symmetric placement
2. **Symmetric Opportunities**: If a subsystem has N blocks, consider grouping into top/bottom or left/right halves
3. **Functional Cohesion**: Keep functionally related macros together (e.g., data+tag of same cache block)
4. **Outliers Separate**: Single macros or very small sets should be separate groups for flexible placement

**Example for cache design:**
- icache (44 macros) → Keep together OR split into data/tag if beneficial
- nbdcache (88 macros) → Split into nbdcache_top (44) + nbdcache_bottom (44) for symmetry
- valid_dirty (1 macro) → Separate group for central placement

Output a JSON object:
{{
  "tile_pattern": "{tile_pattern if tiles_found else 'none'}",
  "tiles_found": {json.dumps(tiles_found) if tiles_found else '[]'},
  "component_patterns": {{
    "component_name": "regex or keyword to identify this component"
  }},
  "groups": [
    {{"name": "group_name", "pattern": "regex to match macros", "expected_count": N, "rationale": "why this grouping"}}
  ],
  "grouping_strategy": "overall placement-aware grouping strategy"
}}

Output ONLY valid JSON, no other text."""

        try:
            response = self.invoke_claude(prompt)
            
            # Clean response - remove markdown code blocks if present
            cleaned = response.strip()
            
            # Remove markdown code block markers
            if "```json" in cleaned:
                cleaned = re.sub(r'```json\s*', '', cleaned)
            if "```" in cleaned:
                cleaned = re.sub(r'```', '', cleaned)
            
            # Find JSON object in response
            json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', cleaned, re.DOTALL)
            if json_match:
                json_str = json_match.group(0)
                analysis = json.loads(json_str)
                
                # Ensure we use our pre-extracted tiles (LLM might miss some)
                if tiles_found and len(tiles_found) > len(analysis.get('tiles_found', [])):
                    analysis['tiles_found'] = tiles_found
                    logger.info(f"Using pre-extracted tiles: {tiles_found}")
                else:
                    logger.info(f"LLM grouping analysis tiles: {analysis.get('tiles_found', [])}")
                
                # Use the LLM's analysis to create groups
                return self._apply_llm_grouping(macros, analysis)
            else:
                logger.warning("Could not parse LLM response, falling back to hierarchy grouping")
                logger.debug(f"LLM response: {response[:500]}")
                return self._create_hierarchy_groups(macros)
                
        except json.JSONDecodeError as e:
            logger.warning(f"LLM grouping JSON parse error: {e}, falling back to hierarchy grouping")
            logger.debug(f"LLM response: {response[:500] if 'response' in dir() else 'N/A'}")
            return self._create_hierarchy_groups(macros)
        except Exception as e:
            logger.warning(f"LLM grouping failed: {e}, falling back to hierarchy grouping")
            return self._create_hierarchy_groups(macros)
    
    def _apply_llm_grouping(self, macros: List[Dict], analysis: Dict) -> List[Dict]:
        """Apply the LLM's grouping analysis to create groups."""
        import re
        
        groups_map = defaultdict(list)
        
        # Check if LLM provided explicit group definitions (new format)
        llm_groups = analysis.get("groups", [])
        if llm_groups:
            logger.info(f"Using LLM-defined groups: {[g.get('name') for g in llm_groups]}")
            return self._apply_explicit_groups(macros, llm_groups, analysis)
        
        # Fall back to pattern-based grouping
        # Get the tiles identified by LLM
        tiles_found = analysis.get("tiles_found", [])
        logger.info(f"LLM identified tiles: {tiles_found}")
        
        # Get the tile pattern from LLM, ensure it has a capture group
        llm_pattern = analysis.get("tile_pattern", "")
        if llm_pattern and not llm_pattern.startswith("("):
            llm_pattern = f"({llm_pattern})"
        
        # Default pattern if LLM didn't provide one
        tile_pattern = llm_pattern if llm_pattern else r'([a-zA-Z_]*\d+[a-zA-Z_]*\d+[a-zA-Z_]*)'
        
        for macro in macros:
            name = macro.get("name", "")
            
            # First, try to match known tiles from LLM analysis
            tile_id = ""
            for tile in tiles_found:
                if tile in name:
                    tile_id = tile
                    break
            
            # If no known tile matched, try the pattern
            if not tile_id:
                try:
                    tile_match = re.search(tile_pattern, name)
                    tile_id = tile_match.group(1) if tile_match else ""
                except re.error:
                    tile_id = ""
            
            # Extract component using LLM-provided patterns only
            component = "other"
            name_lower = name.lower()
            
            # Use component patterns from LLM if available
            component_patterns = analysis.get("component_patterns", {})
            for comp_name, pattern in component_patterns.items():
                if isinstance(pattern, str):
                    # Try regex first, fall back to substring
                    try:
                        if re.search(pattern, name, re.IGNORECASE):
                            component = comp_name
                            break
                    except re.error:
                        if pattern.lower() in name_lower:
                            component = comp_name
                            break
            
            # If no LLM pattern matched, extract component from hierarchy path
            if component == "other":
                # Split name by / or _ and find meaningful component
                parts = re.split(r'[/_]', name)
                # Look for meaningful parts (not just indices or generic names)
                for part in reversed(parts):
                    # Skip parts that are just numbers, single chars, or generic names
                    if len(part) > 3 and not part.isdigit() and part not in ['macro', 'mem', 'rmod', 'sram']:
                        component = part
                        break
            
            group_id = f"{tile_id}_{component}" if tile_id else component
            groups_map[group_id].append(macro)
        
        # Convert to list format with tile info properly set
        groups = []
        for group_id, group_macros in groups_map.items():
            master_counts = defaultdict(int)
            total_area = 0
            
            for m in group_macros:
                master_counts[m["master"]] += 1
                total_area += m["width"] * m["height"]
            
            # Extract tile from group_id
            tile_match = re.search(r'(y_\d+__x_\d+)', group_id)
            tile = tile_match.group(1) if tile_match else ""
            
            # Extract component (everything after tile_)
            if tile:
                component = group_id[len(tile)+1:] if group_id.startswith(tile) else group_id
            else:
                component = group_id
            
            groups.append({
                "id": group_id,
                "tile": tile,
                "component": component,
                "macros": [m["name"] for m in group_macros],
                "macro_count": len(group_macros),
                "total_area": total_area,
                "master_types": dict(master_counts)
            })
        
        logger.info(f"Created {len(groups)} groups using LLM analysis")
        return groups
    
    def _apply_explicit_groups(self, macros: List[Dict], llm_groups: List[Dict], analysis: Dict) -> List[Dict]:
        """Apply explicit group definitions from LLM."""
        import re
        
        groups_map = defaultdict(list)
        unmatched = []
        
        # Get tiles for multi-tile designs
        tiles_found = analysis.get("tiles_found", [])
        
        for macro in macros:
            name = macro.get("name", "")
            matched = False
            
            for group_def in llm_groups:
                group_name = group_def.get("name", "unknown")
                pattern = group_def.get("pattern", "")
                
                if not pattern:
                    continue
                
                try:
                    # Try regex match first
                    if re.search(pattern, name, re.IGNORECASE):
                        # For multi-tile designs, prepend tile ID
                        if tiles_found:
                            tile_id = ""
                            for tile in tiles_found:
                                if tile in name:
                                    tile_id = tile
                                    break
                            full_group_id = f"{tile_id}_{group_name}" if tile_id else group_name
                        else:
                            full_group_id = group_name
                        
                        groups_map[full_group_id].append(macro)
                        matched = True
                        break
                except re.error:
                    # Fall back to substring match
                    if pattern.lower() in name.lower():
                        groups_map[group_name].append(macro)
                        matched = True
                        break
            
            if not matched:
                unmatched.append(macro)
        
        # Put unmatched macros in an "other" group
        if unmatched:
            logger.warning(f"{len(unmatched)} macros didn't match any group pattern, placing in 'other'")
            groups_map["other"].extend(unmatched)
        
        # Convert to list format
        groups = []
        for group_id, group_macros in groups_map.items():
            total_area = sum(m.get("width", 0) * m.get("height", 0) for m in group_macros)
            master_counts = defaultdict(int)
            for m in group_macros:
                master_counts[m.get("master", "unknown")] += 1
            
            # Extract tile and component from group_id
            parts = group_id.split("_", 1)
            if len(parts) == 2 and any(t in parts[0] for t in ["y_", "x_"]):
                tile = parts[0]
                component = parts[1]
            else:
                tile = ""
                component = group_id
            
            groups.append({
                "id": group_id,
                "tile": tile,
                "component": component,
                "macros": [m["name"] for m in group_macros],
                "macro_count": len(group_macros),
                "total_area": total_area,
                "master_types": dict(master_counts)
            })
        
        logger.info(f"Created {len(groups)} groups using explicit LLM definitions")
        return groups

    def _create_hierarchy_groups(self, macros: List[Dict]) -> List[Dict]:
        """Create groups based on hierarchical naming."""
        # Group by tile and component
        groups_map = defaultdict(list)
        
        for macro in macros:
            hierarchy = macro.get("hierarchy", [])
            name = macro.get("name", "")
            
            # Extract tile identifier (e.g., y_0__x_1)
            tile_id = self._extract_tile_id(hierarchy)
            
            # Extract component type (e.g., l2s, dcache, icache)
            component = self._extract_component(hierarchy, name)
            
            group_id = f"{tile_id}_{component}" if tile_id else component
            groups_map[group_id].append(macro)
        
        # Convert to list format
        groups = []
        for group_id, group_macros in groups_map.items():
            # Analyze macro composition
            master_counts = defaultdict(int)
            total_area = 0
            
            for m in group_macros:
                master_counts[m["master"]] += 1
                total_area += m["width"] * m["height"]
            
            groups.append({
                "id": group_id,
                "tile": self._extract_tile_from_group_id(group_id),
                "component": self._extract_component_from_group_id(group_id),
                "macros": [m["name"] for m in group_macros],
                "macro_count": len(group_macros),
                "total_area": total_area,
                "master_types": dict(master_counts)
            })
        
        logger.info(f"Created {len(groups)} groups from hierarchy")
        return groups
    
    def _extract_tile_id(self, hierarchy: List[str]) -> str:
        """Extract tile identifier from hierarchy."""
        for part in hierarchy:
            # Look for patterns like y_0__x_1, y_1__x_0, etc.
            if "y_" in part and "x_" in part:
                # Extract just the tile coordinate part
                if "__tile_node" in part:
                    return part.split("__tile_node")[0]
                return part
        return ""
    
    def _extract_component(self, hierarchy: List[str], name: str) -> str:
        """Extract component type from hierarchy or name dynamically."""
        import re
        
        # Build full path
        full_path = "/".join(hierarchy) + "/" + name if hierarchy else name
        
        # Split into parts and find meaningful component names
        parts = re.split(r'[/_]', full_path)
        
        # Find the most meaningful part (likely a component name)
        # Skip generic terms, indices, and short names
        skip_terms = {'macro', 'mem', 'rmod', 'sram', 'tile', 'node', 'core', 'be', 'rf', 
                      'block', 'inst', 'top', 'bottom', 'left', 'right', 'a', 'b'}
        
        component = "other"
        subtype = ""
        
        for part in parts:
            part_lower = part.lower()
            # Skip if too short, numeric, or generic
            if len(part) <= 2 or part.isdigit() or part_lower in skip_terms:
                continue
            
            # Check for data/tag subtype
            if part_lower in ['data', 'tag', 'valid', 'dirty']:
                subtype = part_lower
                continue
            
            # This looks like a component name
            if len(part) > 3:
                component = part_lower
        
        # Append subtype if found
        if subtype and component != "other":
            return f"{component}_{subtype}"
        
        return component
    
    def _extract_tile_from_group_id(self, group_id: str) -> str:
        """Extract tile from group ID."""
        # Group IDs look like: y_0__x_0_regfile, y_1__x_1_l2s_data
        # Tile pattern: y_N__x_M
        import re
        match = re.search(r'(y_\d+__x_\d+)', group_id)
        if match:
            return match.group(1)
        return ""
    
    def _extract_component_from_group_id(self, group_id: str) -> str:
        """Extract component from group ID."""
        # Remove tile prefix if present
        if "y_" in group_id and "x_" in group_id:
            # Find where tile ID ends
            parts = group_id.split("_")
            for i, part in enumerate(parts):
                if part.startswith("x"):
                    # Component starts after x_N
                    return "_".join(parts[i+2:]) if i + 2 < len(parts) else "unknown"
        return group_id
    
    def _calculate_group_connectivity(
        self,
        groups: List[Dict],
        connectivity: Dict
    ) -> Dict[str, Dict[str, int]]:
        """Calculate connectivity between groups."""
        group_connectivity = defaultdict(lambda: defaultdict(int))
        
        # Build macro to group mapping
        macro_to_group = {}
        for group in groups:
            for macro in group["macros"]:
                macro_to_group[macro] = group["id"]
        
        # Calculate inter-group connections
        instance_connections = connectivity.get("instance_connections", {})
        
        for inst1, connections in instance_connections.items():
            group1 = macro_to_group.get(inst1)
            if not group1:
                continue
            
            if isinstance(connections, dict):
                for inst2, weight in connections.items():
                    group2 = macro_to_group.get(inst2)
                    if not group2 or group1 == group2:
                        continue
                    
                    group_connectivity[group1][group2] += weight
        
        return {k: dict(v) for k, v in group_connectivity.items()}
    
    def _identify_similar_groups(self, groups: List[Dict]) -> List[Dict]:
        """Identify sets of similar groups (same macro count and types)."""
        # Create signature for each group
        def get_signature(group: Dict) -> Tuple:
            masters = tuple(sorted(group["master_types"].items()))
            return (group["macro_count"], masters)
        
        # Group by signature
        signature_groups = defaultdict(list)
        for group in groups:
            sig = get_signature(group)
            signature_groups[sig].append(group["id"])
        
        # Create similar group sets (only for groups with 2+ members)
        similar_sets = []
        for sig, group_ids in signature_groups.items():
            if len(group_ids) > 1:
                # Pick reference group (first one alphabetically by tile)
                sorted_ids = sorted(group_ids)
                
                similar_sets.append({
                    "set_id": f"similar_{len(similar_sets)}",
                    "groups": sorted_ids,
                    "reference": sorted_ids[0],
                    "macro_count": sig[0],
                    "master_types": dict(sig[1])
                })
        
        logger.info(f"Identified {len(similar_sets)} similar group sets")
        return similar_sets
    
    def _enrich_io_connections(
        self,
        groups: List[Dict],
        io_connections_from_nets: Dict[str, List[str]],
        io_pins: List[Dict]
    ) -> Dict[str, Any]:
        """
        Enrich IO connections with position and direction info.
        
        Args:
            groups: List of group dictionaries
            io_connections_from_nets: Pre-computed {group_id: [io_pin_names]} from parser
            io_pins: List of IO pin dictionaries with position info
            
        Returns:
            {group_id: {"pins": [names], "directions": {"N": count, "S": count, ...}}}
        """
        # Build IO pin position lookup
        io_pin_positions = {}
        for pin in io_pins:
            io_pin_positions[pin.get("name", "")] = {
                "x": pin.get("x", 0),
                "y": pin.get("y", 0),
                "direction": pin.get("direction", "")
            }
        
        # Get core boundary for direction inference
        design_analysis = self.load_design_analysis()
        core = design_analysis.get("core_boundary", {})
        core_llx = core.get("llx", 0)
        core_lly = core.get("lly", 0)
        core_urx = core.get("urx", 1000)
        core_ury = core.get("ury", 1000)
        
        def infer_direction(x: float, y: float) -> str:
            """Infer IO direction based on position relative to core."""
            margin = 50  # Consider pins within margin of edge
            if y >= core_ury - margin:
                return "N"
            elif y <= core_lly + margin:
                return "S"
            elif x >= core_urx - margin:
                return "E"
            elif x <= core_llx + margin:
                return "W"
            return "?"
        
        # Map our group IDs to the parser's group IDs (they may differ slightly)
        # Parser uses tile_component, we use more specific IDs
        group_io_mapping = defaultdict(lambda: {"pins": [], "directions": defaultdict(int)})
        
        for group in groups:
            group_id = group["id"]
            # The parser groups by tile_component pattern
            # Check if any parser group ID matches part of our group ID
            for parser_group_id, io_names in io_connections_from_nets.items():
                if parser_group_id in group_id or group_id in parser_group_id:
                    for io_name in io_names:
                        if io_name not in group_io_mapping[group_id]["pins"]:
                            group_io_mapping[group_id]["pins"].append(io_name)
                            
                            # Get direction
                            if io_name in io_pin_positions:
                                pos = io_pin_positions[io_name]
                                direction = pos.get("direction") or infer_direction(pos["x"], pos["y"])
                                group_io_mapping[group_id]["directions"][direction] += 1
        
        # Convert to regular dict
        result = {}
        for group_id, data in group_io_mapping.items():
            if data["pins"]:  # Only include groups with IO connections
                result[group_id] = {
                    "pins": data["pins"],
                    "pin_count": len(data["pins"]),
                    "directions": dict(data["directions"])
                }
        
        logger.info(f"Enriched IO connections for {len(result)} groups")
        return result
    
    def _generate_grouping_reason(
        self,
        groups_data: Dict,
        connectivity_data: Dict,
        similar_data: Dict,
        design_analysis: Dict
    ) -> None:
        """Generate markdown document explaining grouping decisions."""
        iteration = self.state_manager.get_group_iteration()
        
        content = f"""# Iteration {iteration}: Grouping Decisions

## Design Overview

- **Design**: {design_analysis.get('design_name', 'Unknown')}
- **Total Macros**: {design_analysis['statistics']['total_macros']}
- **Total IO Pins**: {design_analysis['statistics']['total_io_pins']}
- **Macro Utilization**: {design_analysis['statistics']['macro_utilization']:.1%}

## Grouping Summary

- **Total Groups**: {groups_data['group_count']}
- **Similar Group Sets**: {similar_data['total_sets']}
- **Total Inter-Group Connections**: {connectivity_data['total_connections']}

## Group Details

| Group ID | Macros | Area (μm²) | Master Types |
|----------|--------|------------|--------------|
"""
        for group in groups_data["groups"]:
            masters_str = ", ".join(f"{k}:{v}" for k, v in group["master_types"].items())
            content += f"| {group['id']} | {group['macro_count']} | {group['total_area']:.0f} | {masters_str} |\n"
        
        content += """
## Similar Group Sets

These groups have identical macro configurations and should have mirrored placements:

"""
        for sim_set in similar_data["similar_group_sets"]:
            content += f"### {sim_set['set_id']}\n"
            content += f"- **Reference**: {sim_set['reference']}\n"
            content += f"- **Groups**: {', '.join(sim_set['groups'])}\n"
            content += f"- **Macro Count**: {sim_set['macro_count']}\n\n"
        
        content += """
## Grouping Strategy

1. **Hierarchy-based grouping**: Macros grouped by tile and component type
2. **Component identification**: L2S, D-Cache, I-Cache, CCE, Regfile
3. **Similar group detection**: Groups with same macro count and master types
4. **Reference selection**: First group alphabetically selected as reference
"""
        
        self.save_reasoning(f"{iteration:02d}_group_reason.md", content)
