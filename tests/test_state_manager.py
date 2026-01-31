"""
Tests for the StateManager module.
"""

import pytest
import json
import tempfile
from pathlib import Path

from core.state_manager import StateManager, WorkflowState


class TestStateManager:
    """Tests for StateManager."""
    
    @pytest.fixture
    def temp_dir(self):
        """Create a temporary directory for tests."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)
    
    def test_initialization(self, temp_dir):
        """Test StateManager initialization."""
        sm = StateManager(temp_dir, design_name="test_design")
        
        assert sm.output_dir == temp_dir
        assert sm.design_name == "test_design"
        assert sm.get_state() == WorkflowState.INITIALIZED
    
    def test_state_transitions(self, temp_dir):
        """Test state transitions."""
        sm = StateManager(temp_dir)
        
        sm.transition_to(WorkflowState.PARSING)
        assert sm.get_state() == WorkflowState.PARSING
        
        sm.transition_to(WorkflowState.PARSED)
        assert sm.get_state() == WorkflowState.PARSED
    
    def test_iteration_counters(self, temp_dir):
        """Test iteration counter management."""
        sm = StateManager(temp_dir)
        
        assert sm.get_group_iteration() == 0
        assert sm.get_macro_iteration() == 0
        
        sm.increment_group_iteration()
        assert sm.get_group_iteration() == 1
        
        sm.increment_macro_iteration()
        sm.increment_macro_iteration()
        assert sm.get_macro_iteration() == 2
    
    def test_json_operations(self, temp_dir):
        """Test JSON save/load operations."""
        sm = StateManager(temp_dir)
        
        test_data = {"key": "value", "number": 42}
        sm.save_json("test.json", test_data)
        
        loaded = sm.load_json("test.json")
        assert loaded == test_data
    
    def test_markdown_operations(self, temp_dir):
        """Test markdown save/read operations."""
        sm = StateManager(temp_dir)
        
        content = "# Test\n\nThis is a test."
        sm.save_markdown("test.md", content)
        
        loaded = sm.read_markdown("test.md")
        assert loaded == content
    
    def test_issues_management(self, temp_dir):
        """Test issues list management."""
        sm = StateManager(temp_dir)
        
        issues = ["Issue 1", "Issue 2"]
        sm.set_issues(issues)
        assert sm.get_issues() == issues
        
        sm.clear_issues()
        assert sm.get_issues() == []
    
    def test_agent_action_logging(self, temp_dir):
        """Test agent action logging."""
        sm = StateManager(temp_dir)
        
        sm.log_agent_action("parser", "parse_files", "success")
        sm.log_agent_action("grouper", "create_groups", "success")
        
        history = sm.get_agent_history()
        assert len(history) == 2
        assert history[0]["agent"] == "parser"
        assert history[1]["agent"] == "grouper"
    
    def test_persistence(self, temp_dir):
        """Test state persistence across instances."""
        sm1 = StateManager(temp_dir, design_name="test")
        sm1.transition_to(WorkflowState.PARSING)
        sm1.increment_group_iteration()
        
        # Create new instance with same directory
        sm2 = StateManager(temp_dir)
        
        assert sm2.get_state() == WorkflowState.PARSING
        assert sm2.get_group_iteration() == 1
    
    def test_visualization_path(self, temp_dir):
        """Test visualization path generation."""
        sm = StateManager(temp_dir)
        
        group_path = sm.get_visualization_path("group", 1)
        assert "group_place" in str(group_path)
        assert "01_group.png" in str(group_path)
        
        macro_path = sm.get_visualization_path("macro", 5)
        assert "macro_place" in str(macro_path)
        assert "05_macro.png" in str(macro_path)
    
    def test_summary(self, temp_dir):
        """Test summary generation."""
        sm = StateManager(temp_dir, design_name="test_design")
        sm.transition_to(WorkflowState.GROUPING)
        sm.increment_group_iteration()
        
        summary = sm.get_summary()
        
        assert summary["design_name"] == "test_design"
        assert summary["current_state"] == "grouping"
        assert summary["group_iteration"] == 1
