"""
Critic Agent for the Multi-Agent Macro Placement Framework.

Reviews placements visually and suggests improvements.
"""

from typing import Dict, Any, List, Optional
from pathlib import Path
import logging

from agents.base_agent import BaseAgent
from core.state_manager import StateManager
from core.claude_interface import ClaudeInterface
from core.config import Config

logger = logging.getLogger(__name__)


class CriticAgent(BaseAgent):
    """
    Reviews placements visually and suggests improvements.
    
    Handles:
    - Visual analysis of placement images
    - Self-assessment question answering
    - Issue identification
    - Improvement suggestions
    - Decision making (acceptable/needs_iteration/needs_group_fix)
    """
    
    # Self-assessment questions
    GROUP_QUESTIONS = [
        "Does this group placement look like it was done by an expert floorplanning engineer?",
        "Are all groups placed within the core boundary?",
        "Is enough area allocated for each group?",
        "Is group connectivity considered (highly connected groups close together)?",
        "Are groups connected to IOs placed near the IO regions?",
    ]
    
    # Group refinement questions (asked after placement issues)
    GROUP_REFINEMENT_QUESTIONS = [
        "Should any groups be MERGED? (e.g., small groups that are closely connected and adjacent)",
        "Should any groups be SPLIT? (e.g., groups too large to fit in available space)",
        "Should groups be REBALANCED? (e.g., similar groups with unequal sizes)",
    ]
    
    MACRO_QUESTIONS = [
        "Does this macro placement look like it was done by an expert floorplanning engineer?",
        "Are all macros placed within the core boundary?",
        "Is there any overlap between macros?",
        "Is macro stacking done correctly to increase core area utilization?",
        "Are macros connected to IOs placed near the IO regions?",
        "Do macro pins face routing channels (not boundaries or other macros)?",
        "Is back-to-back stacking (R0+MY pairs) used correctly?",
        "Are there any small unusable areas (islands) created?",
    ]
    
    def __init__(
        self,
        state_manager: StateManager,
        claude: ClaudeInterface,
        config: Config
    ):
        """Initialize the critic agent."""
        super().__init__(
            name="critic",
            state_manager=state_manager,
            claude=claude,
            config=config,
            prompt_file="critic_prompt.md"
        )
    
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute the critic review task.
        
        Args:
            context: Contains 'type' (group/macro), 'iteration', 'max_iterations'
        
        Returns:
            Result with decision and issues
        """
        review_type = context.get("type", "macro")
        iteration = context.get("iteration", 1)
        max_iterations = context.get("max_iterations", 10)
        
        self.log_action(f"review_{review_type}_start", "started", {"iteration": iteration})
        
        try:
            # Get visualization path
            viz_path = self.state_manager.get_visualization_path(review_type, iteration)
            
            # Get validation report if available
            validation = self.state_manager.load_json("validation_report.json")
            
            # Perform review
            if viz_path.exists():
                result = self._review_with_vision(
                    review_type=review_type,
                    viz_path=viz_path,
                    validation=validation,
                    iteration=iteration,
                    max_iterations=max_iterations
                )
            else:
                # Fallback to data-based review
                result = self._review_from_data(
                    review_type=review_type,
                    validation=validation,
                    iteration=iteration,
                    max_iterations=max_iterations
                )
            
            # Generate suggestion document
            self._generate_suggestion_doc(
                review_type=review_type,
                iteration=iteration,
                result=result
            )
            
            self.log_action(f"review_{review_type}_complete", "success", {
                "decision": result["decision"],
                "issues": len(result.get("issues", []))
            })
            
            return result
            
        except Exception as e:
            logger.error(f"Review failed: {e}")
            self.log_action(f"review_{review_type}_complete", "failed", {"error": str(e)})
            # Default to acceptable to avoid infinite loops
            return {"decision": "acceptable", "issues": [], "error": str(e)}
    
    def _review_with_vision(
        self,
        review_type: str,
        viz_path: Path,
        validation: Dict,
        iteration: int,
        max_iterations: int
    ) -> Dict[str, Any]:
        """Review placement using Claude's vision capability."""
        
        questions = self.GROUP_QUESTIONS if review_type == "group" else self.MACRO_QUESTIONS
        
        # Build prompt
        prompt = f"""You are the Critic Agent reviewing a {review_type} placement visualization.

## Self-Assessment Questions

Answer each question with YES or NO, followed by a brief explanation:

"""
        for i, q in enumerate(questions, 1):
            prompt += f"{i}. {q}\n"
        
        # Add validation context
        if review_type == "group":
            # Check group overlaps directly
            group_placements = self.state_manager.load_json("group_placements.json")
            if group_placements:
                placements = group_placements.get("placements", [])
                overlap_count = self._count_group_overlaps(placements)
                prompt += f"""

## CRITICAL: Group Overlap Status

- **Group Overlaps: {overlap_count}**
"""
                if overlap_count > 0:
                    overlap_details = self._get_overlapping_groups(placements, limit=8)
                    prompt += "- **THIS IS A CRITICAL ISSUE THAT MUST BE FIXED!**\n"
                    prompt += "- Overlapping groups:\n"
                    for detail in overlap_details:
                        prompt += f"  - {detail}\n"
                    if overlap_count > 8:
                        prompt += f"  - ... and {overlap_count - 8} more overlaps\n"
                    prompt += "\n**Your response MUST address how to fix these overlaps.**\n"
                else:
                    prompt += "- ✅ No overlaps detected (good)\n"
                    # Calculate and show quality score for improvement suggestions
                    quality_score, quality_breakdown = self._calculate_quality_score()
                    if quality_score is not None:
                        prompt += f"""
## Quality Assessment (no overlaps - focus on improvement)

Current Quality Score: **{quality_score:.1f}/100**

| Metric | Score |
|--------|-------|
"""
                        for metric, score in quality_breakdown.items():
                            emoji = "✅" if score >= 80 else "⚠️" if score >= 50 else "❌"
                            prompt += f"| {metric.title()} | {emoji} {score:.0f} |\n"
                        
                        if quality_score >= 80:
                            prompt += """
**Quality is GOOD.** Mark as "acceptable" unless you see critical visual issues.
"""
                        else:
                            # Find worst metrics
                            worst_metrics = sorted(quality_breakdown.items(), key=lambda x: x[1])[:2]
                            prompt += f"""
**Quality needs improvement.** Focus on:
"""
                            for metric, score in worst_metrics:
                                if metric == "symmetry":
                                    prompt += "- SYMMETRY: Ensure similar groups (e.g., all dcache_data) are placed symmetrically\n"
                                elif metric == "compactness":
                                    prompt += "- COMPACTNESS: Pack groups more tightly, reduce dead space\n"
                                elif metric == "alignment":
                                    prompt += "- ALIGNMENT: Align group edges with each other where possible\n"
                                elif metric == "whitespace":
                                    prompt += "- WHITESPACE: Distribute unused space evenly across quadrants\n"
                                elif metric == "tile_clustering":
                                    prompt += "- TILE CLUSTERING: Keep groups in their designated tile quadrants\n"
                            
                            prompt += "\nMark 'needs_iteration' ONLY if you can suggest SPECIFIC improvements that won't introduce overlaps.\n"
        elif validation and review_type == "macro":
            prompt += f"""

## Validation Results

- Overlaps: {validation.get('overlap_count', 0)}
- Out of bounds: {validation.get('out_of_bounds_count', 0)}
- IO violations: {validation.get('io_violation_count', 0)}
- Channel violations: {validation.get('channel_violation_count', 0)}
"""
        
        # Add previous issues history so critic knows what's been tried
        phase = "placing_macros" if review_type == "macro" else "grouping"
        history = self.state_manager.get_issue_history(phase=phase, limit=3)
        if history:
            prompt += "\n## Previous Iterations (what's already been tried)\n\n"
            for h in history:
                prompt += f"**Iteration {h['iteration']}**: {', '.join(h['issues'][:3])}\n"
            prompt += "\nIf the same issues keep appearing, consider marking 'acceptable' - the issue may not be fixable at this stage.\n"
        
        # Add group refinement questions after 2+ iterations of group placement
        if review_type == "group" and iteration >= 2:
            prompt += f"""

## Group Refinement Questions (iteration {iteration} - consider restructuring)

If placement is difficult, the grouping itself may need refinement:

"""
            for i, q in enumerate(self.GROUP_REFINEMENT_QUESTIONS, len(questions) + 1):
                prompt += f"{i}. {q}\n"
            
            prompt += """
If you answer YES to any refinement question, explain which specific groups and why.
For MERGE: list group pairs like "merge icache_tag + nbdcache_tag (both small, adjacent)"
For SPLIT: list groups like "split nbdcache_data into top/bottom (too large to fit)"
"""

        prompt += f"""

## Context

- Current iteration: {iteration}
- Maximum iterations: {max_iterations}

## Your Task

1. Answer each self-assessment question based on the visualization
2. For any "NO" answer, provide a SPECIFIC, ACTIONABLE fix. Example:
   - BAD: "Pins don't face routing channels"
   - GOOD: "Move macro X 50um left so its pins face the channel between groups A and B"
3. Only mark "needs_iteration" if there are FIXABLE issues with SPECIFIC fixes
4. Mark "acceptable" if:
   - All critical issues (overlaps, out-of-bounds) are resolved
   - Remaining issues are minor or would require major restructuring
5. Decision options:
   - "acceptable" - Proceed (no critical issues, or issues can't be easily fixed)
   - "needs_iteration" - There are SPECIFIC, ACTIONABLE fixes to apply
   - "needs_regrouping" - (for group review) Groups need to be merged/split/rebalanced
   - "needs_group_fix" - (for macro review only) Need to go back to group placement

Output your decision as the last line in the format: DECISION: <decision>
"""
        
        try:
            response = self.invoke_with_image(
                prompt=prompt,
                image_path=str(viz_path)
            )
            
            return self._parse_review_response(response, validation, review_type)
            
        except Exception as e:
            logger.warning(f"Vision review failed: {e}, falling back to data review")
            return self._review_from_data(review_type, validation, iteration, max_iterations)
    
    def _review_from_data(
        self,
        review_type: str,
        validation: Dict,
        iteration: int,
        max_iterations: int
    ) -> Dict[str, Any]:
        """Review placement based on validation data only."""
        
        issues = []
        decision = "acceptable"
        
        if review_type == "group":
            # Check group placements for overlaps
            group_placements = self.state_manager.load_json("group_placements.json")
            if group_placements:
                placements = group_placements.get("placements", [])
                overlap_count = self._count_group_overlaps(placements)
                if overlap_count > 0:
                    issues.append(f"Group overlaps detected: {overlap_count} - critical issue")
                    decision = "needs_iteration"
        
        elif review_type == "macro" and validation:
            # Check for critical issues
            if validation.get("overlap_count", 0) > 0:
                issues.append("Macro overlaps detected - critical issue")
                decision = "needs_iteration"
            
            if validation.get("out_of_bounds_count", 0) > 0:
                issues.append("Macros out of bounds - critical issue")
                decision = "needs_iteration"
            
            if validation.get("channel_violation_count", 0) > 0:
                issues.append("Channel spacing violations")
                if decision == "acceptable":
                    decision = "needs_iteration"
            
            if validation.get("io_violation_count", 0) > 0:
                issues.append("IO keepout violations")
        
        # Force acceptance if at max iterations
        if iteration >= max_iterations:
            logger.warning(f"At max iterations ({max_iterations}), forcing acceptance")
            decision = "acceptable"
        
        return {
            "decision": decision,
            "issues": issues,
            "observations": ["Data-based review (no vision analysis)"],
            "suggestions": []
        }
    
    def _count_group_overlaps(self, placements: list) -> int:
        """Count overlapping group bounding boxes (ignoring edge-touching)."""
        OVERLAP_EPSILON = 1.0  # Minimum overlap to count as real overlap
        overlaps = 0
        for i, p1 in enumerate(placements):
            for p2 in placements[i+1:]:
                # Calculate actual overlap dimensions
                ox = min(p1['urx'], p2['urx']) - max(p1['llx'], p2['llx'])
                oy = min(p1['ury'], p2['ury']) - max(p1['lly'], p2['lly'])
                # Only count if both dimensions have real overlap (not just edge-touching)
                if ox > OVERLAP_EPSILON and oy > OVERLAP_EPSILON:
                    overlaps += 1
        return overlaps
    
    def _get_overlapping_groups(self, placements: list, limit: int = 10) -> List[str]:
        """Get list of overlapping group pairs with actionable info (ignoring edge-touching)."""
        OVERLAP_EPSILON = 1.0
        overlapping_pairs = []
        for i, p1 in enumerate(placements):
            for p2 in placements[i+1:]:
                # Calculate overlap region
                ox = min(p1['urx'], p2['urx']) - max(p1['llx'], p2['llx'])
                oy = min(p1['ury'], p2['ury']) - max(p1['lly'], p2['lly'])
                # Only count if both dimensions have real overlap
                if ox > OVERLAP_EPSILON and oy > OVERLAP_EPSILON:
                    overlapping_pairs.append(
                        f"{p1['id']} overlaps {p2['id']} by {ox:.0f}x{oy:.0f}um"
                    )
                    if len(overlapping_pairs) >= limit:
                        return overlapping_pairs
        return overlapping_pairs
    
    def _parse_review_response(
        self,
        response: str,
        validation: Dict,
        review_type: str = "macro"
    ) -> Dict[str, Any]:
        """Parse Claude's review response to extract structured feedback."""
        
        # Extract decision
        decision = "acceptable"
        if "DECISION:" in response:
            decision_line = [l for l in response.split("\n") if "DECISION:" in l]
            if decision_line:
                decision_text = decision_line[-1].split("DECISION:")[-1].strip().lower()
                if "needs_regrouping" in decision_text:
                    decision = "needs_regrouping"
                elif "needs_iteration" in decision_text:
                    decision = "needs_iteration"
                elif "needs_group_fix" in decision_text:
                    decision = "needs_group_fix"
                else:
                    decision = "acceptable"
        
        # Extract merge/split suggestions
        merge_suggestions = []
        split_suggestions = []
        import re
        
        for line in response.split("\n"):
            line_lower = line.lower()
            
            # Look for merge suggestions
            if "merge" in line_lower and any(c in line_lower for c in ["+", "and", "with"]):
                # Extract group names from patterns like "merge A + B" or "merge A and B"
                merge_match = re.search(r'merge\s+(\w+)\s*(?:\+|and|with)\s*(\w+)', line_lower)
                if merge_match:
                    merge_suggestions.append({
                        "group1": merge_match.group(1),
                        "group2": merge_match.group(2),
                        "reason": line.strip()
                    })
            
            # Look for split suggestions
            if "split" in line_lower:
                split_match = re.search(r'split\s+(\w+)', line_lower)
                if split_match:
                    split_suggestions.append({
                        "group": split_match.group(1),
                        "reason": line.strip()
                    })
        
        # If merge/split suggestions found, may need to change decision
        if (merge_suggestions or split_suggestions) and decision == "needs_iteration":
            decision = "needs_regrouping"
        
        # Layer 2: Detect impossibility keywords - LLM saying groups can't fit
        impossibility_keywords = [
            "impossible", "cannot fit", "exceeds core", "exceeds the core",
            "too large to fit", "area exceeds", "cannot be placed without overlap",
            "physically impossible", "not enough space", "insufficient area"
        ]
        
        response_lower = response.lower()
        for keyword in impossibility_keywords:
            if keyword in response_lower and review_type == "group":
                logger.warning(f"Detected impossibility keyword: '{keyword}'")
                decision = "needs_regrouping"
                # Generate merge suggestions if none provided
                if not merge_suggestions:
                    merge_suggestions = self._suggest_merges_from_similar_groups()
                break
        
        # Extract YES/NO answers with explanations as observations
        observations = []
        suggestions = []
        import re
        
        lines = response.split("\n")
        for i, line in enumerate(lines):
            line_stripped = line.strip()
            
            # Look for numbered questions with YES/NO answers
            # Pattern: "1. Question? YES/NO - explanation" or "**1. YES** - explanation"
            yes_match = re.search(r'(\d+)\.\s*.*?\*?\*?(YES)\*?\*?\s*[-:.]?\s*(.+)?', line, re.IGNORECASE)
            no_match = re.search(r'(\d+)\.\s*.*?\*?\*?(NO)\*?\*?\s*[-:.]?\s*(.+)?', line, re.IGNORECASE)
            
            if yes_match:
                q_num = yes_match.group(1)
                explanation = yes_match.group(3) or ""
                observations.append(f"Q{q_num}: YES - {explanation.strip()}" if explanation else f"Q{q_num}: YES")
            elif no_match:
                q_num = no_match.group(1)
                explanation = no_match.group(3) or ""
                obs = f"Q{q_num}: NO - {explanation.strip()}" if explanation else f"Q{q_num}: NO"
                observations.append(obs)
                # NO answers indicate issues - look for the suggestion in next lines
                if explanation:
                    suggestions.append(explanation.strip())
            
            # Also look for explicit fix/suggestion lines
            if line_stripped.lower().startswith(("fix:", "suggestion:", "action:", "move", "shift", "adjust")):
                suggestions.append(line_stripped)
            elif "should" in line_stripped.lower() and any(w in line_stripped.lower() for w in ["move", "shift", "adjust", "increase", "decrease", "change"]):
                suggestions.append(line_stripped)
        
        # Override decision if critical validation issues (for macro review)
        if validation and review_type == "macro":
            if validation.get("overlap_count", 0) > 0:
                decision = "needs_iteration"
            if validation.get("out_of_bounds_count", 0) > 0:
                decision = "needs_iteration"
        
        # Override decision if group overlaps (for group review)
        group_overlap_count = 0
        if review_type == "group":
            group_placements = self.state_manager.load_json("group_placements.json")
            if group_placements:
                placements = group_placements.get("placements", [])
                group_overlap_count = self._count_group_overlaps(placements)
                if group_overlap_count > 0:
                    decision = "needs_iteration"
        
        # Extract issues - prioritize critical issues (overlaps, bounds, stacking)
        issues = []
        critical_issues = []
        minor_issues = []
        
        critical_keywords = ["overlap", "bound", "outside", "collision", "stacking", "stack"]
        
        for line in lines:
            line_lower = line.lower()
            line_stripped = line.strip()
            
            # Skip empty lines and markdown headers
            if not line_stripped or line_stripped.startswith('#'):
                continue
            
            # Check for NO answers or issue lines
            is_issue = False
            
            # Look for "NO" as a word (not substring like "enough", "know", "note")
            # Pattern: NO at start, or after space/punctuation, followed by space/punctuation/end
            has_no_answer = bool(re.search(r'(?:^|\s|[*_])NO(?:\s|[*_.:,]|$)', line, re.IGNORECASE))
            
            if has_no_answer and ("?" in line or ":" in line):
                is_issue = True
            elif line_stripped.startswith("- ") and any(w in line_lower for w in ["issue", "problem", "violation", "fix"]):
                is_issue = True
                line_stripped = line_stripped[2:]  # Remove "- " prefix
            
            if is_issue:
                # Categorize as critical or minor
                if any(kw in line_lower for kw in critical_keywords):
                    critical_issues.append(line_stripped)
                else:
                    minor_issues.append(line_stripped)
        
        # Critical issues first, then minor (limit each)
        issues = critical_issues[:5] + minor_issues[:5]
        
        # Only iterate if there are CRITICAL issues - minor issues should not block progress
        has_critical_validation_issue = False
        
        if validation:
            has_critical_validation_issue = (
                validation.get("overlap_count", 0) > 0 or
                validation.get("out_of_bounds_count", 0) > 0
            )
        
        # For group review, check group overlaps directly
        if review_type == "group" and group_overlap_count > 0:
            has_critical_validation_issue = True
            critical_issues.insert(0, f"CRITICAL: {group_overlap_count} group overlaps must be resolved")
        
        # Calculate quality score BEFORE making decision (for group review without overlaps)
        quality_score = None
        quality_breakdown = {}
        quality_threshold = 75.0  # Minimum acceptable quality score
        
        if not has_critical_validation_issue and review_type == "group":
            quality_score, quality_breakdown = self._calculate_quality_score()
        
        # Decision logic with quality consideration
        if has_critical_validation_issue:
            decision = "needs_iteration"
        elif review_type == "group" and quality_score is not None and quality_score < quality_threshold:
            # No overlaps but quality is too low - iterate to improve
            decision = "needs_iteration"
            # Find worst metrics to add as issues
            if quality_breakdown:
                worst_metrics = sorted(quality_breakdown.items(), key=lambda x: x[1])[:2]
                for metric, score in worst_metrics:
                    if score < 50:
                        critical_issues.append(f"Quality issue: {metric} score is {score:.0f}/100 (needs improvement)")
            logger.info(f"Quality score {quality_score:.1f} < {quality_threshold} threshold - iterating to improve")
        elif not critical_issues and decision == "needs_iteration":
            # LLM said needs_iteration but only for minor issues and quality is acceptable
            decision = "acceptable"
            logger.info("Overriding decision to 'acceptable' - only minor issues remain and quality is acceptable")
        
        # Default observations if none extracted
        if not observations:
            observations = ["Vision-based review completed - see raw response for details"]
        
        # For issues passed to next iteration, limit to 3 most critical
        # Too many issues confuses the LLM and causes oscillation
        top_issues = critical_issues[:2] + minor_issues[:1] if critical_issues else issues[:3]
        
        return {
            "decision": decision,
            "issues": top_issues,  # Limit to 3 most critical issues
            "critical_issues": critical_issues,
            "minor_issues": minor_issues,
            "observations": observations,
            "suggestions": suggestions[:3],  # Limit to 3 actionable suggestions  
            "quality_score": quality_score,
            "quality_breakdown": quality_breakdown,
            "merge_suggestions": merge_suggestions,  # Groups to merge
            "split_suggestions": split_suggestions,  # Groups to split
            "raw_response": response[:2000]  # Store truncated response for debugging
        }
    
    def _suggest_merges_from_similar_groups(self) -> List[Dict]:
        """Generate merge suggestions from similar groups when area exceeds core."""
        similar_data = self.state_manager.load_json("similar_groups.json") or {}
        suggestions = []
        
        for group_set in similar_data.get("similar_group_sets", []):
            groups = group_set.get("groups", [])
            if len(groups) >= 2:
                suggestions.append({
                    "group1": groups[0],
                    "group2": groups[1],
                    "reason": f"Similar groups ({group_set.get('macro_count', '?')} macros each) - merge to reduce area"
                })
        
        return suggestions
    
    def _calculate_quality_score(self) -> tuple:
        """
        Calculate a quality score for the current group placement.
        
        Returns:
            Tuple of (overall_score, breakdown_dict) where overall_score is 0-100
            and breakdown_dict contains individual metric scores.
        """
        group_placements = self.state_manager.load_json("group_placements.json")
        if not group_placements:
            return None, {}
        
        placements = group_placements.get("placements", [])
        if not placements:
            return None, {}
        
        design_analysis = self.state_manager.load_json("design_analysis.json") or {}
        core = design_analysis.get("core_boundary", {})
        core_width = core.get("urx", 3000) - core.get("llx", 0)
        core_height = core.get("ury", 3000) - core.get("lly", 0)
        core_area = core_width * core_height
        
        # 1. Symmetry Score (0-100): How symmetric are similar groups?
        symmetry_score = self._calc_symmetry_score(placements, core_width, core_height)
        
        # 2. Compactness Score (0-100): How tightly packed are the groups?
        compactness_score = self._calc_compactness_score(placements, core_area)
        
        # 3. Alignment Score (0-100): Are group edges aligned?
        alignment_score = self._calc_alignment_score(placements)
        
        # 4. Whitespace Distribution (0-100): Is whitespace evenly distributed?
        whitespace_score = self._calc_whitespace_score(placements, core_width, core_height)
        
        # 5. Tile Clustering (0-100): Are groups in their correct tile quadrants?
        tile_clustering_score = self._calc_tile_clustering_score(placements, core_width, core_height)
        
        # Weighted average
        weights = {
            "symmetry": 0.25,
            "compactness": 0.20,
            "alignment": 0.15,
            "whitespace": 0.15,
            "tile_clustering": 0.25
        }
        
        breakdown = {
            "symmetry": symmetry_score,
            "compactness": compactness_score,
            "alignment": alignment_score,
            "whitespace": whitespace_score,
            "tile_clustering": tile_clustering_score
        }
        
        overall = sum(breakdown[k] * weights[k] for k in weights)
        
        logger.info(f"Quality score: {overall:.1f}/100 - Sym:{symmetry_score:.0f} Comp:{compactness_score:.0f} "
                    f"Align:{alignment_score:.0f} WS:{whitespace_score:.0f} Tile:{tile_clustering_score:.0f}")
        
        return overall, breakdown
    
    def _calc_symmetry_score(self, placements: list, core_width: float, core_height: float) -> float:
        """Calculate how symmetric similar groups are placed."""
        # Group placements by component type (without tile prefix)
        import re
        component_groups = {}
        for p in placements:
            match = re.match(r'y_\d+__x_\d+_(.+)', p['id'])
            if match:
                comp = match.group(1)
                if comp not in component_groups:
                    component_groups[comp] = []
                component_groups[comp].append(p)
        
        if not component_groups:
            return 50.0  # Neutral score
        
        # Check symmetry for each component type
        symmetry_errors = []
        center_x, center_y = core_width / 2, core_height / 2
        
        for comp, groups in component_groups.items():
            if len(groups) < 2:
                continue
            
            # Calculate centroids
            centroids = []
            for g in groups:
                cx = (g['llx'] + g['urx']) / 2
                cy = (g['lly'] + g['ury']) / 2
                centroids.append((cx, cy, g['id']))
            
            # Check if centroids are symmetric about center
            for i, (cx1, cy1, id1) in enumerate(centroids):
                for cx2, cy2, id2 in centroids[i+1:]:
                    # Check if they're mirror pairs (about x or y axis)
                    dx1, dy1 = cx1 - center_x, cy1 - center_y
                    dx2, dy2 = cx2 - center_x, cy2 - center_y
                    
                    # X-mirror: same Y, opposite X
                    x_mirror_error = abs(dx1 + dx2) + abs(dy1 - dy2)
                    # Y-mirror: same X, opposite Y
                    y_mirror_error = abs(dx1 - dx2) + abs(dy1 + dy2)
                    # Point symmetry: opposite both
                    point_error = abs(dx1 + dx2) + abs(dy1 + dy2)
                    
                    min_error = min(x_mirror_error, y_mirror_error, point_error)
                    symmetry_errors.append(min_error)
        
        if not symmetry_errors:
            return 100.0
        
        avg_error = sum(symmetry_errors) / len(symmetry_errors)
        # Normalize: 0 error = 100, 500+ error = 0
        score = max(0, 100 - (avg_error / 5))
        return score
    
    def _calc_compactness_score(self, placements: list, core_area: float) -> float:
        """Calculate how tightly packed the groups are."""
        if not placements:
            return 0.0
        
        # Total group area
        total_group_area = sum((p['urx'] - p['llx']) * (p['ury'] - p['lly']) for p in placements)
        
        # Bounding box of all groups
        all_llx = min(p['llx'] for p in placements)
        all_lly = min(p['lly'] for p in placements)
        all_urx = max(p['urx'] for p in placements)
        all_ury = max(p['ury'] for p in placements)
        bbox_area = (all_urx - all_llx) * (all_ury - all_lly)
        
        if bbox_area == 0:
            return 0.0
        
        # Compactness = (total group area) / (bounding box area)
        compactness = total_group_area / bbox_area
        return min(100, compactness * 100)
    
    def _calc_alignment_score(self, placements: list) -> float:
        """Calculate how well group edges are aligned."""
        if len(placements) < 2:
            return 100.0
        
        # Collect all edges
        left_edges = sorted(set(p['llx'] for p in placements))
        right_edges = sorted(set(p['urx'] for p in placements))
        bottom_edges = sorted(set(p['lly'] for p in placements))
        top_edges = sorted(set(p['ury'] for p in placements))
        
        # Count unique edge positions (fewer = more aligned)
        # Ideal: 4-8 unique edge positions for a 4-tile design with 32 groups
        total_unique = len(left_edges) + len(right_edges) + len(bottom_edges) + len(top_edges)
        
        # Normalize: fewer unique edges = better alignment
        # 16 unique = 100 (perfect), 128 unique = 0 (all different)
        ideal_unique = 16
        max_unique = len(placements) * 4
        
        if total_unique <= ideal_unique:
            return 100.0
        
        score = 100 * (1 - (total_unique - ideal_unique) / (max_unique - ideal_unique))
        return max(0, score)
    
    def _calc_whitespace_score(self, placements: list, core_width: float, core_height: float) -> float:
        """Calculate how evenly whitespace is distributed."""
        if not placements:
            return 0.0
        
        # Divide core into quadrants and check whitespace in each
        quadrants = [
            {"llx": 0, "lly": 0, "urx": core_width/2, "ury": core_height/2},  # BL
            {"llx": core_width/2, "lly": 0, "urx": core_width, "ury": core_height/2},  # BR
            {"llx": 0, "lly": core_height/2, "urx": core_width/2, "ury": core_height},  # TL
            {"llx": core_width/2, "lly": core_height/2, "urx": core_width, "ury": core_height}  # TR
        ]
        
        quadrant_areas = []
        for q in quadrants:
            q_area = (q['urx'] - q['llx']) * (q['ury'] - q['lly'])
            used_area = 0
            for p in placements:
                # Intersection with quadrant
                ix_llx = max(p['llx'], q['llx'])
                ix_lly = max(p['lly'], q['lly'])
                ix_urx = min(p['urx'], q['urx'])
                ix_ury = min(p['ury'], q['ury'])
                if ix_urx > ix_llx and ix_ury > ix_lly:
                    used_area += (ix_urx - ix_llx) * (ix_ury - ix_lly)
            utilization = used_area / q_area if q_area > 0 else 0
            quadrant_areas.append(utilization)
        
        # Check variance in utilization across quadrants
        if not quadrant_areas:
            return 50.0
        
        avg_util = sum(quadrant_areas) / len(quadrant_areas)
        variance = sum((u - avg_util) ** 2 for u in quadrant_areas) / len(quadrant_areas)
        
        # Low variance = good (even distribution)
        # Variance 0 = 100, variance 0.1 = 0
        score = max(0, 100 * (1 - variance / 0.1))
        return score
    
    def _calc_tile_clustering_score(self, placements: list, core_width: float, core_height: float) -> float:
        """Calculate how well groups are clustered in their tile quadrants."""
        import re
        
        # Define quadrant centers for each tile
        tile_quadrants = {
            "y_0__x_0": (core_width * 0.75, core_height * 0.25),  # BR
            "y_0__x_1": (core_width * 0.25, core_height * 0.25),  # BL
            "y_1__x_0": (core_width * 0.75, core_height * 0.75),  # TR
            "y_1__x_1": (core_width * 0.25, core_height * 0.75),  # TL
        }
        
        errors = []
        for p in placements:
            # Extract tile from group ID
            match = re.match(r'(y_\d+__x_\d+)', p['id'])
            if not match:
                continue
            
            tile = match.group(1)
            if tile not in tile_quadrants:
                continue
            
            target_cx, target_cy = tile_quadrants[tile]
            actual_cx = (p['llx'] + p['urx']) / 2
            actual_cy = (p['lly'] + p['ury']) / 2
            
            # Distance from target quadrant center
            dist = ((actual_cx - target_cx) ** 2 + (actual_cy - target_cy) ** 2) ** 0.5
            # Normalize by core diagonal
            core_diag = (core_width ** 2 + core_height ** 2) ** 0.5
            norm_dist = dist / (core_diag / 4)  # Quarter diagonal is "expected" radius
            errors.append(min(1.0, norm_dist))
        
        if not errors:
            return 50.0
        
        avg_error = sum(errors) / len(errors)
        return max(0, 100 * (1 - avg_error))
    
    def _generate_suggestion_doc(
        self,
        review_type: str,
        iteration: int,
        result: Dict
    ) -> None:
        """Generate detailed suggestion document with actionable feedback."""
        
        content = f"""# Iteration {iteration}: {review_type.title()} Placement Review

## Decision

**{result['decision'].upper()}**

## Critical Issues

"""
        if result.get("critical_issues"):
            for issue in result["critical_issues"]:
                content += f"- ❌ {issue}\n"
        else:
            content += "✅ No critical issues identified.\n"
        
        if result.get("minor_issues"):
            content += "\n## Minor Issues\n\n"
            for issue in result["minor_issues"][:5]:
                content += f"- ⚠️ {issue}\n"
        
        content += "\n## Self-Assessment Answers\n\n"
        if result.get("observations"):
            for obs in result["observations"]:
                if obs.startswith("Q"):
                    # Format Q&A nicely
                    if ": YES" in obs:
                        content += f"- ✅ {obs}\n"
                    elif ": NO" in obs:
                        content += f"- ❌ {obs}\n"
                    else:
                        content += f"- {obs}\n"
                else:
                    content += f"- {obs}\n"
        else:
            questions = self.GROUP_QUESTIONS if review_type == "group" else self.MACRO_QUESTIONS
            content += "(No structured answers extracted - see raw response)\n\n"
            content += "Questions asked:\n"
            for i, q in enumerate(questions, 1):
                content += f"{i}. {q}\n"
        
        # Quality Score Section (only when no critical issues)
        if result.get("quality_score") is not None:
            score = result["quality_score"]
            breakdown = result.get("quality_breakdown", {})
            
            content += f"\n## Quality Score: {score:.1f}/100\n\n"
            content += "| Metric | Score | Description |\n"
            content += "|--------|-------|-------------|\n"
            
            metric_descriptions = {
                "symmetry": "Similar groups placed symmetrically",
                "compactness": "Groups tightly packed, minimal dead space",
                "alignment": "Group edges aligned with each other",
                "whitespace": "Whitespace evenly distributed across quadrants",
                "tile_clustering": "Groups in correct tile quadrants"
            }
            
            for metric, score_val in breakdown.items():
                desc = metric_descriptions.get(metric, "")
                emoji = "✅" if score_val >= 80 else "⚠️" if score_val >= 50 else "❌"
                content += f"| {metric.title()} | {emoji} {score_val:.0f} | {desc} |\n"
            
            if score >= 80:
                content += "\n**Quality is good!** Consider proceeding to macro placement.\n"
            elif score >= 60:
                content += "\n**Quality is acceptable.** Minor improvements possible.\n"
            else:
                content += "\n**Quality needs improvement.** Focus on metrics with low scores.\n"
        
        content += "\n## Specific Recommendations\n\n"
        if result.get("suggestions"):
            for i, sugg in enumerate(result["suggestions"], 1):
                content += f"{i}. {sugg}\n"
        else:
            if result["decision"] == "acceptable":
                content += "Placement is acceptable. Proceed to next phase.\n"
            elif result["decision"] == "needs_iteration":
                # Generate specific recommendations based on critical issues
                if any("overlap" in str(issue).lower() for issue in result.get("critical_issues", [])):
                    content += "1. **Fix overlaps first** - This is the highest priority\n"
                    content += "2. Move overlapping groups apart by at least the overlap distance\n"
                    content += "3. Consider shrinking group bounding boxes if possible\n"
                else:
                    content += f"Refine {review_type} placement based on issues above.\n"
            else:
                content += "Group-level adjustments needed before macro placement.\n"
        
        # Include truncated raw response for debugging
        if result.get("raw_response"):
            content += "\n## Claude's Raw Response (truncated)\n\n```\n"
            content += result["raw_response"][:1500]
            content += "\n...\n```\n"
        
        self.save_reasoning(f"{iteration:02d}_{review_type}_placement_suggestion.md", content)
