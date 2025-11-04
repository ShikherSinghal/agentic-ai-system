#!/usr/bin/env python
"""Run the autonomous loop controller with safety gates."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from dotenv import load_dotenv

from agent import AgentConfig, AutoLoopRunner, SafetyLimits, build_agent_executor
from agent.approval import ApprovalManager
from app import create_app

try:
    from .run_agent import start_ui  # type: ignore[relative-beyond-top-level]
except ImportError:
    from run_agent import start_ui  # fallback when executed as a script


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the automated BabyAGI-style loop.")
    parser.add_argument("objective", type=str, help="High-level objective for the agent.")
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=6,
        help="Maximum number of iterations before the loop stops.",
    )
    parser.add_argument(
        "--approval-interval",
        type=int,
        default=2,
        help="Request human approval every N iterations.",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Location of the project on disk.",
    )
    parser.add_argument(
        "--ui-port",
        type=int,
        default=5001,
        help="Port for the approval UI.",
    )
    parser.add_argument(
        "--disable-ui",
        action="store_true",
        help="Run without starting the Flask approval UI.",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    load_dotenv(args.project_root / ".env")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )

    config = AgentConfig.from_env(project_root=str(args.project_root))
    safety = SafetyLimits(
        max_iterations=args.max_iterations,
        approval_interval=args.approval_interval,
    )
    approval_manager = ApprovalManager(config.project_root / "data" / "approvals.json")
    agent_executor = build_agent_executor(config=config, approval_manager=approval_manager)

    if not args.disable_ui:
        app = create_app(approval_manager=approval_manager, config=config)
        start_ui(app, host="127.0.0.1", port=args.ui_port)

    controller = AutoLoopRunner(
        objective=args.objective,
        agent_executor=agent_executor,
        approval_manager=approval_manager,
        config=config,
        safety_limits=safety,
    )

    result = controller.run()

    print("\n=== Auto Loop Report ===")
    print(f"Objective: {result.objective}")
    print(f"Iterations: {result.iterations_run}")
    print("Completed tasks:")
    for idx, summary in enumerate(result.completed_tasks, start=1):
        print(f"  {idx}. {summary}")
    print(f"Final summary:\n{result.final_summary}")
    print(f"Stopped because: {result.halted_reason}")


if __name__ == "__main__":
    main()
