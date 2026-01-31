"""
Macro Placer Agent for the Multi-Agent Macro Placement Framework.

Places individual macros within their group bounding boxes.
"""

from typing import Dict, Any, List, Tuple, Optional
import logging
import math
from collections import defaultdict

from agents.base_agent import BaseAgent
from core.state_manager import StateManager
from core.claude_interface import ClaudeInterface
from core.config import Config

logger = logging.getLogger(__name__)


class MacroPlacerAgent(BaseAgent):
    """
    Places individual macros within their group bounding boxes.
    
    Handles:
    - Reference group placement with detailed positioning
    - Back-to-back stacking (R0+MY pairs)
    - Vertical stacking for same-width macros
    - Transform-based placement for similar groups
    - Channel spacing enforcement
    """
    
    def __init__(
        self,
        state_manager: StateManager,
        claude: ClaudeInterface,
        config: Config
    ):
        """Initialize the macro placer agent."""
        super().__init__(
            name="macro_placer",
            state_manager=state_manager,
            claude=claude,
            config=config,
            prompt_file="macro_placer_prompt.md"
        )
    
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute the macro placement task.
        
        Args:
            context: Contains 'iteration' number
        
        Returns:
            Result with 'success' key and placement summary
        """
        iteration = context.get("iteration", 1)
        self.log_action("macro_placement_start", "started", {"iteration": iteration})
        
        try:
            # Load required data
            design_analysis = self.load_design_analysis()
            groups_data = self.load_groups()
            group_placements = self.load_group_placements()
            similar_data = self.state_manager.load_json("similar_groups.json")
            
            macros = design_analysis.get("macros", [])
            groups = groups_data.get("groups", [])
            g_placements = group_placements.get("placements", [])
            core = design_analysis.get("core_boundary", {})
            similar_sets = similar_data.get("similar_group_sets", [])
            
            # Get previous issues if iterating
            issues = self.get_current_issues()
            
            # Load previous validation results if available
            validation = self.state_manager.load_json("validation_report.json")
            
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
            placement_data = {
                "iteration": iteration,
                "placements": macro_placements,
                "core_boundary": core
            }
            self.state_manager.save_json("macro_placements.json", placement_data)
            
            # Record iteration history for accumulated learning
            self.state_manager.add_iteration_history(
                phase="macro_placement",
                iteration=iteration,
                summary=f"Placed {len(macro_placements)} macros",
                issues=issues if issues else []
            )
            
            # Generate placement documentation
            self._generate_placement_doc(iteration, macro_placements, groups)
            
            self.log_action("macro_placement_complete", "success", {
                "iteration": iteration,
                "macros_placed": len(macro_placements)
            })
            
            return {
                "success": True,
                "macros_placed": len(macro_placements),
                "iteration": iteration
            }
            
        except Exception as e:
            logger.error(f"Macro placement failed: {e}")
            self.log_action("macro_placement_complete", "failed", {"error": str(e)})
            return {"success": False, "error": str(e)}
    
    def _place_macros_with_llm(
        self,
        macros: List[Dict],
        groups: List[Dict],
        group_placements: List[Dict],
        similar_sets: List[Dict],
        core_boundary: Dict,
        issues: List[str],
        validation: Dict,
        iteration: int
    ) -> List[Dict]:
        """Use Claude LLM for intelligent macro placement."""
        import json
        import re
        
        core_llx = core_boundary.get("llx", 0)
        core_lly = core_boundary.get("lly", 0)
        core_urx = core_boundary.get("urx", 0)
        core_ury = core_boundary.get("ury", 0)
        
        # Identify reference groups only (not all 36)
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
        
        # Build macro lookup
        macro_by_name = {m["name"]: m for m in macros}
        placement_by_group = {p["id"]: p for p in group_placements}
        group_by_id = {g["id"]: g for g in groups}
        
        # Build context for ALL groups (for grounding)
        all_group_summary = []
        for g in groups:
            bbox = placement_by_group.get(g["id"], {})
            all_group_summary.append({
                "id": g["id"],
                "tile": g.get("tile", ""),
                "component": g.get("component", ""),
                "macro_count": g["macro_count"],
                "bbox": f"({bbox.get('llx',0):.0f},{bbox.get('lly',0):.0f})-({bbox.get('urx',0):.0f},{bbox.get('ury',0):.0f})"
            })
        
        # Build detailed info for reference groups only
        ref_group_info = []
        for g in groups:
            if g["id"] not in reference_groups:
                continue
            
            bbox = placement_by_group.get(g["id"], {})
            
            # Get ALL macro details for this group
            macro_list = []
            for mname in g["macros"]:
                m = macro_by_name.get(mname)
                if m:
                    macro_list.append({
                        "name": mname.split("/")[-1],
                        "full_name": mname,
                        "w": m["width"],
                        "h": m["height"]
                    })
            
            ref_group_info.append({
                "id": g["id"],
                "tile": g.get("tile", ""),
                "component": g.get("component", ""),
                "bbox_llx": bbox.get("llx", 0),
                "bbox_lly": bbox.get("lly", 0),
                "bbox_urx": bbox.get("urx", 0),
                "bbox_ury": bbox.get("ury", 0),
                "macros": macro_list
            })
        
        # Pick one reference group to place
        target_group = ref_group_info[0] if ref_group_info else None
        
        if not target_group:
            return self._place_all_macros(macros, groups, group_placements, similar_sets, core_boundary, issues)
        
        # Include iteration history for accumulated learning
        history = self.state_manager.get_iteration_history("macro_placement")
        history_text = ""
        if history:
            history_text = "\n## Previous Attempts (LEARN FROM THESE)\n"
            for h in history[-5:]:
                history_text += f"- Iteration {h['iteration']}: {h['summary']}\n"
                if h.get('issues'):
                    for issue in h['issues'][:2]:
                        history_text += f"  - {issue[:80]}\n"
        
        # Build validation context
        validation_text = ""
        if validation and validation.get('overlap_count', 0) > 0:
            validation_text = f"""
