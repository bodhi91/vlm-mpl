"""
Validator Agent for the Multi-Agent Macro Placement Framework.

Validates placement against all constraints.
"""

from typing import Dict, Any, List, Tuple, Optional
import logging
from collections import defaultdict

from agents.base_agent import BaseAgent
from core.state_manager import StateManager
from core.claude_interface import ClaudeInterface
from core.config import Config

logger = logging.getLogger(__name__)


class ValidatorAgent(BaseAgent):
    """
    Validates placement against all constraints.
    
    Checks:
    - Macro-macro overlaps
    - Macro-IO overlaps
    - IO keepout distance
    - Core boundary compliance
    - Channel spacing
    - Vertical stacking correctness
    - Back-to-back stacking correctness
    - Pin orientation
    """
    
    def __init__(
        self,
        state_manager: StateManager,
        claude: ClaudeInterface,
        config: Config
    ):
        """Initialize the validator agent."""
        super().__init__(
            name="validator",
            state_manager=state_manager,
            claude=claude,
            config=config
        )
    
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute the validation task.
        
        Args:
            context: Context dictionary (unused)
        
        Returns:
            Validation report with counts and details
        """
        self.log_action("validation_start", "started")
        
        try:
            # Load data
            design_analysis = self.load_design_analysis()
            macro_placements = self.load_macro_placements()
            
            core = design_analysis.get("core_boundary", {})
            placements = macro_placements.get("placements", [])
            io_pins = design_analysis.get("io_pins", [])
            
            # Run all validations
            overlaps = self._check_overlaps(placements)
            out_of_bounds = self._check_bounds(placements, core)
            io_violations = self._check_io_keepout(placements, io_pins)
            channel_violations = self._check_channels(placements)
            stacking_violations = self._check_stacking(placements)
            orientation_violations = self._check_orientations(placements)
            
            # Compile report
            report = {
                "success": True,
                "overlap_count": len(overlaps),
                "overlaps": overlaps,
                "out_of_bounds_count": len(out_of_bounds),
                "out_of_bounds": out_of_bounds,
                "io_violation_count": len(io_violations),
                "io_violations": io_violations,
                "channel_violation_count": len(channel_violations),
                "channel_violations": channel_violations,
                "stacking_violation_count": len(stacking_violations),
                "stacking_violations": stacking_violations,
                "orientation_violation_count": len(orientation_violations),
                "orientation_violations": orientation_violations,
                "total_violations": (
                    len(overlaps) + len(out_of_bounds) + len(io_violations) +
                    len(channel_violations) + len(stacking_violations) +
                    len(orientation_violations)
                )
            }
            
            # Generate summary markdown
            self._generate_validation_summary(report)
            
            self.log_action("validation_complete", "success", {
                "total_violations": report["total_violations"]
            })
            
            return report
            
        except Exception as e:
            logger.error(f"Validation failed: {e}")
            self.log_action("validation_complete", "failed", {"error": str(e)})
            return {"success": False, "error": str(e)}
    
    def _check_overlaps(self, placements: List[Dict]) -> List[Dict]:
        """Check for macro-macro overlaps."""
        overlaps = []
        
        for i, p1 in enumerate(placements):
            for p2 in placements[i+1:]:
                if self._boxes_overlap(p1, p2):
                    overlaps.append({
                        "macro1": p1["macro_name"],
                        "macro2": p2["macro_name"],
                        "severity": "critical"
                    })
        
        logger.info(f"Found {len(overlaps)} overlaps")
        return overlaps
    
    def _boxes_overlap(self, p1: Dict, p2: Dict) -> bool:
        """Check if two boxes overlap."""
        # Get bounding boxes
        x1_min, y1_min = p1["llx"], p1["lly"]
        x1_max = p1["llx"] + p1["width"]
        y1_max = p1["lly"] + p1["height"]
        
        x2_min, y2_min = p2["llx"], p2["lly"]
        x2_max = p2["llx"] + p2["width"]
        y2_max = p2["lly"] + p2["height"]
        
        # Check for non-overlap conditions
        if x1_max <= x2_min or x2_max <= x1_min:
            return False
        if y1_max <= y2_min or y2_max <= y1_min:
            return False
        
        return True
    
    def _check_bounds(self, placements: List[Dict], core: Dict) -> List[Dict]:
        """Check if all macros are within core boundary."""
        violations = []
        
        core_llx = core.get("llx", 0)
        core_lly = core.get("lly", 0)
        core_urx = core.get("urx", 0)
        core_ury = core.get("ury", 0)
        
        for p in placements:
            macro_urx = p["llx"] + p["width"]
            macro_ury = p["lly"] + p["height"]
            
            if (p["llx"] < core_llx or p["lly"] < core_lly or
                macro_urx > core_urx or macro_ury > core_ury):
                violations.append({
                    "macro": p["macro_name"],
                    "issue": "out_of_bounds",
                    "bounds": {
                        "llx": p["llx"],
                        "lly": p["lly"],
                        "urx": macro_urx,
                        "ury": macro_ury
                    },
                    "severity": "critical"
                })
        
        logger.info(f"Found {len(violations)} out-of-bounds violations")
        return violations
    
    def _check_io_keepout(
        self,
        placements: List[Dict],
        io_pins: List[Dict]
    ) -> List[Dict]:
        """Check IO keepout distance."""
        violations = []
        keepout_min = self.config.constraints.io_keepout_min
        
        for p in placements:
            macro_urx = p["llx"] + p["width"]
            macro_ury = p["lly"] + p["height"]
            
            for io in io_pins:
                io_x, io_y = io["x"], io["y"]
                
                # Calculate distance to macro
                dist_x = max(p["llx"] - io_x, 0, io_x - macro_urx)
                dist_y = max(p["lly"] - io_y, 0, io_y - macro_ury)
                distance = (dist_x**2 + dist_y**2) ** 0.5
                
                if distance < keepout_min:
                    violations.append({
                        "macro": p["macro_name"],
                        "io_pin": io["name"],
                        "distance": distance,
                        "required": keepout_min,
                        "severity": "moderate"
                    })
                    break  # One violation per macro is enough
        
        logger.info(f"Found {len(violations)} IO keepout violations")
        return violations
    
    def _check_channels(self, placements: List[Dict]) -> List[Dict]:
        """Check channel spacing between macro stacks."""
        violations = []
        channel_width = self.config.constraints.channel_width
        
        # Group by approximate row (y-coordinate)
        rows = defaultdict(list)
        for p in placements:
            row_key = round(p["lly"] / 50) * 50  # Group by 50μm bands
            rows[row_key].append(p)
        
        # Check horizontal gaps within rows
        for row_key, row_macros in rows.items():
            sorted_macros = sorted(row_macros, key=lambda x: x["llx"])
            
            for i in range(len(sorted_macros) - 1):
                m1 = sorted_macros[i]
                m2 = sorted_macros[i + 1]
                
                gap = m2["llx"] - (m1["llx"] + m1["width"])
                
                # Skip back-to-back pairs (gap should be ~0)
                if abs(gap) < 1:
                    continue
                
                # Check if gap is sufficient
                if 0 < gap < channel_width - 1:  # Allow 1μm tolerance
                    violations.append({
                        "macro1": m1["macro_name"],
                        "macro2": m2["macro_name"],
                        "gap": gap,
                        "required": channel_width,
                        "severity": "moderate"
                    })
        
        logger.info(f"Found {len(violations)} channel violations")
        return violations
    
    def _check_stacking(self, placements: List[Dict]) -> List[Dict]:
        """Check vertical stacking correctness."""
        violations = []
        
        # Group by group_id
        by_group = defaultdict(list)
        for p in placements:
            by_group[p.get("group_id", "unknown")].append(p)
        
        for group_id, group_macros in by_group.items():
            # Group by width for vertical stacking check
            by_width = defaultdict(list)
            for m in group_macros:
                width_key = round(m["width"], 1)
                by_width[width_key].append(m)
            
            for width, width_macros in by_width.items():
                if len(width_macros) < 2:
                    continue
                
                # Sort by y-coordinate
                sorted_macros = sorted(width_macros, key=lambda x: x["lly"])
                
                for i in range(len(sorted_macros) - 1):
                    m1 = sorted_macros[i]
                    m2 = sorted_macros[i + 1]
                    
                    # Check vertical gap
                    gap = m2["lly"] - (m1["lly"] + m1["height"])
                    
                    # Same-width macros should have zero gap
                    if abs(gap) > 1:  # Allow 1μm tolerance
                        violations.append({
                            "macro1": m1["macro_name"],
                            "macro2": m2["macro_name"],
                            "gap": gap,
                            "expected": 0,
                            "issue": "same_width_not_stacked",
                            "severity": "minor"
                        })
        
        logger.info(f"Found {len(violations)} stacking violations")
        return violations
    
    def _check_orientations(self, placements: List[Dict]) -> List[Dict]:
        """Check orientation correctness for back-to-back pairs."""
        violations = []
        
        # Group by approximate position to find pairs
        position_map = defaultdict(list)
        for p in placements:
            key = (round(p["lly"] / 10), round(p["llx"] / 200))
            position_map[key].append(p)
        
        for key, macros in position_map.items():
            if len(macros) < 2:
                continue
            
            # Sort by x
            sorted_macros = sorted(macros, key=lambda x: x["llx"])
            
            for i in range(len(sorted_macros) - 1):
                m1 = sorted_macros[i]
                m2 = sorted_macros[i + 1]
                
                gap = m2["llx"] - (m1["llx"] + m1["width"])
                
                # Check if this is a back-to-back pair (gap ~0)
                if abs(gap) < 1:
                    o1 = m1["orientation"]
                    o2 = m2["orientation"]
                    
                    # Valid B2B pairs: R0-MY, MX-R180
                    if not self.config.is_back_to_back_pair(o1, o2):
                        violations.append({
                            "macro1": m1["macro_name"],
                            "macro2": m2["macro_name"],
                            "orient1": o1,
                            "orient2": o2,
                            "issue": "invalid_b2b_pair",
                            "severity": "moderate"
                        })
        
        logger.info(f"Found {len(violations)} orientation violations")
        return violations
    
    def _generate_validation_summary(self, report: Dict) -> None:
        """Generate validation summary markdown."""
        iteration = self.state_manager.get_macro_iteration()
        
        content = f"""# Validation Report - Iteration {iteration}

