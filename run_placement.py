#!/usr/bin/env python3
"""
Multi-Agent Macro Placement Framework

A multi-agent system for automated chip macro placement using Claude CLI.

Usage:
    python run_placement.py --design bsg_chip \\
        --design-dir /path/to/design/data \\
        --output-dir /path/to/output

    # Resume from existing state
    python run_placement.py --design bsg_chip \\
        --output-dir /path/to/output \\
        --resume

Examples:
    # Run placement for bsg_chip design
    python run_placement.py \\
        --design bsg_chip \\
        --design-dir /home/fetzfs_projects/VLM_MP/sakundu/Github/vlm-mp-skills/run_test/data/replace_bsg_chip \\
        --output-dir ./output/bsg_chip_run1

    # Resume a previous run
    python run_placement.py \\
        --output-dir ./output/bsg_chip_run1 \\
        --resume
"""

import argparse
import logging
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from core.workflow_engine import WorkflowEngine
from core.config import Config
from core.state_manager import StateManager, WorkflowState


def setup_logging(level: str = "INFO", log_file: Path = None) -> None:
    """Configure logging for the framework."""
    log_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    
    handlers = [logging.StreamHandler()]
    if log_file:
        # Ensure the directory exists before creating log file
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file))
    
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format=log_format,
        handlers=handlers
    )


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Multi-Agent Macro Placement Framework",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    parser.add_argument(
        "--design",
        help="Design name (e.g., bsg_chip)"
    )
    
    parser.add_argument(
        "--design-dir",
        type=Path,
        help="Directory containing design input files (CSV files)"
    )
    
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Output directory for results"
    )
    
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).parent / "config" / "default_config.yaml",
        help="Configuration file path"
    )
    
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from existing state in output directory"
    )
    
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
        help="Logging level"
    )
    
    parser.add_argument(
        "--max-group-iter",
        type=int,
        help="Override max group iterations"
    )
    
    parser.add_argument(
        "--max-macro-iter",
        type=int,
        help="Override max macro iterations"
    )
    
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run without Claude CLI (simulated responses)"
    )
    
    args = parser.parse_args()
    
    # Validate arguments
    if not args.resume:
        if not args.design:
            parser.error("--design is required when not resuming")
        if not args.design_dir:
            parser.error("--design-dir is required when not resuming")
        if not args.design_dir.exists():
            parser.error(f"Design directory not found: {args.design_dir}")
    
    return args


def main() -> int:
    """Main entry point."""
    args = parse_args()
    
    # Setup logging
    log_file = args.output_dir / "placement.log" if args.output_dir else None
    setup_logging(args.log_level, log_file)
    
    logger = logging.getLogger(__name__)
    
    try:
        # Load configuration
        config = Config(args.config)
        
        # Apply command line overrides
        if args.max_group_iter:
            config.workflow.max_group_iterations = args.max_group_iter
        if args.max_macro_iter:
            config.workflow.max_macro_iterations = args.max_macro_iter
        
        if args.resume:
            # Resume from existing state
            logger.info(f"Resuming from {args.output_dir}")
            
            state_manager = StateManager(args.output_dir)
            design_name = state_manager.state.get("design_name", "unknown")
            design_dir = Path(state_manager.state.get("design_dir", "."))
            
            engine = WorkflowEngine(
                design_name=design_name,
                design_dir=design_dir,
                output_dir=args.output_dir,
                config=config,
                dry_run=args.dry_run
            )
            
            success = engine.resume()
        else:
            # Start new run
            logger.info(f"Starting placement for design: {args.design}")
            logger.info(f"Design directory: {args.design_dir}")
            logger.info(f"Output directory: {args.output_dir}")
            
            # Create output directory
            args.output_dir.mkdir(parents=True, exist_ok=True)
            
            # Initialize and run workflow
            engine = WorkflowEngine(
                design_name=args.design,
                design_dir=args.design_dir,
                output_dir=args.output_dir,
                config=config,
                dry_run=args.dry_run
            )
            
            success = engine.run()
        
        # Print summary
        status = engine.get_status()
        print("\n" + "=" * 60)
        print("PLACEMENT SUMMARY")
        print("=" * 60)
        print(f"Design:           {status.get('design_name', 'N/A')}")
        print(f"Final State:      {status.get('current_state', 'N/A')}")
        print(f"Group Iterations: {status.get('group_iteration', 0)}")
        print(f"Macro Iterations: {status.get('macro_iteration', 0)}")
        print(f"Total Actions:    {status.get('total_actions', 0)}")
        print("=" * 60)
        
        if success:
            print("\n✓ Macro placement completed successfully!")
            print(f"  Output: {args.output_dir / 'macro_placement.tcl'}")
            return 0
        else:
            print("\n✗ Macro placement failed. Check logs for details.")
            return 1
            
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        print("\n⚠ Placement interrupted. Run with --resume to continue.")
        return 130
    except Exception as e:
        logger.exception(f"Fatal error: {e}")
        print(f"\n✗ Fatal error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