## Previous Issues (Iteration {iteration})
- Overlaps: {validation.get('overlap_count', 0)} - MUST FIX
- Stacking violations: {validation.get('stacking_violation_count', 0)}
"""
            if validation.get('overlaps'):
                validation_text += "Overlapping macros:\n"
                for ov in validation['overlaps'][:10]:
                    m1 = ov['macro1'].split('/')[-1]
                    m2 = ov['macro2'].split('/')[-1]
                    validation_text += f"  - {m1} <-> {m2}\n"
        
        # Full context prompt focused on ONE group's output
        prompt = f"""You are an expert chip floorplanning engineer placing macros for a BSG chip.

## Design Context
- Core boundary: ({core_llx:.0f}, {core_lly:.0f}) to ({core_urx:.0f}, {core_ury:.0f})
- 4 tiles in 2x2 arrangement: y_0__x_0 (bottom-right), y_0__x_1 (bottom-left), y_1__x_0 (top-right), y_1__x_1 (top-left)
- Each tile has similar components that should be placed symmetrically

## All Groups Overview
{json.dumps(all_group_summary, indent=2)}

## Similar Group Sets (reference + transformed copies)
{json.dumps(similar_sets, indent=2)}
{validation_text}
{history_text}

## YOUR TASK: Place macros for group "{target_group['id']}"

This is a REFERENCE group. Its placement will be mirrored/rotated to create placements for similar groups.

### Bounding Box
LLX: {target_group['bbox_llx']:.1f}, LLY: {target_group['bbox_lly']:.1f}
URX: {target_group['bbox_urx']:.1f}, URY: {target_group['bbox_ury']:.1f}
Size: {target_group['bbox_urx']-target_group['bbox_llx']:.1f} x {target_group['bbox_ury']-target_group['bbox_lly']:.1f}

### Macros to Place ({len(target_group['macros'])} total)
"""
        for m in target_group['macros']:
            prompt += f"- {m['name']}: {m['w']:.1f} x {m['h']:.1f}\n"
        
        prompt += f"""
### Placement Rules
1. **Back-to-back stacking**: Pair macros as R0 + MY (mirror-Y), placed horizontally adjacent with 0 gap
2. **Vertical stacking**: Stack pairs vertically with 0 gap between same-width macros
3. **Channel spacing**: 20μm between different stacks/columns
4. **Boundary margin**: Start 20μm from bounding box edges
5. **Pin orientation**: R0 = pins face left, MY = pins face right (for routing channels)

### Output Format
Provide a JSON array with placement for EACH macro:
```json
[
  {{"name": "{target_group['macros'][0]['name']}", "llx": <number>, "lly": <number>, "orient": "R0"}},
  ...
]
```