## Summary

| Check | Violations | Severity |
|-------|------------|----------|
| Overlaps | {report['overlap_count']} | Critical |
| Out of Bounds | {report['out_of_bounds_count']} | Critical |
| IO Keepout | {report['io_violation_count']} | Moderate |
| Channel Spacing | {report['channel_violation_count']} | Moderate |
| Stacking | {report['stacking_violation_count']} | Minor |
| Orientation | {report['orientation_violation_count']} | Moderate |
| **Total** | **{report['total_violations']}** | |

## Details

"""
        if report['overlaps']:
            content += "### Overlaps\n"
            for v in report['overlaps'][:5]:
                content += f"- {v['macro1']} ↔ {v['macro2']}\n"
            if len(report['overlaps']) > 5:
                content += f"- ... and {len(report['overlaps']) - 5} more\n"
            content += "\n"
        
        if report['out_of_bounds']:
            content += "### Out of Bounds\n"
            for v in report['out_of_bounds'][:5]:
                content += f"- {v['macro']}\n"
            content += "\n"
        
        if report['channel_violations']:
            content += "### Channel Violations\n"
            for v in report['channel_violations'][:5]:
                content += f"- {v['macro1']} ↔ {v['macro2']}: gap={v['gap']:.1f}μm (need {v['required']}μm)\n"
            content += "\n"
        
        content += f"""
## Validation Status

{'✓ All validations passed!' if report['total_violations'] == 0 else '✗ Violations found - iteration needed'}
"""
        
        self.save_reasoning("validation_summary.md", content)
