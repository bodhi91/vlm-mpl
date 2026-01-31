"""
State Manager for the Multi-Agent Macro Placement Framework.

Manages shared state between agents, including workflow state transitions,
iteration tracking, and persistent storage of intermediate results.
"""

import json
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional, List
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class WorkflowState(Enum):
    """Enumeration of all possible workflow states."""
    
    INITIALIZED = "initialized"
    PARSING = "parsing"
    PARSED = "parsed"
    GROUPING = "grouping"
    GROUPED = "grouped"
    PLACING_GROUPS = "placing_groups"
    GROUPS_PLACED = "groups_placed"
    REVIEWING_GROUPS = "reviewing_groups"
    REFINING_GROUPS = "refining_groups"  # New: merge/split groups based on feedback
    PLACING_MACROS = "placing_macros"
    MACROS_PLACED = "macros_placed"
    VALIDATING = "validating"
    VALIDATED = "validated"
    REVIEWING_MACROS = "reviewing_macros"
    GENERATING_OUTPUT = "generating_output"
    COMPLETED = "completed"
    FAILED = "failed"


class StateManager:
    """
    Manages shared state between agents.
    
    Handles:
    - Workflow state transitions
    - Iteration counters for group and macro placement
    - Agent action history logging
    - Persistent storage of JSON and markdown files
    - Issue tracking between iterations
    """
    
    def __init__(self, output_dir: Path, design_name: str = "", design_dir: Path = None):
        """
        Initialize the state manager.
        
        Args:
            output_dir: Directory for output files and state persistence
            design_name: Name of the design being processed
            design_dir: Directory containing design input files
        """
        self.output_dir = Path(output_dir)
        self.design_name = design_name
        self.design_dir = Path(design_dir) if design_dir else None
        self.state_file = self.output_dir / "workflow_state.json"
        
        # Ensure output directories exist
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / "group_place").mkdir(exist_ok=True)
        (self.output_dir / "macro_place").mkdir(exist_ok=True)
        
        # Load or create state
        self.state = self._load_or_create_state()
    
    def _load_or_create_state(self) -> Dict[str, Any]:
        """Load existing state or create new state structure."""
        if self.state_file.exists():
            try:
                with open(self.state_file) as f:
                    state = json.load(f)
                logger.info(f"Loaded existing state from {self.state_file}")
                return state
            except json.JSONDecodeError as e:
                logger.warning(f"Failed to load state file: {e}. Creating new state.")
        
        # Create new state
        return {
            "design_name": self.design_name,
            "design_dir": str(self.design_dir) if self.design_dir else "",
            "output_dir": str(self.output_dir),
            "current_state": WorkflowState.INITIALIZED.value,
            "group_iteration": 0,
            "macro_iteration": 0,
            "timestamps": {
                "started": datetime.utcnow().isoformat(),
                "last_updated": datetime.utcnow().isoformat()
            },
            "agent_history": [],
            "current_issues": [],
            "iteration_history": [],  # Accumulated learning across iterations
            "decisions": {},
            "metrics": {
                "total_macros": 0,
                "total_groups": 0,
                "validation_errors": 0
            }
        }
    
    def save(self) -> None:
        """Persist state to disk."""
        self.state["timestamps"]["last_updated"] = datetime.utcnow().isoformat()
        with open(self.state_file, "w") as f:
            json.dump(self.state, f, indent=2)
        logger.debug(f"State saved to {self.state_file}")
    
    def transition_to(self, new_state: WorkflowState) -> None:
        """
        Transition to a new workflow state.
        
        Args:
            new_state: The new state to transition to
        """
        old_state = self.state["current_state"]
        self.state["current_state"] = new_state.value
        self.save()
        logger.info(f"State transition: {old_state} -> {new_state.value}")
    
    def get_state(self) -> WorkflowState:
        """Get current workflow state."""
        return WorkflowState(self.state["current_state"])
    
    def increment_group_iteration(self) -> int:
        """
        Increment group placement iteration counter.
        
        Returns:
            New iteration number
        """
        self.state["group_iteration"] += 1
        self.save()
        logger.info(f"Group iteration incremented to {self.state['group_iteration']}")
        return self.state["group_iteration"]
    
    def increment_macro_iteration(self) -> int:
        """
        Increment macro placement iteration counter.
        
        Returns:
            New iteration number
        """
        self.state["macro_iteration"] += 1
        self.save()
        logger.info(f"Macro iteration incremented to {self.state['macro_iteration']}")
        return self.state["macro_iteration"]
    
    def get_group_iteration(self) -> int:
        """Get current group iteration number."""
        return self.state["group_iteration"]
    
    def get_macro_iteration(self) -> int:
        """Get current macro iteration number."""
        return self.state["macro_iteration"]
    
    def log_agent_action(
        self,
        agent: str,
        action: str,
        status: str,
        details: Optional[Dict] = None
    ) -> None:
        """
        Log an agent action to the history.
        
        Args:
            agent: Name of the agent
            action: Action performed
            status: Status of the action (success, failed, etc.)
            details: Optional additional details
        """
        entry = {
            "agent": agent,
            "action": action,
            "status": status,
            "timestamp": datetime.utcnow().isoformat(),
            "details": details or {}
        }
        self.state["agent_history"].append(entry)
        self.save()
        logger.debug(f"Agent action logged: {agent} - {action} ({status})")
    
    def set_issues(self, issues: List[str]) -> None:
        """
        Set current issues list for iteration feedback.
        
        Args:
            issues: List of issue descriptions
        """
        self.state["current_issues"] = issues
        self.save()
    
    def get_issues(self) -> List[str]:
        """Get current issues list."""
        return self.state.get("current_issues", [])
    
    def clear_issues(self) -> None:
        """Clear the current issues list."""
        self.state["current_issues"] = []
        self.save()
    
    def add_iteration_history(self, phase: str, iteration: int, summary: str, issues: List[str]) -> None:
        """Add an entry to iteration history for accumulated learning."""
        if "iteration_history" not in self.state:
            self.state["iteration_history"] = []
        
        self.state["iteration_history"].append({
            "phase": phase,
            "iteration": iteration,
            "summary": summary,
            "issues": issues[:5],  # Keep top 5 issues
            "timestamp": datetime.now().isoformat()
        })
        self.save()
    
    def get_iteration_history(self, phase: str = None) -> List[Dict]:
        """Get iteration history, optionally filtered by phase."""
        history = self.state.get("iteration_history", [])
        if phase:
            history = [h for h in history if h.get("phase") == phase]
        return history
    
    def get_issue_history(self, phase: str = None, limit: int = 5) -> List[Dict]:
        """
        Get issue history from past iterations.
        
        Args:
            phase: Optional phase filter ("placing_macros", "grouping", etc.)
            limit: Maximum number of entries to return
            
        Returns:
            List of iteration history entries, most recent first
        """
        history = self.get_iteration_history(phase=phase)
        # Return most recent entries first, limited
        return history[-limit:] if len(history) > limit else history
    
    def set_decision(self, key: str, value: Any) -> None:
        """
        Store a decision for later reference.
        
        Args:
            key: Decision key
            value: Decision value
        """
        self.state["decisions"][key] = value
        self.save()
    
    def get_decision(self, key: str, default: Any = None) -> Any:
        """
        Get a stored decision.
        
        Args:
            key: Decision key
            default: Default value if not found
            
        Returns:
            The decision value or default
        """
        return self.state["decisions"].get(key, default)
    
    def update_metrics(self, **kwargs) -> None:
        """
        Update metrics.
        
        Args:
            **kwargs: Metric key-value pairs to update
        """
        self.state["metrics"].update(kwargs)
        self.save()
    
    def load_json(self, filename: str) -> Dict:
        """
        Load a JSON file from output directory.
        
        Args:
            filename: Name of the file to load
            
        Returns:
            Parsed JSON data or empty dict if not found
        """
        path = self.output_dir / filename
        if path.exists():
            try:
                with open(path) as f:
                    return json.load(f)
            except json.JSONDecodeError as e:
                logger.error(f"Failed to load {filename}: {e}")
        return {}
    
    def save_json(self, filename: str, data: Dict) -> Path:
        """
        Save data to a JSON file in output directory.
        
        Args:
            filename: Name of the file to save
            data: Data to save
            
        Returns:
            Path to the saved file
        """
        path = self.output_dir / filename
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
        logger.debug(f"Saved JSON to {path}")
        return path
    
    def save_markdown(self, filename: str, content: str) -> Path:
        """
        Save markdown content to output directory.
        
        Args:
            filename: Name of the file to save
            content: Markdown content
            
        Returns:
            Path to the saved file
        """
        path = self.output_dir / filename
        with open(path, "w") as f:
            f.write(content)
        logger.debug(f"Saved markdown to {path}")
        return path
    
    def read_markdown(self, filename: str) -> str:
        """
        Read markdown file from output directory.
        
        Args:
            filename: Name of the file to read
            
        Returns:
            File content or empty string if not found
        """
        path = self.output_dir / filename
        if path.exists():
            with open(path) as f:
                return f.read()
        return ""
    
    def get_iteration_prefix(self, iteration_type: str = "macro") -> str:
        """
        Get the current iteration prefix for file naming.
        
        Args:
            iteration_type: "group" or "macro"
            
        Returns:
            Formatted iteration prefix (e.g., "01", "02")
        """
        if iteration_type == "group":
            return f"{self.state['group_iteration']:02d}"
        return f"{self.state['macro_iteration']:02d}"
    
    def get_visualization_path(self, viz_type: str, iteration: int) -> Path:
        """
        Get the path for a visualization file.
        
        Args:
            viz_type: "group" or "macro"
            iteration: Iteration number
            
        Returns:
            Path to the visualization file
        """
        if viz_type == "group":
            return self.output_dir / "group_place" / f"{iteration:02d}_group.png"
        return self.output_dir / "macro_place" / f"{iteration:02d}_macro.png"
    
    def get_agent_history(self, agent: str = None) -> List[Dict]:
        """
        Get agent action history.
        
        Args:
            agent: Optional filter by agent name
            
        Returns:
            List of agent actions
        """
        history = self.state.get("agent_history", [])
        if agent:
            return [h for h in history if h["agent"] == agent]
        return history
    
    def get_summary(self) -> Dict[str, Any]:
        """
        Get a summary of the current state.
        
        Returns:
            Summary dictionary
        """
        return {
            "design_name": self.state["design_name"],
            "current_state": self.state["current_state"],
            "group_iteration": self.state["group_iteration"],
            "macro_iteration": self.state["macro_iteration"],
            "total_actions": len(self.state["agent_history"]),
            "current_issues": len(self.state["current_issues"]),
            "metrics": self.state["metrics"]
        }