Place all {len(target_group['macros'])} macros. Ensure no overlaps within the group."""

        try:
            response = self.invoke_claude(prompt)
            
            # Clean response - remove markdown code blocks if present
            cleaned = response.strip()
            if "```json" in cleaned:
                cleaned = re.sub(r'```json\s*', '', cleaned)
            if "```" in cleaned:
                cleaned = re.sub(r'```', '', cleaned)
            
            # Extract JSON array using bracket matching
            llm_placements = self._extract_json_array(cleaned)
            if llm_placements:
                logger.info(f"LLM provided {len(llm_placements)} placements for {target_group['id']}")
                
                # Enrich LLM placements with group_id and full macro names
                enriched_placements = []
                macro_name_map = {m['name']: m['full_name'] for m in target_group['macros']}
                
                for p in llm_placements:
                    short_name = p.get('name', '')
                    full_name = macro_name_map.get(short_name, '')
                    
                    if full_name and full_name in macro_by_name:
                        macro = macro_by_name[full_name]
                        enriched_placements.append({
                            "macro_name": full_name,
                            "llx": float(p.get('llx', 0)),
                            "lly": float(p.get('lly', 0)),
                            "width": macro["width"],
                            "height": macro["height"],
                            "orientation": p.get('orient', p.get('orientation', 'R0')),
                            "group_id": target_group['id'],
                            "derived_from": None,
                            "llm_placed": True
                        })
                
                if enriched_placements:
                    # Complete the placement using the LLM guidance + algorithmic fallback
                    return self._complete_placement_with_llm_guidance(
                        macros, groups, group_placements, similar_sets, 
                        core_boundary, enriched_placements
                    )
            
            # Fallback to algorithmic placement
            logger.info("Using algorithmic placement fallback")
            return self._place_all_macros(
                macros, groups, group_placements, similar_sets, core_boundary, issues
            )
            
        except Exception as e:
            logger.warning(f"LLM macro placement failed: {e}, using fallback")
            return self._place_all_macros(
                macros, groups, group_placements, similar_sets, core_boundary, issues
            )
    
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
    
    def _complete_placement_with_llm_guidance(
        self,
        macros: List[Dict],
        groups: List[Dict],
        group_placements: List[Dict],
        similar_sets: List[Dict],
        core_boundary: Dict,
        llm_placements: List[Dict]
    ) -> List[Dict]:
        """Complete placement using LLM guidance for reference groups."""
        # Build lookup structures
        macro_by_name = {m["name"]: m for m in macros}
        group_by_id = {g["id"]: g for g in groups}
        placement_by_group = {p["id"]: p for p in group_placements}
        
        # Track which groups have LLM placements
        llm_placed_groups = set()
        llm_placements_by_group = defaultdict(list)
        for p in llm_placements:
            group_id = p.get("group_id", "")
            llm_placements_by_group[group_id].append(p)
            llm_placed_groups.add(group_id)
        
        # Build reference mapping
        reference_map = {}
        transform_map = {}
        for sim_set in similar_sets:
            ref = sim_set["reference"]
            for group_id in sim_set["groups"]:
                reference_map[group_id] = ref
                if group_id != ref:
                    transform_map[group_id] = self._determine_transform(ref, group_id)
        
        all_placements = []
        reference_placements = {}
        
        # First pass: use LLM placements for reference groups, fallback for others
        for group in groups:
            group_id = group["id"]
            is_reference = group_id not in reference_map or reference_map[group_id] == group_id
            
            if is_reference:
                if group_id in llm_placed_groups:
                    # Use LLM placements directly for this group
                    group_llm = llm_placements_by_group[group_id]
                    # Validate and enrich LLM placements with missing fields
                    enriched = []
                    for p in group_llm:
                        macro = macro_by_name.get(p.get("macro_name", ""))
                        if macro:
                            enriched.append({
                                "macro_name": p["macro_name"],
                                "llx": p.get("llx", 0),
                                "lly": p.get("lly", 0),
                                "width": macro["width"],
                                "height": macro["height"],
                                "orientation": p.get("orientation", "R0"),
                                "group_id": group_id,
                                "derived_from": None,
                                "llm_placed": True
                            })
                    reference_placements[group_id] = enriched
                    all_placements.extend(enriched)
                else:
                    # Fallback to algorithmic placement
                    group_macros = [macro_by_name[m] for m in group["macros"] if m in macro_by_name]
                    group_bbox = placement_by_group.get(group_id, {})
                    placements = self._place_group_macros(
                        group_id=group_id,
                        macros=group_macros,
                        bbox=group_bbox,
                        core_boundary=core_boundary
                    )
                    reference_placements[group_id] = placements
                    all_placements.extend(placements)
        
        # Second pass: transform for similar groups
        for group in groups:
            group_id = group["id"]
            ref_id = reference_map.get(group_id)
            
            if ref_id and ref_id != group_id:
                transform = transform_map.get(group_id, "copy")
                ref_placements_list = reference_placements.get(ref_id, [])
                group_bbox = placement_by_group.get(group_id, {})
                ref_bbox = placement_by_group.get(ref_id, {})
                
                transformed = self._transform_placements(
                    ref_placements=ref_placements_list,
                    ref_bbox=ref_bbox,
                    target_bbox=group_bbox,
                    transform=transform,
                    group_id=group_id,
                    group_macros=[macro_by_name[m] for m in group["macros"] if m in macro_by_name]
                )
                all_placements.extend(transformed)
        
        return all_placements

    def _place_all_macros(
        self,
        macros: List[Dict],
        groups: List[Dict],
        group_placements: List[Dict],
        similar_sets: List[Dict],
        core_boundary: Dict,
        issues: List[str]
    ) -> List[Dict]:
        """Place all macros using reference + transform approach (fallback)."""
        
        # Build lookup structures
        macro_by_name = {m["name"]: m for m in macros}
        group_by_id = {g["id"]: g for g in groups}
        placement_by_group = {p["id"]: p for p in group_placements}
        
        # Build reference mapping
        reference_map = {}  # group_id -> reference_group_id
        transform_map = {}  # group_id -> transform_type
        
        for sim_set in similar_sets:
            ref = sim_set["reference"]
            for group_id in sim_set["groups"]:
                reference_map[group_id] = ref
                if group_id != ref:
                    transform_map[group_id] = self._determine_transform(ref, group_id)
        
        all_placements = []
        reference_placements = {}  # group_id -> list of placements
        
        # First pass: place reference groups
        for group in groups:
            group_id = group["id"]
            is_reference = group_id not in reference_map or reference_map[group_id] == group_id
            
            if is_reference:
                group_macros = [macro_by_name[m] for m in group["macros"] if m in macro_by_name]
                group_bbox = placement_by_group.get(group_id, {})
                
                placements = self._place_group_macros(
                    group_id=group_id,
                    macros=group_macros,
                    bbox=group_bbox,
                    core_boundary=core_boundary
                )
                
                reference_placements[group_id] = placements
                all_placements.extend(placements)
        
        # Second pass: transform for similar groups
        for group in groups:
            group_id = group["id"]
            ref_id = reference_map.get(group_id)
            
            if ref_id and ref_id != group_id:
                # This group needs transformation from reference
                transform = transform_map.get(group_id, "copy")
                ref_placements = reference_placements.get(ref_id, [])
                group_bbox = placement_by_group.get(group_id, {})
                ref_bbox = placement_by_group.get(ref_id, {})
                
                transformed = self._transform_placements(
                    ref_placements=ref_placements,
                    ref_bbox=ref_bbox,
                    target_bbox=group_bbox,
                    transform=transform,
                    group_id=group_id,
                    group_macros=[macro_by_name[m] for m in group["macros"] if m in macro_by_name]
                )
                
                all_placements.extend(transformed)
        
        return all_placements
    
    def _determine_transform(self, ref_id: str, target_id: str) -> str:
        """Determine the transform type between reference and target group."""
        # Extract tile coordinates
        def get_coords(group_id: str) -> Tuple[int, int]:
            if "y_0__x_0" in group_id:
                return (0, 0)
            elif "y_0__x_1" in group_id:
                return (1, 0)
            elif "y_1__x_0" in group_id:
                return (0, 1)
            elif "y_1__x_1" in group_id:
                return (1, 1)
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
    
    def _place_group_macros(
        self,
        group_id: str,
        macros: List[Dict],
        bbox: Dict,
        core_boundary: Dict
    ) -> List[Dict]:
        """Place macros within a group using back-to-back stacking."""
        placements = []
        
        if not macros or not bbox:
            return placements
        
        # Sort macros by size (larger first)
        sorted_macros = sorted(macros, key=lambda m: m["width"] * m["height"], reverse=True)
        
        # Group by width for vertical stacking
        by_width = defaultdict(list)
        for m in sorted_macros:
            by_width[round(m["width"], 2)].append(m)
        
        # Get placement parameters
        channel_width = self.config.constraints.channel_width
        boundary_margin = self.config.constraints.boundary_margin
        
        llx = bbox.get("llx", 0) + boundary_margin
        lly = bbox.get("lly", 0) + boundary_margin
        urx = bbox.get("urx", 0) - boundary_margin
        ury = bbox.get("ury", 0) - boundary_margin
        
        current_x = llx
        current_y = lly
        max_row_height = 0
        
        # Place macros in back-to-back pairs
        for width, width_macros in sorted(by_width.items(), key=lambda x: -x[0]):
            for i in range(0, len(width_macros), 2):
                # Get pair
                m1 = width_macros[i]
                m2 = width_macros[i + 1] if i + 1 < len(width_macros) else None
                
                pair_width = m1["width"] + (m2["width"] if m2 else 0)
                row_height = max(m1["height"], m2["height"] if m2 else 0)
                
                # Check if we need to start a new row
                if current_x + pair_width > urx and current_x > llx:
                    current_x = llx
                    current_y += max_row_height + channel_width
                    max_row_height = 0
                
                # Check if we're still within bounds
                if current_y + row_height > ury:
                    logger.warning(f"Group {group_id}: macros exceed bounding box")
                    break
                
                # Place first macro (R0)
                placements.append({
                    "macro_name": m1["name"],
                    "llx": current_x,
                    "lly": current_y,
                    "width": m1["width"],
                    "height": m1["height"],
                    "orientation": "R0",
                    "group_id": group_id,
                    "derived_from": None
                })
                current_x += m1["width"]
                
                # Place second macro (MY) if exists - back to back
                if m2:
                    placements.append({
                        "macro_name": m2["name"],
                        "llx": current_x,
                        "lly": current_y,
                        "width": m2["width"],
                        "height": m2["height"],
                        "orientation": "MY",
                        "group_id": group_id,
                        "derived_from": None
                    })
                    current_x += m2["width"]
                
                # Add channel after pair
                current_x += channel_width
                max_row_height = max(max_row_height, row_height)
        
        return placements
    
    def _get_macro_mapping_with_llm(
        self,
        ref_names: List[str],
        target_names: List[str],
        ref_group_id: str,
        target_group_id: str
    ) -> Dict[str, str]:
        """Use LLM to intelligently map reference macros to target macros."""
        import json
        import re
        
        # First try algorithmic mapping based on tile substitution
        # Extract tile patterns
        ref_tile = None
        target_tile = None
        for tile in ['y_0__x_0', 'y_0__x_1', 'y_1__x_0', 'y_1__x_1']:
            if tile in ref_group_id:
                ref_tile = tile
            if tile in target_group_id:
                target_tile = tile
        
        mapping = {}
        if ref_tile and target_tile and ref_tile != target_tile:
            # Simple substitution: replace tile pattern in path
            for ref_name in ref_names:
                target_name = ref_name.replace(ref_tile, target_tile)
                if target_name in target_names:
                    mapping[ref_name] = target_name
        
        # If simple substitution worked for all, return
        if len(mapping) == len(ref_names):
            return mapping
        
        # Otherwise, use LLM for intelligent mapping
        prompt = f"""Map reference macros to target macros based on their hierarchical structure.

