"""
Core module for the Multi-Agent Macro Placement Framework.

This module contains the foundational components:
- StateManager: Shared state management between agents
- ClaudeInterface: Wrapper for Claude CLI invocations
- WorkflowEngine: State machine implementation for workflow orchestration
- Config: Configuration management
"""

from core.state_manager import StateManager, WorkflowState
from core.claude_interface import ClaudeInterface
from core.workflow_engine import WorkflowEngine
from core.config import Config

__all__ = [
    "StateManager",
    "WorkflowState", 
    "ClaudeInterface",
    "WorkflowEngine",
    "Config",
]
