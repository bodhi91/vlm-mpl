"""
Group Placer Agent for the Multi-Agent Macro Placement Framework.

Assigns bounding box regions for each group on the floorplan.
"""

from typing import Dict, Any, List, Tuple, Optional
import logging
import math

from agents.base_agent import BaseAgent
from core.state_manager import StateManager
from core.claude_interface import ClaudeInterface
from core.config import Config

logger = logging.getLogger(__name__)


class GroupPlacerAgent(BaseAgent):
    """
    Assigns bounding box regions for each group on the floorplan.
    
    Handles:
    - Area allocation based on macro area + margins
    - Quadrant/tile-based placement
    - IO proximity considerations
    - Group connectivity optimization
    """
    
    def __init__(
        self,
        state_manager: StateManager,
        claude: ClaudeInterface,
        config: Config
    ):
        """Initialize the group placer agent."""
        super().__init__(
            name="group_placer",
            state_manager=state_manager,
            claude=claude,
            config=config,
            prompt_file="group_placer_prompt.md"
        )
    
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute the group placement task.
        
        Args:
            context: Contains 'iteration' number
        
        Returns:
            Result with 'success' key and placement summary
        """
        iteration = context.get("iteration", 1)
        bypass_area_check = context.get("bypass_area_check", False)
        self.log_action("group_placement_start", "started", {"iteration": iteration})
        
        try:
            # Load required data
            design_analysis = self.load_design_analysis()
            groups_data = self.load_groups()
            similar_data = self.state_manager.load_json("similar_groups.json")
            
            # Load connectivity summary (lightweight version from parser)
            connectivity_summary = self.state_manager.load_json("connectivity_summary.json") or {}
            group_connectivity = connectivity_summary.get("group_connectivity", {})
            
            core = design_analysis.get("core_boundary", {})
            groups = groups_data.get("groups", [])
            io_pins = design_analysis.get("io_pins", [])
            io_connections = groups_data.get("io_connections", {})
            
            # Get previous issues if iterating
            issues = self.get_current_issues()
            
            # Build macro lookup for bounding box validation
            macros = design_analysis.get("macros", [])
            macro_by_name = {m["name"]: m for m in macros}
            
            # Layer 1: Proactive area check - detect if groups can't fit
            # Skip if we've exhausted merge options (bypass_area_check=True)
            if not bypass_area_check:
                area_check = self._check_area_feasibility(groups, core, macro_by_name)
                if area_check.get("needs_regrouping"):
                    logger.warning(f"Area check failed: {area_check.get('reason')}")
                    logger.warning(f"Group utilization: {area_check.get('utilization', 0):.1%}")
                    
                    # Store the regrouping suggestion for the workflow
                    self.state_manager.state["area_check_failed"] = True
                    self.state_manager.state["merge_suggestions"] = area_check.get("merge_suggestions", [])
                    self.state_manager.save()
                    
                    # Return with regrouping flag - let workflow handle it
                    return {
                        "success": True,
                        "needs_regrouping": True,
                        "reason": area_check.get("reason"),
                        "merge_suggestions": area_check.get("merge_suggestions", [])
                    }
            else:
                logger.info("Bypassing area check - proceeding with tight packing")
            
            # Use Claude LLM for intelligent group placement
            group_placements = self._place_groups_with_llm(
                groups=groups,
                core_boundary=core,
                similar_groups=similar_data.get("similar_group_sets", []),
                connectivity=group_connectivity,
                io_connections=io_connections,
                io_pins=io_pins,
                issues=issues,
                macro_by_name=macro_by_name
            )
            
            # Validate and fix bounding boxes to ensure they fit macros
            group_placements = self._validate_and_fix_bboxes(
                group_placements, groups, macro_by_name, core
            )
            
            # Deduplicate placements (safeguard against any bug that might create duplicates)
            seen_ids = set()
            unique_placements = []
            for p in group_placements:
                if p["id"] not in seen_ids:
                    seen_ids.add(p["id"])
                    unique_placements.append(p)
                else:
                    logger.warning(f"Removed duplicate placement for {p['id']}")
            
            if len(unique_placements) != len(group_placements):
                logger.error(f"Found {len(group_placements) - len(unique_placements)} duplicate placements!")
            
            group_placements = unique_placements
            
            # Save placements
            placement_data = {
                "iteration": iteration,
                "placements": group_placements,
                "core_boundary": core
            }
            self.state_manager.save_json("group_placements.json", placement_data)
            
            # Count overlaps for history
            overlap_count = self._count_overlaps(group_placements)
            
            # Record iteration history for accumulated learning
            self.state_manager.add_iteration_history(
                phase="group_placement",
                iteration=iteration,
                summary=f"Placed {len(group_placements)} groups, {overlap_count} overlaps",
                issues=issues if issues else []
            )
            
            # Generate placement documentation
            self._generate_placement_doc(
                iteration, group_placements, core, group_connectivity
            )
            
            self.log_action("group_placement_complete", "success", {
                "iteration": iteration,
                "groups_placed": len(group_placements),
                "overlaps": overlap_count
            })
            
            return {
                "success": True,
                "groups_placed": len(group_placements),
                "iteration": iteration
            }
            
        except Exception as e:
            logger.error(f"Group placement failed: {e}")
            self.log_action("group_placement_complete", "failed", {"error": str(e)})
            return {"success": False, "error": str(e)}
    
    def _check_area_feasibility(
        self,
        groups: List[Dict],
        core_boundary: Dict,
        macro_by_name: Dict
    ) -> Dict[str, Any]:
        """
        Check if groups can feasibly fit in the core area.
        
        Returns dict with:
        - needs_regrouping: True if groups can't fit
        - utilization: percentage of core used by groups
        - merge_suggestions: suggested merges if needed
        """
        core_llx = core_boundary.get("llx", 0)
        core_lly = core_boundary.get("lly", 0)
        core_urx = core_boundary.get("urx", 0)
        core_ury = core_boundary.get("ury", 0)
        
        core_width = core_urx - core_llx
        core_height = core_ury - core_lly
        core_area = core_width * core_height
        
        if core_area <= 0:
            return {"needs_regrouping": False}
        
        # Calculate minimum area for each group
        channel_width = self.config.constraints.channel_width
        boundary_margin = self.config.constraints.boundary_margin
        
        total_min_area = 0
        group_areas = []
        
        for group in groups:
            group_macro_names = group.get("macros", [])
            if not group_macro_names:
                continue
            
            # Get actual macro objects for this group
            group_macros = [macro_by_name[name] for name in group_macro_names if name in macro_by_name]
            if not group_macros:
                continue
            
            # Calculate minimum bbox needed for this group
            min_width, min_height = self._calculate_min_bbox(group_macros, channel_width, boundary_margin)
            
            # Add margins (already included in _calculate_min_bbox but add boundary margins)
            min_width += 2 * boundary_margin
            min_height += 2 * boundary_margin
            
            group_area = min_width * min_height
            total_min_area += group_area
            group_areas.append({
                "id": group["id"],
                "min_area": group_area,
                "min_width": min_width,
                "min_height": min_height,
                "macro_count": len(group_macro_names)
            })
        
        # Calculate utilization
        utilization = total_min_area / core_area if core_area > 0 else 0
        
        # If utilization > 95%, groups can't fit without overlap
        UTILIZATION_THRESHOLD = 0.95
        
        if utilization > UTILIZATION_THRESHOLD:
            logger.warning(f"Group area ({total_min_area:.0f} μm²) exceeds {UTILIZATION_THRESHOLD:.0%} of core ({core_area:.0f} μm²)")
            
            # Generate merge suggestions from similar groups
            similar_data = self.state_manager.load_json("similar_groups.json") or {}
            merge_suggestions = self._generate_merge_suggestions(
                groups, similar_data.get("similar_group_sets", []), group_areas
            )
            
            return {
                "needs_regrouping": True,
                "reason": f"Groups need {utilization:.1%} of core area (max {UTILIZATION_THRESHOLD:.0%})",
                "utilization": utilization,
                "total_min_area": total_min_area,
                "core_area": core_area,
                "merge_suggestions": merge_suggestions
            }
        
        return {
            "needs_regrouping": False,
            "utilization": utilization
        }
    
    def _generate_merge_suggestions(
        self,
        groups: List[Dict],
        similar_sets: List[Dict],
        group_areas: List[Dict]
    ) -> List[Dict]:
        """Generate merge suggestions from similar groups."""
        suggestions = []
        
        # Sort similar sets by number of groups (merge sets with most groups first)
        for group_set in sorted(similar_sets, key=lambda x: len(x.get("groups", [])), reverse=True):
            set_groups = group_set.get("groups", [])
            
            if len(set_groups) >= 2:
                # Suggest merging first two groups
                suggestions.append({
                    "group1": set_groups[0],
                    "group2": set_groups[1],
                    "reason": f"Similar groups with {group_set.get('macro_count', '?')} macros each - merge to reduce bbox overhead"
                })
        
        # If no similar groups, suggest merging smallest adjacent groups
        if not suggestions and len(groups) >= 2:
            # Sort by macro count, merge smallest
            sorted_groups = sorted(group_areas, key=lambda x: x.get("macro_count", 0))
            if len(sorted_groups) >= 2:
                suggestions.append({
                    "group1": sorted_groups[0]["id"],
                    "group2": sorted_groups[1]["id"],
                    "reason": "Smallest groups - merge to reduce total count"
                })
        
        return suggestions
    
    def _validate_and_fix_bboxes(
        self,
        placements: List[Dict],
        groups: List[Dict],
        macro_by_name: Dict,
        core_boundary: Dict
    ) -> List[Dict]:
        """Validate and fix bounding boxes to ensure they can fit all macros."""
        from collections import defaultdict
        
        channel_width = self.config.constraints.channel_width
        boundary_margin = self.config.constraints.boundary_margin
        
        # Build group lookup
        group_by_id = {g["id"]: g for g in groups}
        placement_by_id = {p["id"]: p for p in placements}
        
        fixed_placements = []
        
        for placement in placements:
            group_id = placement["id"]
            group = group_by_id.get(group_id, {})
            
            if not group:
                fixed_placements.append(placement)
                continue
            
            # Get macros for this group
            group_macros = [macro_by_name.get(m) for m in group.get("macros", []) if m in macro_by_name]
            if not group_macros:
                fixed_placements.append(placement)
                continue
            
            # Calculate minimum required dimensions
            min_width, min_height = self._calculate_min_bbox(group_macros, channel_width, boundary_margin)
            
            # Current dimensions
            cur_width = placement["urx"] - placement["llx"]
            cur_height = placement["ury"] - placement["lly"]
            
            # Expand if needed
            if cur_width < min_width or cur_height < min_height:
                new_width = max(cur_width, min_width)
                new_height = max(cur_height, min_height)
                
                # Expand from center
                center_x = (placement["llx"] + placement["urx"]) / 2
                center_y = (placement["lly"] + placement["ury"]) / 2
                
                new_llx = center_x - new_width / 2
                new_lly = center_y - new_height / 2
                new_urx = center_x + new_width / 2
                new_ury = center_y + new_height / 2
                
                # Clamp to core boundary
                core_llx = core_boundary.get("llx", 0)
                core_lly = core_boundary.get("lly", 0)
                core_urx = core_boundary.get("urx", 10000)
                core_ury = core_boundary.get("ury", 10000)
                
                # Shift if out of bounds
                if new_llx < core_llx:
                    shift = core_llx - new_llx
                    new_llx += shift
                    new_urx += shift
                if new_lly < core_lly:
                    shift = core_lly - new_lly
                    new_lly += shift
                    new_ury += shift
                if new_urx > core_urx:
                    shift = new_urx - core_urx
                    new_llx -= shift
                    new_urx -= shift
                if new_ury > core_ury:
                    shift = new_ury - core_ury
                    new_lly -= shift
                    new_ury -= shift
                
                logger.info(f"Expanded {group_id} bbox from {cur_width:.0f}x{cur_height:.0f} to {new_width:.0f}x{new_height:.0f}")
                
                fixed_placements.append({
                    "id": group_id,
                    "llx": max(new_llx, core_llx),
                    "lly": max(new_lly, core_lly),
                    "urx": min(new_urx, core_urx),
                    "ury": min(new_ury, core_ury)
                })
            else:
                fixed_placements.append(placement)
        
        # DISABLED: Algorithmic overlap resolution was causing oscillation
        # Let the LLM fully own the placement solution without post-processing
        # that might introduce new overlaps
        
        # Just log remaining overlaps for feedback
        # Use epsilon to ignore edge-touching (overlap area must be > 1 sq micron)
        OVERLAP_EPSILON = 1.0  # Minimum overlap in microns to count as real overlap
        remaining_overlaps = 0
        for i, p1 in enumerate(fixed_placements):
            for p2 in fixed_placements[i+1:]:
                # Calculate actual overlap dimensions
                ox = min(p1['urx'], p2['urx']) - max(p1['llx'], p2['llx'])
                oy = min(p1['ury'], p2['ury']) - max(p1['lly'], p2['lly'])
                # Only count as overlap if both dimensions are positive (not just edge-touching)
                if ox > OVERLAP_EPSILON and oy > OVERLAP_EPSILON:
                    remaining_overlaps += 1
        
        if remaining_overlaps > 0:
            logger.warning(f"Still have {remaining_overlaps} group overlaps after bbox expansion")
        else:
            logger.info("No group overlaps after bbox expansion")
        
        return fixed_placements
    
    def _resolve_group_overlaps(
        self,
        placements: List[Dict],
        core_boundary: Dict
    ) -> List[Dict]:
        """Detect overlapping groups - let LLM fix via iteration, no hardcoded fixes."""
        from collections import defaultdict
        
        if not placements:
            return placements
        
        core_llx = core_boundary.get("llx", 0)
        core_lly = core_boundary.get("lly", 0)
        core_urx = core_boundary.get("urx", 10000)
        core_ury = core_boundary.get("ury", 10000)
        
        # Just detect and log overlaps - don't fix them algorithmically
        # The LLM should fix them in the next iteration based on feedback
        
        # Group placements by tile for overlap resolution
        by_tile = defaultdict(list)
        for p in placements:
            for tile in ['y_0__x_0', 'y_0__x_1', 'y_1__x_0', 'y_1__x_1']:
                if p['id'].startswith(tile):
                    by_tile[tile].append(p)
                    break
        
        # Process each tile to resolve intra-tile overlaps
        for tile, tile_placements in by_tile.items():
            # Sort by area (largest first) - they get priority
            tile_placements.sort(key=lambda p: (p['urx']-p['llx'])*(p['ury']-p['lly']), reverse=True)
            
            # Iteratively resolve overlaps within this tile
            for max_iter in range(10):
                overlaps_found = False
                
                for i, p1 in enumerate(tile_placements):
                    for j, p2 in enumerate(tile_placements):
                        if i >= j:
                            continue
                        
                        # Check overlap
                        if (p1['llx'] < p2['urx'] and p1['urx'] > p2['llx'] and
                            p1['lly'] < p2['ury'] and p1['ury'] > p2['lly']):
                            overlaps_found = True
                            
                            # Calculate overlap amounts
                            overlap_x = min(p1['urx'], p2['urx']) - max(p1['llx'], p2['llx'])
                            overlap_y = min(p1['ury'], p2['ury']) - max(p1['lly'], p2['lly'])
                            
                            if overlap_x < overlap_y:
                                # Push horizontally
                                p2_center_x = (p2['llx'] + p2['urx']) / 2
                                p1_center_x = (p1['llx'] + p1['urx']) / 2
                                
                                shift = overlap_x + 10
                                if p2_center_x > p1_center_x:
                                    p2['llx'] += shift
                                    p2['urx'] += shift
                                else:
                                    p2['llx'] -= shift
                                    p2['urx'] -= shift
                            else:
                                # Push vertically
                                p2_center_y = (p2['lly'] + p2['ury']) / 2
                                p1_center_y = (p1['lly'] + p1['ury']) / 2
                                
                                shift = overlap_y + 10
                                if p2_center_y > p1_center_y:
                                    p2['lly'] += shift
                                    p2['ury'] += shift
                                else:
                                    p2['lly'] -= shift
                                    p2['ury'] -= shift
                            
                            # Clamp to core boundary
                            if p2['llx'] < core_llx:
                                shift = core_llx - p2['llx']
                                p2['llx'] += shift
                                p2['urx'] += shift
                            if p2['lly'] < core_lly:
                                shift = core_lly - p2['lly']
                                p2['lly'] += shift
                                p2['ury'] += shift
                            if p2['urx'] > core_urx:
                                shift = p2['urx'] - core_urx
                                p2['llx'] -= shift
                                p2['urx'] -= shift
                            if p2['ury'] > core_ury:
                                shift = p2['ury'] - core_ury
                                p2['lly'] -= shift
                                p2['ury'] -= shift
                
                if not overlaps_found:
                    break
        
        # Return the ORIGINAL placements list (now modified in place)
        resolved = placements
        
        # Count remaining overlaps for logging
        remaining_overlaps = 0
        for i, p1 in enumerate(resolved):
            for p2 in resolved[i+1:]:
                if (p1['llx'] < p2['urx'] and p1['urx'] > p2['llx'] and
                    p1['lly'] < p2['ury'] and p1['ury'] > p2['lly']):
                    remaining_overlaps += 1
        
        if remaining_overlaps > 0:
            logger.warning(f"Still have {remaining_overlaps} group overlaps after resolution")
        else:
            logger.info("All group overlaps resolved")
        
        return resolved
    
    def _calculate_min_bbox(
        self,
        macros: List[Dict],
        channel_width: float,
        boundary_margin: float
    ) -> Tuple[float, float]:
        """Calculate minimum bounding box dimensions for a group of macros.
        
        Uses adaptive grid layout - arranges macros in a grid that 
        minimizes aspect ratio while fitting all macros.
        """
        import math
        from collections import defaultdict
        
        if not macros:
            return (0, 0)
        
        # Group by master type (same width/height)
        by_master = defaultdict(list)
        for m in macros:
            key = (round(m["width"], 2), round(m["height"], 2))
            by_master[key].append(m)
        
        # Calculate total required dimensions
        total_width = 0
        total_height = 0
        
        for (macro_width, macro_height), group_macros in by_master.items():
            n = len(group_macros)
            
            # Find optimal grid arrangement (minimize aspect ratio)
            # Try different column counts and pick best
            best_cols = 1
            best_aspect_diff = float('inf')
            
            for cols in range(1, n + 1):
                rows = math.ceil(n / cols)
                grid_width = cols * macro_width + (cols - 1) * channel_width
                grid_height = rows * macro_height + (rows - 1) * channel_width
                aspect = max(grid_width, grid_height) / max(min(grid_width, grid_height), 0.001)
                
                # Prefer aspect ratios close to 1 (square-ish)
                # But also prefer even column counts for back-to-back pairing
                aspect_diff = abs(aspect - 1.0)
                if cols % 2 == 0:
                    aspect_diff -= 0.1  # Slight preference for even columns
                
                if aspect_diff < best_aspect_diff:
                    best_aspect_diff = aspect_diff
                    best_cols = cols
            
            # Calculate dimensions with best layout
            best_rows = math.ceil(n / best_cols)
            group_width = best_cols * macro_width + (best_cols - 1) * channel_width
            group_height = best_rows * macro_height + (best_rows - 1) * channel_width
            
            # Accumulate (groups of different sizes stack)
            total_width = max(total_width, group_width)
            total_height += group_height + channel_width
        
        # Remove extra channel at end, add margins
        total_height = max(0, total_height - channel_width)
        total_width += 2 * boundary_margin
        total_height += 2 * boundary_margin
        
        return (total_width, total_height)
    
    def _format_connectivity_for_prompt(self, connectivity: Dict) -> str:
        """Format connectivity data as a concise summary for the LLM prompt."""
        if not connectivity:
            return "No connectivity data available."
        
        # Get top connections for each group (limit to top 3)
        lines = []
        for group_id, connections in connectivity.items():
            if not connections:
                continue
            # Sort by connection strength
            sorted_conns = sorted(connections.items(), key=lambda x: -x[1])[:3]
            if sorted_conns:
                conn_strs = [f"{g2}({count})" for g2, count in sorted_conns]
                lines.append(f"- {group_id}: connected to {', '.join(conn_strs)}")
        
        if not lines:
            return "No significant inter-group connections."
        
        # Limit total lines
        if len(lines) > 15:
            lines = lines[:15]
            lines.append(f"... and {len(connectivity) - 15} more groups")
        
        return "\n".join(lines)
    
    def _format_io_connections_for_prompt(self, io_connections: Dict) -> str:
        """Format IO connection data as a concise summary for the LLM prompt."""
        if not io_connections:
            return "No IO connection data available."
        
        lines = []
        for group_id, data in io_connections.items():
            if isinstance(data, dict):
                pin_count = data.get("pin_count", len(data.get("pins", [])))
                directions = data.get("directions", {})
                if directions:
                    dir_strs = [f"{d}:{c}" for d, c in directions.items()]
                    lines.append(f"- {group_id}: {pin_count} IO pins ({', '.join(dir_strs)})")
                elif pin_count > 0:
                    lines.append(f"- {group_id}: {pin_count} IO pins")
            elif isinstance(data, list) and data:
                lines.append(f"- {group_id}: {len(data)} IO pins")
        
        if not lines:
            return "No groups have significant IO connections."
        
        # Limit lines
        if len(lines) > 12:
            lines = lines[:12]
            lines.append(f"... and {len(io_connections) - 12} more groups with IO")
        
        return "\n".join(lines)

    def _place_groups_with_llm(
        self,
        groups: List[Dict],
        core_boundary: Dict,
        similar_groups: List[Dict],
        connectivity: Dict,
        io_connections: Dict,
        io_pins: List[Dict],
        issues: List[str],
        macro_by_name: Dict = None
    ) -> List[Dict]:
        """Use Claude LLM for intelligent group placement."""
        import json
        import re
        
        core_llx = core_boundary.get("llx", 0)
        core_lly = core_boundary.get("lly", 0)
        core_urx = core_boundary.get("urx", 0)
        core_ury = core_boundary.get("ury", 0)
        core_width = core_urx - core_llx
        core_height = core_ury - core_lly
        
        channel_width = self.config.constraints.channel_width
        boundary_margin = self.config.constraints.boundary_margin
        
        # Build group summary WITH minimum required dimensions
        group_summary = []
        for g in groups:
            # Calculate minimum required dimensions for this group
            min_width, min_height = 100, 100  # Default
            if macro_by_name:
                group_macros = [macro_by_name.get(m) for m in g.get("macros", []) if m in macro_by_name]
                if group_macros:
                    min_width, min_height = self._calculate_min_bbox(
                        group_macros, channel_width, boundary_margin
                    )
            
            group_summary.append({
                "id": g["id"],
                "tile": g.get("tile", ""),
                "component": g.get("component", ""),
                "macro_count": g["macro_count"],
                "min_width": round(min_width, 0),
                "min_height": round(min_height, 0)
            })
        
        # Build issues context - include specific overlap information if available
        issues_context = ""
        has_overlaps = False
        
        if issues:
            issues_context = "\n".join(f"- {issue}" for issue in issues)
            
            # Add quality improvement guidance based on issues
            quality_guidance = []
            for issue in issues:
                issue_lower = issue.lower()
                if "symmetry" in issue_lower:
                    quality_guidance.append(
                        "**IMPROVE SYMMETRY**: Place groups with same component type (e.g., all dcache_data) "
                        "at symmetric positions. If y_0__x_0_dcache_data is at (x,y), then:\n"
                        "  - y_0__x_1_dcache_data should be at (core_width - x, y) (X-mirrored)\n"
                        "  - y_1__x_0_dcache_data should be at (x, core_height - y) (Y-mirrored)\n"
                        "  - y_1__x_1_dcache_data should be at (core_width - x, core_height - y) (point-mirrored)"
                    )
                elif "tile" in issue_lower or "clustering" in issue_lower:
                    quality_guidance.append(
                        "**IMPROVE TILE CLUSTERING**: Keep groups in their designated quadrants:\n"
                        "  - y_0__x_0_* groups → Bottom-Right quadrant (x > center, y < center)\n"
                        "  - y_0__x_1_* groups → Bottom-Left quadrant (x < center, y < center)\n"
                        "  - y_1__x_0_* groups → Top-Right quadrant (x > center, y > center)\n"
                        "  - y_1__x_1_* groups → Top-Left quadrant (x < center, y < center)"
                    )
                elif "alignment" in issue_lower:
                    quality_guidance.append(
                        "**IMPROVE ALIGNMENT**: Align group edges with each other. Use common X and Y coordinates "
                        "where possible. Groups in the same row should share LLY/URY, groups in same column should share LLX/URX."
                    )
                elif "compactness" in issue_lower:
                    quality_guidance.append(
                        "**IMPROVE COMPACTNESS**: Pack groups tightly. Reduce gaps between groups. "
                        "Use the minimum required dimensions - don't add excessive margins."
                    )
            
            if quality_guidance:
                issues_context += "\n\n## QUALITY IMPROVEMENT GUIDANCE\n\n"
                issues_context += "\n\n".join(quality_guidance)
        
        # Load previous group placements to provide as starting point and detect overlaps
        prev_placements = self.state_manager.load_json("group_placements.json")
        previous_positions_context = ""
        overlaps = []
        
        if prev_placements and prev_placements.get("placements"):
            prev = prev_placements["placements"]
            prev_by_id = {p['id']: p for p in prev}
            
            # Build previous positions as starting point
            previous_positions_context = "\n## PREVIOUS PLACEMENT (ADJUST FROM THESE - don't start over!)\n"
            previous_positions_context += "Make INCREMENTAL adjustments to fix overlaps, don't create a completely new layout:\n\n"
            for p in prev:
                previous_positions_context += f"- {p['id']}: ({p['llx']:.0f},{p['lly']:.0f})-({p['urx']:.0f},{p['ury']:.0f})\n"
            
            # Detect overlaps - limit to 3 most critical
            for i, p1 in enumerate(prev):
                for p2 in prev[i+1:]:
                    if (p1['llx'] < p2['urx'] and p1['urx'] > p2['llx'] and
                        p1['lly'] < p2['ury'] and p1['ury'] > p2['lly']):
                        ox = min(p1['urx'], p2['urx']) - max(p1['llx'], p2['llx'])
                        oy = min(p1['ury'], p2['ury']) - max(p1['lly'], p2['lly'])
                        overlaps.append((p1, p2, ox, oy))
            
            # Filter out edge-touching (require actual overlap area)
            real_overlaps = [(p1, p2, ox, oy) for p1, p2, ox, oy in overlaps if ox > 1.0 and oy > 1.0]
            
            if real_overlaps:
                has_overlaps = True
                issues_context += f"\n\n**CRITICAL: {len(real_overlaps)} OVERLAPS - FIX ONLY THESE 3 FIRST:**\n"
                overlaps = real_overlaps  # Use filtered list
                # Only show 3 most critical overlaps to avoid confusion
                for p1, p2, ox, oy in overlaps[:3]:
                    issues_context += f"\n**{p1['id']}** overlaps **{p2['id']}** by {ox:.0f}x{oy:.0f}μm\n"
                    if ox < oy:
                        issues_context += f"  → Move {p2['id']} RIGHT by {ox + 10:.0f}μm (set llx={p2['llx'] + ox + 10:.0f})\n"
                    else:
                        issues_context += f"  → Move {p2['id']} UP by {oy + 10:.0f}μm (set lly={p2['lly'] + oy + 10:.0f})\n"
                
                if len(overlaps) > 3:
                    issues_context += f"\n(+{len(overlaps) - 3} more overlaps will be fixed in subsequent iterations)\n"
        
        if not issues_context:
            issues_context = "None - focus on quality metrics"
        
        # Simpler history - just show overlap counts
        history = self.state_manager.get_iteration_history("group_placement")
        history_context = ""
        if history:
            history_context = "\n\n## Overlap Trend (goal: reach 0)\n"
            for h in history[-5:]:
                history_context += f"- Iteration {h['iteration']}: {h['summary']}\n"
        
        # Build the prompt
        half_width = core_width / 2
        half_height = core_height / 2
        
        prompt = f"""You are an expert chip floorplanning engineer. {"Fix overlapping groups" if overlaps else "Place group bounding boxes"}.