Reference group: {ref_group_id}
Target group: {target_group_id}

Reference macros:
{json.dumps(ref_names[:20], indent=2)}

Target macros:
{json.dumps(target_names[:20], indent=2)}

The macros follow a hierarchical naming. Map each reference macro to its corresponding target macro.
Output JSON object with reference names as keys and target names as values:
```json
{{"ref_macro_full_path": "target_macro_full_path", ...}}
```"""

        try:
            response = self.invoke_claude(prompt)
            
            # Parse JSON from response
            cleaned = response.strip()
            cleaned = re.sub(r'```json\s*', '', cleaned)
            cleaned = re.sub(r'```', '', cleaned)
            
            json_match = re.search(r'\{[\s\S]*\}', cleaned)
            if json_match:
                llm_mapping = json.loads(json_match.group(0))
                # Validate mapping
                valid_mapping = {}
                for ref, target in llm_mapping.items():
                    if ref in ref_names and target in target_names:
                        valid_mapping[ref] = target
                if valid_mapping:
                    logger.info(f"LLM mapped {len(valid_mapping)} macros from {ref_group_id} to {target_group_id}")
                    return valid_mapping
        except Exception as e:
            logger.debug(f"LLM mapping failed: {e}, using fallback")
        
        # Fallback: match by path suffix after tile
        for ref_name in ref_names:
            if ref_name in mapping:
                continue
            # Get path after tile pattern
            ref_suffix = ref_name
            if ref_tile:
                parts = ref_name.split(ref_tile)
                if len(parts) > 1:
                    ref_suffix = parts[-1]
            
            for target_name in target_names:
                if target_name in mapping.values():
                    continue
                target_suffix = target_name
                if target_tile:
                    parts = target_name.split(target_tile)
                    if len(parts) > 1:
                        target_suffix = parts[-1]
                
                if ref_suffix == target_suffix:
                    mapping[ref_name] = target_name
                    break
        
        return mapping
    
    def _transform_placements(
        self,
        ref_placements: List[Dict],
        ref_bbox: Dict,
        target_bbox: Dict,
        transform: str,
        group_id: str,
        group_macros: List[Dict]
    ) -> List[Dict]:
        """Transform reference placements to target group."""
        import json
        import re
        
        placements = []
        
        if not ref_placements or not group_macros:
            return placements
        
        # Get bounding box centers and dimensions
        ref_cx = (ref_bbox.get("llx", 0) + ref_bbox.get("urx", 0)) / 2
        ref_cy = (ref_bbox.get("lly", 0) + ref_bbox.get("ury", 0)) / 2
        target_cx = (target_bbox.get("llx", 0) + target_bbox.get("urx", 0)) / 2
        target_cy = (target_bbox.get("lly", 0) + target_bbox.get("ury", 0)) / 2
        
        ref_macro_names = [p["macro_name"] for p in ref_placements]
        target_macro_names = [m["name"] for m in group_macros]
        
        # Use LLM to understand the mapping between reference and target macros
        macro_mapping = self._get_macro_mapping_with_llm(
            ref_macro_names, target_macro_names, ref_placements[0]["group_id"], group_id
        )
        
        # Transform each placement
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
                new_orient = self.config.get_transform("mirror_y", ref_p["orientation"])
            elif transform == "mirror_x":
                new_rel_x = rel_x
                new_rel_y = -rel_y - ref_p["height"]
                new_orient = self.config.get_transform("mirror_x", ref_p["orientation"])
            elif transform == "rotate_180":
                new_rel_x = -rel_x - ref_p["width"]
                new_rel_y = -rel_y - ref_p["height"]
                new_orient = self.config.get_transform("rotate_180", ref_p["orientation"])
            else:  # copy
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
                "width": ref_p["width"],
                "height": ref_p["height"],
                "orientation": new_orient,
                "group_id": group_id,
                "derived_from": ref_p["group_id"],
                "transform": transform
            })
        
        return placements
    
    def _generate_placement_doc(
        self,
        iteration: int,
        placements: List[Dict],
        groups: List[Dict]
    ) -> None:
        """Generate macro placement documentation."""
        
        # Group placements by group
        by_group = defaultdict(list)
        for p in placements:
            by_group[p["group_id"]].append(p)
        
        content = f"""# Iteration {iteration}: Macro Placement

