"""
Agents module for the Multi-Agent Macro Placement Framework.

This module contains all agent implementations:
- BaseAgent: Abstract base class for all agents
- ParserAgent: Parses design input files
- GrouperAgent: Groups macros by hierarchy
- GroupPlacerAgent: Places group bounding boxes
- MacroPlacerAgent: Places individual macros
- VisualizerAgent: Generates placement visualizations
- ValidatorAgent: Validates placement constraints
- CriticAgent: Reviews placements and suggests improvements
"""

from agents.base_agent import BaseAgent
from agents.parser_agent import ParserAgent
from agents.grouper_agent import GrouperAgent
from agents.group_placer_agent import GroupPlacerAgent
from agents.macro_placer_agent import MacroPlacerAgent
from agents.visualizer_agent import VisualizerAgent
from agents.validator_agent import ValidatorAgent
from agents.critic_agent import CriticAgent

__all__ = [
    "BaseAgent",
    "ParserAgent",
    "GrouperAgent",
    "GroupPlacerAgent",
    "MacroPlacerAgent",
    "VisualizerAgent",
    "ValidatorAgent",
    "CriticAgent",
]
