"""
Base Agent for the Multi-Agent Macro Placement Framework.

Provides the abstract base class and common functionality for all agents.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
from pathlib import Path
import logging

from core.state_manager import StateManager
from core.claude_interface import ClaudeInterface
from core.config import Config

logger = logging.getLogger(__name__)


class BaseAgent(ABC):
    """
    Abstract base class for all agents in the framework.
    
    Provides:
    - Common initialization
    - Prompt template loading
    - Claude CLI invocation wrapper
    - Action logging
    """
    
    def __init__(
        self,
        name: str,
        state_manager: StateManager,
        claude: ClaudeInterface,
        config: Config,
        prompt_file: Optional[str] = None
    ):
        """
        Initialize the base agent.
        
        Args:
            name: Name of the agent
            state_manager: Shared state manager
            claude: Claude CLI interface
            config: Configuration object
            prompt_file: Optional path to prompt template file
        """
        self.name = name
        self.state_manager = state_manager
        self.claude = claude
        self.config = config
        self.prompt_file = prompt_file
        self._prompt_template: Optional[str] = None
        
        # Load prompt template if specified
        if prompt_file:
            self._prompt_template = self._load_prompt()
    
    def _load_prompt(self) -> Optional[str]:
        """Load the agent's prompt template from file."""
        if not self.prompt_file:
            return None
        
        prompt_path = Path(__file__).parent.parent / "prompts" / self.prompt_file
        if prompt_path.exists():
            with open(prompt_path) as f:
                return f.read()
        else:
            logger.warning(f"Prompt file not found: {prompt_path}")
            return None
    
    @abstractmethod
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute the agent's task.
        
        Args:
            context: Context dictionary with task-specific parameters
        
        Returns:
            Result dictionary with at least a 'success' key
        """
        pass
    
    def invoke_claude(
        self,
        prompt: str,
        add_files: Optional[List[str]] = None,
        add_dirs: Optional[List[str]] = None,
        system_prompt: Optional[str] = None
    ) -> str:
        """
        Invoke Claude CLI with the given prompt.
        
        Args:
            prompt: The prompt to send
            add_files: Files to add as context
            add_dirs: Directories to add as context
            system_prompt: Optional system prompt
        
        Returns:
            Claude's response as a string
        """
        return self.claude.invoke(
            prompt=prompt,
            add_files=add_files or [],
            add_dirs=add_dirs or [],
            system_prompt=system_prompt
        )
    
    def invoke_with_image(
        self,
        prompt: str,
        image_path: str,
        add_files: Optional[List[str]] = None
    ) -> str:
        """
        Invoke Claude with an image for visual analysis.
        
        Args:
            prompt: The prompt to send
            image_path: Path to the image
            add_files: Additional files for context
        
        Returns:
            Claude's response
        """
        return self.claude.invoke_with_image(
            prompt=prompt,
            image_path=image_path,
            add_files=add_files
        )
    
    def log_action(
        self,
        action: str,
        status: str,
        details: Optional[Dict] = None
    ) -> None:
        """
        Log an action to the state manager.
        
        Args:
            action: Description of the action
            status: Status (success, failed, etc.)
            details: Optional additional details
        """
        self.state_manager.log_agent_action(
            agent=self.name,
            action=action,
            status=status,
            details=details
        )
    
    def get_prompt(self, **kwargs) -> str:
        """
        Get the prompt with template variables filled in.
        
        Args:
            **kwargs: Variables to fill into the template
        
        Returns:
            Filled prompt string
        """
        if self._prompt_template:
            return self._prompt_template.format(**kwargs)
        return ""
    
    def save_reasoning(
        self,
        filename: str,
        content: str
    ) -> Path:
        """
        Save reasoning/decision documentation.
        
        Args:
            filename: Name of the markdown file
            content: Markdown content
        
        Returns:
            Path to the saved file
        """
        return self.state_manager.save_markdown(filename, content)
    
    def load_design_analysis(self) -> Dict[str, Any]:
        """Load the design analysis data."""
        return self.state_manager.load_json("design_analysis.json")
    
    def load_groups(self) -> Dict[str, Any]:
        """Load the group definitions."""
        return self.state_manager.load_json("groups.json")
    
    def load_group_placements(self) -> Dict[str, Any]:
        """Load the group placement data."""
        return self.state_manager.load_json("group_placements.json")
    
    def load_macro_placements(self) -> Dict[str, Any]:
        """Load the macro placement data."""
        return self.state_manager.load_json("macro_placements.json")
    
    def get_current_issues(self) -> List[str]:
        """Get the current issues from the state."""
        return self.state_manager.get_issues()
