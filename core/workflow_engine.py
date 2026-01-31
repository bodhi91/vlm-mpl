"""
Workflow Engine for the Multi-Agent Macro Placement Framework.

Implements the state machine that orchestrates the multi-agent workflow,
managing transitions between phases and coordinating agent execution.
"""

from typing import Dict, Any, Optional, Callable, List
from pathlib import Path
import logging

from core.state_manager import StateManager, WorkflowState
from core.claude_interface import ClaudeInterface
from core.config import Config

logger = logging.getLogger(__name__)


class WorkflowEngine:
    """
    Orchestrates the multi-agent workflow.
    
    Implements a state machine that:
    - Manages transitions between workflow phases
    - Coordinates agent execution
    - Handles iteration loops for refinement
    - Generates final outputs
    """
    
    def __init__(
        self,
        design_name: str,
        design_dir: Path,
        output_dir: Path,
        config: Optional[Config] = None,
        dry_run: bool = False
    ):
        """
        Initialize the workflow engine.
        
        Args:
            design_name: Name of the design to process
            design_dir: Directory containing design input files
            output_dir: Directory for output files
            config: Optional configuration object
            dry_run: If True, run without Claude CLI
        """
        self.design_name = design_name
        self.design_dir = Path(design_dir)
        self.output_dir = Path(output_dir)
        self.config = config or Config()
        self.dry_run = dry_run
        
        # Initialize state manager
        self.state_manager = StateManager(
            output_dir=self.output_dir,
            design_name=design_name,
            design_dir=self.design_dir
        )
        
        # Initialize Claude interface
        self.claude = ClaudeInterface(
            working_dir=self.output_dir,
            timeout=self.config.claude.timeout,
            dry_run=dry_run
        )
        
        # Agents will be initialized lazily
        self._agents_initialized = False
        self._agents = {}
        
        # State transition handlers
        self._handlers: Dict[WorkflowState, Callable] = {
            WorkflowState.INITIALIZED: self._handle_initialized,
            WorkflowState.PARSING: self._handle_parsing,
            WorkflowState.PARSED: self._handle_parsed,
            WorkflowState.GROUPING: self._handle_grouping,
            WorkflowState.GROUPED: self._handle_grouped,
            WorkflowState.PLACING_GROUPS: self._handle_placing_groups,
            WorkflowState.GROUPS_PLACED: self._handle_groups_placed,
            WorkflowState.REVIEWING_GROUPS: self._handle_reviewing_groups,
            WorkflowState.REFINING_GROUPS: self._handle_refining_groups,
            WorkflowState.PLACING_MACROS: self._handle_placing_macros,
            WorkflowState.MACROS_PLACED: self._handle_macros_placed,
            WorkflowState.VALIDATING: self._handle_validating,
            WorkflowState.VALIDATED: self._handle_validated,
            WorkflowState.REVIEWING_MACROS: self._handle_reviewing_macros,
            WorkflowState.GENERATING_OUTPUT: self._handle_generating_output,
        }
    
    def _init_agents(self) -> None:
        """Initialize all agents lazily."""
        if self._agents_initialized:
            return
        
        # Import agents here to avoid circular imports
        from agents.parser_agent import ParserAgent
        from agents.grouper_agent import GrouperAgent
        from agents.group_placer_agent import GroupPlacerAgent
        from agents.macro_placer_agent import MacroPlacerAgent
        from agents.visualizer_agent import VisualizerAgent
        from agents.validator_agent import ValidatorAgent
        from agents.critic_agent import CriticAgent
        
        self._agents = {
            "parser": ParserAgent(
                state_manager=self.state_manager,
                claude=self.claude,
                config=self.config,
                design_dir=self.design_dir
            ),
            "grouper": GrouperAgent(
                state_manager=self.state_manager,
                claude=self.claude,
                config=self.config
            ),
            "group_placer": GroupPlacerAgent(
                state_manager=self.state_manager,
                claude=self.claude,
                config=self.config
            ),
            "macro_placer": MacroPlacerAgent(
                state_manager=self.state_manager,
                claude=self.claude,
                config=self.config
            ),
            "visualizer": VisualizerAgent(
                state_manager=self.state_manager,
                claude=self.claude,
                config=self.config
            ),
            "validator": ValidatorAgent(
                state_manager=self.state_manager,
                claude=self.claude,
                config=self.config
            ),
            "critic": CriticAgent(
                state_manager=self.state_manager,
                claude=self.claude,
                config=self.config
            )
        }
        
        self._agents_initialized = True
        logger.info("All agents initialized")
    
    def run(self) -> bool:
        """
        Run the workflow until completion or failure.
        
        Returns:
            True if workflow completed successfully, False otherwise
        """
        # Initialize agents
        self._init_agents()
        
        max_iterations = self.config.workflow.max_total_iterations
        iteration = 0
        
        logger.info(f"Starting workflow for design: {self.design_name}")
        logger.info(f"Max iterations: {max_iterations}")
        
        while iteration < max_iterations:
            current_state = self.state_manager.get_state()
            
            if current_state == WorkflowState.COMPLETED:
                logger.info("Workflow completed successfully!")
                return True
            
            if current_state == WorkflowState.FAILED:
                logger.error("Workflow failed!")
                return False
            
            # Get and execute handler for current state
            handler = self._handlers.get(current_state)
            if handler:
                try:
                    logger.info(f"Handling state: {current_state.value}")
                    handler()
                except Exception as e:
                    logger.error(f"Error in state {current_state.value}: {e}")
                    self.state_manager.transition_to(WorkflowState.FAILED)
                    raise
            else:
                raise ValueError(f"No handler for state: {current_state}")
            
            iteration += 1
        
        logger.error(f"Workflow exceeded max iterations ({max_iterations})")
        self.state_manager.transition_to(WorkflowState.FAILED)
        return False
    
    def _handle_initialized(self) -> None:
        """Handle INITIALIZED state - transition to parsing."""
        logger.info("Initializing workflow, transitioning to PARSING")
        self.state_manager.transition_to(WorkflowState.PARSING)
    
    def _handle_parsing(self) -> None:
        """Handle PARSING state - parse design files."""
        result = self._agents["parser"].execute({
            "design_name": self.design_name,
            "design_dir": str(self.design_dir)
        })
        
        if result.get("success"):
            self.state_manager.transition_to(WorkflowState.PARSED)
        else:
            logger.error(f"Parsing failed: {result.get('error')}")
            self.state_manager.transition_to(WorkflowState.FAILED)
    
    def _handle_parsed(self) -> None:
        """Handle PARSED state - transition to grouping."""
        self.state_manager.transition_to(WorkflowState.GROUPING)
    
    def _handle_grouping(self) -> None:
        """Handle GROUPING state - create macro groups."""
        result = self._agents["grouper"].execute({})
        
        if result.get("success"):
            self.state_manager.transition_to(WorkflowState.GROUPED)
        else:
            logger.error(f"Grouping failed: {result.get('error')}")
            self.state_manager.transition_to(WorkflowState.FAILED)
    
    def _handle_grouped(self) -> None:
        """Handle GROUPED state - increment iteration and start group placement."""
        self.state_manager.increment_group_iteration()
        self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
    
    def _handle_placing_groups(self) -> None:
        """Handle PLACING_GROUPS state - place group bounding boxes."""
        iteration = self.state_manager.get_group_iteration()
        
        # Check if we should bypass area check (exhausted merge options)
        bypass_area_check = self.state_manager.state.get("bypass_area_check", False)
        
        result = self._agents["group_placer"].execute({
            "iteration": iteration,
            "bypass_area_check": bypass_area_check
        })
        
        # Layer 1: Check if area check triggered regrouping
        if result.get("needs_regrouping") and not bypass_area_check:
            logger.warning(f"Area check failed, triggering regrouping: {result.get('reason')}")
            # Store merge suggestions and go to refining
            self.state_manager.state["pending_refinement"] = {
                "merge_suggestions": result.get("merge_suggestions", []),
                "split_suggestions": [],
                "reason": result.get("reason", "area_exceeds_core")
            }
            self.state_manager.save()
            self.state_manager.transition_to(WorkflowState.REFINING_GROUPS)
            return
        
        # Clear bypass flag after use
        if bypass_area_check:
            logger.info("Bypassing area check - proceeding with constrained placement")
            self.state_manager.state.pop("bypass_area_check", None)
            self.state_manager.save()
        
        if result.get("success"):
            # Generate visualization
            viz_result = self._agents["visualizer"].execute({
                "type": "group",
                "iteration": iteration
            })
            
            if viz_result.get("success"):
                self.state_manager.transition_to(WorkflowState.GROUPS_PLACED)
            else:
                logger.warning("Group visualization failed, continuing anyway")
                self.state_manager.transition_to(WorkflowState.GROUPS_PLACED)
        else:
            logger.error(f"Group placement failed: {result.get('error')}")
            self.state_manager.transition_to(WorkflowState.FAILED)
    
    def _handle_groups_placed(self) -> None:
        """Handle GROUPS_PLACED state - transition to review."""
        self.state_manager.transition_to(WorkflowState.REVIEWING_GROUPS)
    
    def _handle_reviewing_groups(self) -> None:
        """Handle REVIEWING_GROUPS state - critic reviews group placement."""
        iteration = self.state_manager.get_group_iteration()
        max_iterations = self.config.workflow.max_group_iterations
        
        result = self._agents["critic"].execute({
            "type": "group",
            "iteration": iteration,
            "max_iterations": max_iterations
        })
        
        decision = result.get("decision", "acceptable")
        
        if decision == "acceptable":
            logger.info("Group placement accepted, moving to macro placement")
            self.state_manager.increment_macro_iteration()
            self.state_manager.transition_to(WorkflowState.PLACING_MACROS)
        elif decision == "needs_regrouping":
            # Critic suggests merging/splitting groups
            merge_suggestions = result.get("merge_suggestions", [])
            split_suggestions = result.get("split_suggestions", [])
            
            if merge_suggestions or split_suggestions:
                logger.info(f"Group refinement needed: merge={len(merge_suggestions)}, split={len(split_suggestions)}")
                # Store suggestions for the refining step
                self.state_manager.state["pending_refinement"] = {
                    "merge_suggestions": merge_suggestions,
                    "split_suggestions": split_suggestions
                }
                self.state_manager.save()
                self.state_manager.transition_to(WorkflowState.REFINING_GROUPS)
            else:
                # No specific suggestions, treat as needs_iteration
                logger.info("needs_regrouping but no suggestions, treating as needs_iteration")
                self.state_manager.set_issues(result.get("issues", []))
                self.state_manager.increment_group_iteration()
                self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
        else:
            # Layer 3: Check for persistent overlaps after 3+ iterations
            if iteration >= 3:
                # Get current overlap count from validation
                group_placements = self.state_manager.load_json("group_placements.json")
                current_overlaps = 0
                if group_placements:
                    placements = group_placements.get("placements", [])
                    current_overlaps = self._count_group_overlaps(placements)
                
                # Check overlap history
                prev_overlaps = self.state_manager.state.get("prev_overlap_count", float('inf'))
                improvement = (prev_overlaps - current_overlaps) / max(prev_overlaps, 1)
                
                # If less than 20% improvement and still have overlaps, trigger regrouping
                if current_overlaps > 0 and improvement < 0.2:
                    logger.warning(f"Persistent overlaps: {current_overlaps} (improvement: {improvement:.1%})")
                    logger.warning("Triggering automatic regrouping due to lack of progress")
                    
                    # Generate merge suggestions from similar groups
                    merge_suggestions = self._generate_auto_merge_suggestions()
                    
                    if merge_suggestions:
                        self.state_manager.state["pending_refinement"] = {
                            "merge_suggestions": merge_suggestions,
                            "split_suggestions": [],
                            "reason": "persistent_overlaps"
                        }
                        self.state_manager.save()
                        self.state_manager.transition_to(WorkflowState.REFINING_GROUPS)
                        return
                
                # Store current overlap count for next iteration
                self.state_manager.state["prev_overlap_count"] = current_overlaps
                self.state_manager.save()
            
            # Check iteration limit
            if iteration >= max_iterations:
                logger.warning(
                    f"Max group iterations ({max_iterations}) reached, "
                    "forcing progression to macro placement"
                )
                self.state_manager.increment_macro_iteration()
                self.state_manager.transition_to(WorkflowState.PLACING_MACROS)
            else:
                # Iterate on group placement
                logger.info(f"Group placement needs iteration: {result.get('issues', [])}")
                self.state_manager.set_issues(result.get("issues", []))
                self.state_manager.increment_group_iteration()
                self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
    
    def _handle_refining_groups(self) -> None:
        """Handle REFINING_GROUPS state - merge/split groups based on critic feedback."""
        pending = self.state_manager.state.get("pending_refinement", {})
        
        # Track consecutive failed refinement attempts
        failed_refinement_count = self.state_manager.state.get("failed_refinement_count", 0)
        
        result = self._agents["grouper"].refine_groups({
            "merge_suggestions": pending.get("merge_suggestions", []),
            "split_suggestions": pending.get("split_suggestions", [])
        })
        
        if result.get("success"):
            changes = result.get("changes", [])
            if changes:
                logger.info(f"Group refinement completed: {changes}")
                # Clear pending refinement and reset failed count
                self.state_manager.state.pop("pending_refinement", None)
                self.state_manager.state["failed_refinement_count"] = 0
                self.state_manager.save()
                # Reset group iteration and go back to placing groups
                self.state_manager.state["group_iteration"] = 0
                self.state_manager.increment_group_iteration()
                self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
            else:
                # No changes made - increment failed refinement counter
                failed_refinement_count += 1
                self.state_manager.state["failed_refinement_count"] = failed_refinement_count
                
                # If we've failed to refine 3 times, force bypass the area check
                if failed_refinement_count >= 3:
                    logger.warning(f"Exhausted merge options after {failed_refinement_count} attempts. "
                                   "Forcing placement despite area constraints.")
                    # Set flag to bypass area check
                    self.state_manager.state["bypass_area_check"] = True
                    self.state_manager.state["failed_refinement_count"] = 0
                    self.state_manager.state.pop("pending_refinement", None)
                    self.state_manager.save()
                
                logger.info("No group refinement changes, continuing placement")
                self.state_manager.increment_group_iteration()
                self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
        else:
            logger.error(f"Group refinement failed: {result.get('error')}")
            # Continue anyway
            self.state_manager.increment_group_iteration()
            self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
    
    def _handle_placing_macros(self) -> None:
        """Handle PLACING_MACROS state - place individual macros."""
        iteration = self.state_manager.get_macro_iteration()
        
        result = self._agents["macro_placer"].execute({
            "iteration": iteration
        })
        
        if result.get("success"):
            # Generate visualization
            viz_result = self._agents["visualizer"].execute({
                "type": "macro",
                "iteration": iteration
            })
            
            if viz_result.get("success"):
                self.state_manager.transition_to(WorkflowState.MACROS_PLACED)
            else:
                logger.warning("Macro visualization failed, continuing anyway")
                self.state_manager.transition_to(WorkflowState.MACROS_PLACED)
        else:
            logger.error(f"Macro placement failed: {result.get('error')}")
            self.state_manager.transition_to(WorkflowState.FAILED)
    
    def _handle_macros_placed(self) -> None:
        """Handle MACROS_PLACED state - transition to validation."""
        self.state_manager.transition_to(WorkflowState.VALIDATING)
    
    def _handle_validating(self) -> None:
        """Handle VALIDATING state - validate placement."""
        result = self._agents["validator"].execute({})
        
        # Save validation report
        self.state_manager.save_json("validation_report.json", result)
        self.state_manager.transition_to(WorkflowState.VALIDATED)
    
    def _handle_validated(self) -> None:
        """Handle VALIDATED state - transition to review."""
        self.state_manager.transition_to(WorkflowState.REVIEWING_MACROS)
    
    def _handle_reviewing_macros(self) -> None:
        """Handle REVIEWING_MACROS state - critic reviews macro placement."""
        iteration = self.state_manager.get_macro_iteration()
        max_iterations = self.config.workflow.max_macro_iterations
        
        result = self._agents["critic"].execute({
            "type": "macro",
            "iteration": iteration,
            "max_iterations": max_iterations
        })
        
        decision = result.get("decision", "acceptable")
        
        if decision == "acceptable":
            logger.info("Macro placement accepted, generating output")
            self.state_manager.transition_to(WorkflowState.GENERATING_OUTPUT)
        elif decision == "needs_group_fix":
            logger.info("Macro review suggests group-level fix needed")
            self.state_manager.set_issues(result.get("issues", []))
            self.state_manager.increment_group_iteration()
            self.state_manager.transition_to(WorkflowState.PLACING_GROUPS)
        else:
            # Check iteration limit
            if iteration >= max_iterations:
                logger.warning(
                    f"Max macro iterations ({max_iterations}) reached, "
                    "generating output anyway"
                )
                self.state_manager.transition_to(WorkflowState.GENERATING_OUTPUT)
            else:
                # Iterate on macro placement
                logger.info(f"Macro placement needs iteration: {result.get('issues', [])}")
                self.state_manager.set_issues(result.get("issues", []))
                self.state_manager.increment_macro_iteration()
                self.state_manager.transition_to(WorkflowState.PLACING_MACROS)
    
    def _count_group_overlaps(self, placements: List[Dict]) -> int:
        """Count the number of overlapping group pairs."""
        overlap_count = 0
        min_threshold = 1.0  # μm - ignore edge-touching
        
        for i, p1 in enumerate(placements):
            for p2 in placements[i+1:]:
                # Check for overlap with threshold
                if (p1['llx'] < p2['urx'] - min_threshold and
                    p1['urx'] > p2['llx'] + min_threshold and
                    p1['lly'] < p2['ury'] - min_threshold and
                    p1['ury'] > p2['lly'] + min_threshold):
                    overlap_count += 1
        
        return overlap_count
    
    def _generate_auto_merge_suggestions(self) -> List[Dict]:
        """Generate merge suggestions from similar groups for auto-regrouping."""
        similar_data = self.state_manager.load_json("similar_groups.json") or {}
        suggestions = []
        
        for group_set in similar_data.get("similar_group_sets", []):
            groups = group_set.get("groups", [])
            if len(groups) >= 2:
                suggestions.append({
                    "group1": groups[0],
                    "group2": groups[1],
                    "reason": f"Auto-merge: {group_set.get('macro_count', '?')} macros each - reduce area"
                })
                # Only suggest one merge per trigger to avoid too many changes
                break
        
        return suggestions
    
    def _handle_generating_output(self) -> None:
        """Handle GENERATING_OUTPUT state - generate final outputs."""
        logger.info("Generating final outputs")
        
        # Generate TCL script
        self._generate_tcl_script()
        
        # Generate final report
        self._generate_final_report()
        
        self.state_manager.transition_to(WorkflowState.COMPLETED)
    
    def _generate_tcl_script(self) -> None:
        """Generate the final macro placement TCL script."""
        placements = self.state_manager.load_json("macro_placements.json")
        
        tcl_lines = [
            f"# {self.design_name} Macro Placement Script",
            f"# Generated by Multi-Agent Macro Placement Framework",
            f"# Design: {self.design_name}",
            f"# Total macros: {len(placements.get('placements', []))}",
            ""
        ]
        
        # Group placements by group for organized output
        placements_by_group: Dict[str, list] = {}
        for placement in placements.get("placements", []):
            group = placement.get("group_id", "unknown")
            if group not in placements_by_group:
                placements_by_group[group] = []
            placements_by_group[group].append(placement)
        
        # Generate TCL commands grouped by group
        for group_id, group_placements in placements_by_group.items():
            tcl_lines.append(f"# Group: {group_id}")
            for placement in group_placements:
                tcl_lines.append(
                    f'place_macro "{placement["macro_name"]}" '
                    f'{placement["llx"]:.3f} {placement["lly"]:.3f} '
                    f'"{placement["orientation"]}"'
                )
            tcl_lines.append("")
        
        output_path = self.output_dir / "macro_placement.tcl"
        with open(output_path, "w") as f:
            f.write("\n".join(tcl_lines))
        
        logger.info(f"TCL script generated: {output_path}")
    
    def _generate_final_report(self) -> None:
        """Generate a final summary report."""
        state = self.state_manager.state
        validation = self.state_manager.load_json("validation_report.json")
        design_analysis = self.state_manager.load_json("design_analysis.json")
        
        report = f"""# {self.design_name} Macro Placement Report

## Design Summary
- **Design Name**: {self.design_name}
- **Total Macros**: {design_analysis.get('statistics', {}).get('total_macros', 'N/A')}
- **Core Area**: {design_analysis.get('core_boundary', {})}
- **Macro Utilization**: {design_analysis.get('statistics', {}).get('macro_utilization', 'N/A'):.1%}

## Workflow Summary
- **Group Iterations**: {state["group_iteration"]}
- **Macro Iterations**: {state["macro_iteration"]}
- **Final Status**: {state["current_state"]}
- **Started**: {state["timestamps"].get("started", "N/A")}
- **Completed**: {state["timestamps"].get("last_updated", "N/A")}

## Validation Results
- **Overlaps**: {validation.get("overlap_count", 0)}
- **Out of Bounds**: {validation.get("out_of_bounds_count", 0)}
- **IO Violations**: {validation.get("io_violation_count", 0)}
- **Channel Violations**: {validation.get("channel_violation_count", 0)}

## Output Files
- `macro_placement.tcl` - Final placement script
- `macro_placements.json` - Placement data
- `design_analysis.json` - Design analysis
- `groups.json` - Group definitions
- `group_placements.json` - Group bounding boxes
- `validation_report.json` - Validation results
- `group_place/` - Group placement visualizations
- `macro_place/` - Macro placement visualizations

## Agent History
| Timestamp | Agent | Action | Status |
|-----------|-------|--------|--------|
"""
        for entry in state.get("agent_history", []):
            report += f"| {entry['timestamp']} | {entry['agent']} | {entry['action']} | {entry['status']} |\n"
        
        self.state_manager.save_markdown("placement_report.md", report)
        logger.info("Final report generated: placement_report.md")
    
    def get_status(self) -> Dict[str, Any]:
        """
        Get the current workflow status.
        
        Returns:
            Dictionary with status information
        """
        return self.state_manager.get_summary()
    
    def resume(self) -> bool:
        """
        Resume workflow from current state.
        
        Returns:
            True if resumed successfully
        """
        current_state = self.state_manager.get_state()
        
        if current_state in (WorkflowState.COMPLETED, WorkflowState.FAILED):
            logger.warning(f"Cannot resume from {current_state.value}")
            return False
        
        logger.info(f"Resuming workflow from state: {current_state.value}")
        return self.run()