## Core Boundary: {core_width:.0f} x {core_height:.0f} (quadrant size: {half_width:.0f} x {half_height:.0f})
{previous_positions_context}
## OVERLAPS TO FIX
{issues_context}
{history_context}

## Groups (min_width x min_height required)
{json.dumps(group_summary, indent=2)}

## Quadrant Rules
- y_0__x_0_* → BOTTOM-RIGHT (llx >= {half_width:.0f}, lly < {half_height:.0f})
- y_0__x_1_* → BOTTOM-LEFT (llx < {half_width:.0f}, lly < {half_height:.0f})
- y_1__x_0_* → TOP-RIGHT (llx >= {half_width:.0f}, lly >= {half_height:.0f})
- y_1__x_1_* → TOP-LEFT (llx < {half_width:.0f}, lly >= {half_height:.0f})

## Instructions
{"1. START FROM PREVIOUS POSITIONS - only adjust what's needed to fix overlaps" if overlaps else "1. Place groups in their correct quadrants"}
2. Each bbox must be at least min_width x min_height
3. No overlaps: if (g1.llx < g2.urx AND g1.urx > g2.llx AND g1.lly < g2.ury AND g1.ury > g2.lly) → overlap!
4. 20μm margin from core edges

Output ONLY a JSON array:
[{{"id": "...", "llx": ..., "lly": ..., "urx": ..., "ury": ...}}, ...]"""

        try:
            response = self.invoke_claude(prompt)
            logger.info(f"LLM response length: {len(response)}, first 200 chars: {response[:200]}")
            
            # Clean response - remove markdown code blocks if present
            cleaned = response.strip()
            if "```json" in cleaned:
                cleaned = re.sub(r'```json\s*', '', cleaned)
            if "```" in cleaned:
                cleaned = re.sub(r'```', '', cleaned)
            cleaned = cleaned.strip()
            
            # Extract JSON array from response - find balanced brackets
            placements = self._extract_json_array(cleaned)
            if placements:
                logger.info(f"LLM placed {len(placements)} groups")
                return placements
            
            logger.warning("Could not parse LLM placement response, using fallback")
            logger.info(f"LLM response (cleaned): {cleaned[:500]}")
            return self._place_groups_fallback(groups, core_boundary, connectivity)
                
        except json.JSONDecodeError as e:
            logger.warning(f"LLM group placement JSON parse error: {e}, using fallback")
            return self._place_groups_fallback(groups, core_boundary, connectivity)
        except Exception as e:
            logger.warning(f"LLM group placement failed: {e}, using fallback")
            return self._place_groups_fallback(groups, core_boundary, connectivity)
    
    def _extract_json_array(self, text: str) -> Optional[List[Dict]]:
        """Extract a JSON array from text that may contain other content."""
        import json
        
        # Find the first '[' which likely starts the JSON array
        start_idx = text.find('[')
        if start_idx == -1:
            return None
        
        # Find the matching ']' by counting brackets
        bracket_count = 0
        end_idx = -1
        
        for i in range(start_idx, len(text)):
            if text[i] == '[':
                bracket_count += 1
            elif text[i] == ']':
                bracket_count -= 1
                if bracket_count == 0:
                    end_idx = i
                    break
        
        if end_idx == -1:
            return None
        
        # Extract the JSON substring
        json_str = text[start_idx:end_idx + 1]
        
        try:
            result = json.loads(json_str)
            if isinstance(result, list):
                return result
        except json.JSONDecodeError as e:
            logger.warning(f"JSON array parse error: {e}")
        
        return None
    
    def _place_groups_fallback(
        self,
        groups: List[Dict],
        core_boundary: Dict,
        connectivity: Dict
    ) -> List[Dict]:
        """Fallback placement when LLM is not available."""
        # Identify tile structure
        tiles = self._identify_tiles(groups)
        
        if tiles:
            return self._place_by_tiles(groups, tiles, core_boundary, [])
        else:
            return self._place_generic(groups, core_boundary, connectivity)

    def _place_groups(
        self,
        groups: List[Dict],
        core_boundary: Dict,
        similar_groups: List[Dict],
        connectivity: Dict,
        io_pins: List[Dict],
        issues: List[str]
    ) -> List[Dict]:
        """Place groups on the floorplan (legacy method)."""
        
        # Extract core dimensions
        core_llx = core_boundary.get("llx", 0)
        core_lly = core_boundary.get("lly", 0)
        core_urx = core_boundary.get("urx", 0)
        core_ury = core_boundary.get("ury", 0)
        core_width = core_urx - core_llx
        core_height = core_ury - core_lly
        center_x = core_llx + core_width / 2
        center_y = core_lly + core_height / 2
        
        # Identify tile structure
        tiles = self._identify_tiles(groups)
        
        placements = []
        
        if tiles:
            # Place by tile quadrant
            placements = self._place_by_tiles(
                groups, tiles, core_boundary, io_pins
            )
        else:
            # Generic placement by area
            placements = self._place_generic(
                groups, core_boundary, connectivity
            )
        
        return placements
    
    def _identify_tiles(self, groups: List[Dict]) -> Dict[str, List[str]]:
        """Identify tile structure from group IDs."""
        import re
        tiles = {}
        
        for group in groups:
            tile = group.get("tile", "")
            
            # Try to extract tile from group ID if not already set
            if not tile:
                match = re.search(r'(y_\d+__x_\d+)', group.get("id", ""))
                if match:
                    tile = match.group(1)
            
            if tile:
                if tile not in tiles:
                    tiles[tile] = []
                tiles[tile].append(group["id"])
        
        logger.info(f"Identified {len(tiles)} tiles: {list(tiles.keys())}")
        return tiles
    
    def _place_by_tiles(
        self,
        groups: List[Dict],
        tiles: Dict[str, List[str]],
        core_boundary: Dict,
        io_pins: List[Dict]
    ) -> List[Dict]:
        """Place groups organized by tile quadrants."""
        placements = []
        
        core_llx = core_boundary.get("llx", 0)
        core_lly = core_boundary.get("lly", 0)
        core_urx = core_boundary.get("urx", 0)
        core_ury = core_boundary.get("ury", 0)
        core_width = core_urx - core_llx
        core_height = core_ury - core_lly
        center_x = core_llx + core_width / 2
        center_y = core_lly + core_height / 2
        
        # Classify IO pins by region
        bottom_io = [p for p in io_pins if p.get("edge") == "bottom"]
        
        # Define quadrant boundaries
        quadrants = {
            "y_0__x_0": {"llx": center_x, "lly": core_lly, "urx": core_urx, "ury": center_y},  # BR
            "y_0__x_1": {"llx": core_llx, "lly": core_lly, "urx": center_x, "ury": center_y},  # BL
            "y_1__x_0": {"llx": center_x, "lly": center_y, "urx": core_urx, "ury": core_ury},  # TR
            "y_1__x_1": {"llx": core_llx, "lly": center_y, "urx": center_x, "ury": core_ury},  # TL
        }
        
        # Place each group
        for group in groups:
            tile = group.get("tile", "")
            quadrant = quadrants.get(tile)
            
            if quadrant:
                # Place within quadrant
                placement = self._place_group_in_quadrant(group, quadrant, tile)
            else:
                # Place in center if no tile assignment
                placement = {
                    "id": group["id"],
                    "llx": center_x - 100,
                    "lly": center_y - 100,
                    "urx": center_x + 100,
                    "ury": center_y + 100
                }
            
            placements.append(placement)
        
        return placements
    
    def _place_group_in_quadrant(
        self,
        group: Dict,
        quadrant: Dict,
        tile: str
    ) -> Dict:
        """Place a group within its tile quadrant."""
        q_llx = quadrant["llx"]
        q_lly = quadrant["lly"]
        q_urx = quadrant["urx"]
        q_ury = quadrant["ury"]
        q_width = q_urx - q_llx
        q_height = q_ury - q_lly
        
        component = group.get("component", "other")
        area = group.get("total_area", 0)
        
        # Calculate required dimensions with margin
        margin_factor = 1.3  # 30% margin for routing
        required_area = area * margin_factor
        
        # Estimate dimensions (try to be roughly square)
        side = math.sqrt(required_area)
        
        # Position based on component type
        # Components are arranged in an L-shape pattern
        
        if "l2s_data" in component:
            # L2S data goes on outer corner (away from center)
            if "y_0" in tile:  # Bottom tiles
                llx = q_llx if "x_1" in tile else q_urx - min(side, q_width * 0.5)
                lly = q_lly
            else:  # Top tiles
                llx = q_llx if "x_1" in tile else q_urx - min(side, q_width * 0.5)
                lly = q_ury - min(side, q_height * 0.4)
                
            placement = {
                "id": group["id"],
                "llx": llx,
                "lly": lly,
                "urx": llx + min(side, q_width * 0.5),
                "ury": lly + min(side, q_height * 0.4)
            }
            
        elif "cache" in component or "icache" in component or "dcache" in component:
            # Cache components go on the other side
            cache_width = min(side, q_width * 0.35)
            cache_height = min(side, q_height * 0.35)
            
            if "y_0" in tile:  # Bottom tiles
                if "x_1" in tile:  # BL
                    llx = q_urx - cache_width - 20
                    lly = q_lly + q_height * 0.1
                else:  # BR
                    llx = q_llx + 20
                    lly = q_lly + q_height * 0.1
            else:  # Top tiles
                if "x_1" in tile:  # TL
                    llx = q_urx - cache_width - 20
                    lly = q_ury - cache_height - q_height * 0.1
                else:  # TR
                    llx = q_llx + 20
                    lly = q_ury - cache_height - q_height * 0.1
            
            placement = {
                "id": group["id"],
                "llx": llx,
                "lly": lly,
                "urx": llx + cache_width,
                "ury": lly + cache_height
            }
            
        else:
            # Other components (CCE, regfile) go in the middle area
            comp_width = min(side, q_width * 0.25)
            comp_height = min(side, q_height * 0.2)
            
            llx = q_llx + q_width * 0.25
            lly = q_lly + q_height * 0.4
            
            placement = {
                "id": group["id"],
                "llx": llx,
                "lly": lly,
                "urx": llx + comp_width,
                "ury": lly + comp_height
            }
        
        return placement
    
    def _place_generic(
        self,
        groups: List[Dict],
        core_boundary: Dict,
        connectivity: Dict
    ) -> List[Dict]:
        """Generic placement for non-tile-based designs."""
        placements = []
        
        core_llx = core_boundary.get("llx", 0)
        core_lly = core_boundary.get("lly", 0)
        core_urx = core_boundary.get("urx", 0)
        core_ury = core_boundary.get("ury", 0)
        core_width = core_urx - core_llx
        core_height = core_ury - core_lly
        
        # Simple grid-based placement
        n_groups = len(groups)
        cols = math.ceil(math.sqrt(n_groups))
        rows = math.ceil(n_groups / cols)
        
        cell_width = core_width / cols
        cell_height = core_height / rows
        
        for i, group in enumerate(groups):
            col = i % cols
            row = i // cols
            
            margin = 20
            
            placement = {
                "id": group["id"],
                "llx": core_llx + col * cell_width + margin,
                "lly": core_lly + row * cell_height + margin,
                "urx": core_llx + (col + 1) * cell_width - margin,
                "ury": core_lly + (row + 1) * cell_height - margin
            }
            placements.append(placement)
        
        return placements
    
    def _count_overlaps(self, placements: List[Dict]) -> int:
        """Count the number of overlapping group bounding boxes."""
        overlaps = 0
        for i, p1 in enumerate(placements):
            for p2 in placements[i+1:]:
                if (p1.get('llx', 0) < p2.get('urx', 0) and 
                    p1.get('urx', 0) > p2.get('llx', 0) and
                    p1.get('lly', 0) < p2.get('ury', 0) and 
                    p1.get('ury', 0) > p2.get('lly', 0)):
                    overlaps += 1
        return overlaps
    
    def _generate_placement_doc(
        self,
        iteration: int,
        placements: List[Dict],
        core_boundary: Dict,
        connectivity_data: Dict
    ) -> None:
        """Generate group placement documentation."""
        content = f"""# Iteration {iteration}: Group Placement Plan

## Core Boundary
- **LLX, LLY**: ({core_boundary.get('llx', 0)}, {core_boundary.get('lly', 0)})
- **URX, URY**: ({core_boundary.get('urx', 0)}, {core_boundary.get('ury', 0)})

## Group Bounding Boxes

| Group ID | LLX | LLY | URX | URY | Width | Height |
|----------|-----|-----|-----|-----|-------|--------|
"""
        for p in placements:
            width = p['urx'] - p['llx']
            height = p['ury'] - p['lly']
            content += f"| {p['id']} | {p['llx']:.1f} | {p['lly']:.1f} | {p['urx']:.1f} | {p['ury']:.1f} | {width:.1f} | {height:.1f} |\n"
        
        content += """
## Placement Strategy

1. **Tile-based organization**: Groups placed in their respective tile quadrants
2. **Component layout**: L-shape pattern with L2S on outer edges
3. **IO proximity**: Bottom tiles closer to IO pins
4. **Similar groups**: Mirrored placement across quadrants
"""
        
        self.save_reasoning(f"{iteration:02d}_group_placement.md", content)
