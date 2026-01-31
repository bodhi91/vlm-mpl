"""
Tests for the ValidatorAgent module.
"""

import pytest
import tempfile
from pathlib import Path

from core.state_manager import StateManager
from core.config import Config
from agents.validator_agent import ValidatorAgent


class TestValidatorAgent:
    """Tests for ValidatorAgent."""
    
    @pytest.fixture
    def temp_dir(self):
        """Create a temporary directory for tests."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)
    
    @pytest.fixture
    def validator(self, temp_dir):
        """Create a validator agent for testing."""
        state_manager = StateManager(temp_dir, design_name="test")
        config = Config()
        
        # Mock Claude interface (not used for validation)
        class MockClaude:
            def invoke(self, *args, **kwargs):
                return ""
        
        return ValidatorAgent(
            state_manager=state_manager,
            claude=MockClaude(),
            config=config
        )
    
    def test_no_overlaps(self, validator):
        """Test that non-overlapping macros pass validation."""
        placements = [
            {"macro_name": "m1", "llx": 0, "lly": 0, "width": 100, "height": 100},
            {"macro_name": "m2", "llx": 120, "lly": 0, "width": 100, "height": 100},
        ]
        
        overlaps = validator._check_overlaps(placements)
        assert len(overlaps) == 0
    
    def test_detect_overlaps(self, validator):
        """Test overlap detection."""
        placements = [
            {"macro_name": "m1", "llx": 0, "lly": 0, "width": 100, "height": 100},
            {"macro_name": "m2", "llx": 50, "lly": 50, "width": 100, "height": 100},
        ]
        
        overlaps = validator._check_overlaps(placements)
        assert len(overlaps) == 1
        assert overlaps[0]["macro1"] == "m1"
        assert overlaps[0]["macro2"] == "m2"
    
    def test_bounds_check_pass(self, validator):
        """Test that macros within bounds pass."""
        placements = [
            {"macro_name": "m1", "llx": 10, "lly": 10, "width": 50, "height": 50},
        ]
        core = {"llx": 0, "lly": 0, "urx": 100, "ury": 100}
        
        violations = validator._check_bounds(placements, core)
        assert len(violations) == 0
    
    def test_bounds_check_fail(self, validator):
        """Test out of bounds detection."""
        placements = [
            {"macro_name": "m1", "llx": 80, "lly": 10, "width": 50, "height": 50},
        ]
        core = {"llx": 0, "lly": 0, "urx": 100, "ury": 100}
        
        violations = validator._check_bounds(placements, core)
        assert len(violations) == 1
        assert violations[0]["macro"] == "m1"
    
    def test_channel_check_valid(self, validator):
        """Test valid channel spacing."""
        placements = [
            {"macro_name": "m1", "llx": 0, "lly": 0, "width": 100, "height": 50, 
             "orientation": "R0", "group_id": "g1"},
            {"macro_name": "m2", "llx": 120, "lly": 0, "width": 100, "height": 50,
             "orientation": "R0", "group_id": "g1"},  # 20um gap
        ]
        
        violations = validator._check_channels(placements)
        assert len(violations) == 0
    
    def test_channel_check_insufficient(self, validator):
        """Test insufficient channel spacing detection."""
        placements = [
            {"macro_name": "m1", "llx": 0, "lly": 0, "width": 100, "height": 50,
             "orientation": "R0", "group_id": "g1"},
            {"macro_name": "m2", "llx": 110, "lly": 0, "width": 100, "height": 50,
             "orientation": "R0", "group_id": "g1"},  # Only 10um gap
        ]
        
        violations = validator._check_channels(placements)
        assert len(violations) == 1


class TestAllImports:
    """Test that all module imports work correctly."""
    
    def test_core_imports(self):
        """Test core module imports."""
        from core import StateManager, WorkflowState, ClaudeInterface, WorkflowEngine, Config
        
        assert StateManager is not None
        assert WorkflowState is not None
        assert ClaudeInterface is not None
        assert WorkflowEngine is not None
        assert Config is not None
    
    def test_agent_imports(self):
        """Test agent module imports."""
        from agents import (
            BaseAgent,
            ParserAgent,
            GrouperAgent,
            GroupPlacerAgent,
            MacroPlacerAgent,
            VisualizerAgent,
            ValidatorAgent,
            CriticAgent,
        )
        
        assert BaseAgent is not None
        assert ParserAgent is not None
        assert GrouperAgent is not None
        assert GroupPlacerAgent is not None
        assert MacroPlacerAgent is not None
        assert VisualizerAgent is not None
        assert ValidatorAgent is not None
        assert CriticAgent is not None
    
    def test_utils_imports(self):
        """Test utils module imports."""
        from utils import (
            boxes_overlap,
            point_in_box,
            box_distance,
            transform_point,
            transform_orientation,
            generate_tcl_script,
        )
        
        assert boxes_overlap is not None
        assert point_in_box is not None
        assert box_distance is not None
        assert transform_point is not None
        assert transform_orientation is not None
        assert generate_tcl_script is not None