## Overview
- **Total Macros Placed**: {len(placements)}
- **Groups**: {len(by_group)}

## Placement Strategy

1. **Reference + Transform**: Place macros in reference groups first, then transform to similar groups
2. **Back-to-back stacking**: R0 + MY pairs with zero gap between pair members
3. **Vertical stacking**: Same-width macros stacked with zero gap
4. **Channel spacing**: {self.config.constraints.channel_width}μm between different stacks

## Placement by Group

"""
        for group_id, group_placements in sorted(by_group.items()):
            content += f"### {group_id}\n"
            content += f"- Macros: {len(group_placements)}\n\n"
            content += "| Macro | LLX | LLY | Orient | Derived From |\n"
            content += "|-------|-----|-----|--------|-------------|\n"
            
            for p in group_placements[:10]:  # Limit to first 10
                derived = p.get("derived_from", "-")
                name = p["macro_name"].split("/")[-1][:30]
                content += f"| {name} | {p['llx']:.1f} | {p['lly']:.1f} | {p['orientation']} | {derived} |\n"
            
            if len(group_placements) > 10:
                content += f"| ... | | | | ({len(group_placements) - 10} more) |\n"
            content += "\n"
        
        content += """
## Orientation Transformations

| Transform | R0 → | MY → | MX → | R180 → |
|-----------|------|------|------|--------|
| Mirror Y  | MY   | R0   | R180 | MX     |
| Mirror X  | MX   | R180 | R0   | MY     |
| Rotate 180| R180 | MX   | MY   | R0     |
"""
        
        self.save_reasoning(f"{iteration:02d}_macro_placement.md", content)
