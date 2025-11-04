#!/usr/bin/env python
"""Entrypoint to run the LangChain agent with optional approval UI."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
import time
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from langchain_core.messages import AIMessage, HumanMessage

from agent.agent_builder import build_agent_executor
from agent.approval import ApprovalManager
from agent.config import AgentConfig
from app import create_app


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the agentic AI system.")
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Location of the project on disk.",
    )
    parser.add_argument(
        "--ui-host",
        default="127.0.0.1",
        help="Host/IP for the Flask approval UI.",
    )
    parser.add_argument(
        "--ui-port",
        type=int,
        default=5001,
        help="Port for the Flask approval UI.",
    )
    parser.add_argument(
        "--disable-ui",
        action="store_true",
        help="Disable the Flask approval UI (for headless runs).",
    )
    parser.add_argument(
        "--ui-only",
        action="store_true",
        help="Serve only the approval UI and skip the interactive agent loop.",
    )
    return parser.parse_args()


def start_ui(app: Flask, host: str, port: int, *, daemon: bool = True) -> threading.Thread:
    def _run():
        app.run(host=host, port=port, use_reloader=False)

    thread = threading.Thread(target=_run, daemon=daemon)
    thread.start()
    return thread


def interactive_loop(agent_executor, history):
    print("Interactive session started. Type 'exit' to quit.")
    while True:
        try:
            user_input = input("You > ").strip()
        except EOFError:
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            break

        history.append(HumanMessage(content=user_input))
        try:
            result = agent_executor.invoke({"input": user_input, "chat_history": history})
        except Exception as exc:  # noqa: BLE001
            logging.exception("Agent call failed: %s", exc)
            print(f"[error] {exc}")
            history.pop()  # remove last human message on failure
            continue

        output = result.get("output") or ""
        print(f"Agent > {output}")
        history.append(AIMessage(content=output))


def main():
    args = parse_args()
    if args.disable_ui and args.ui_only:
        raise SystemExit("--disable-ui and --ui-only cannot be used together.")
    if args.ui_only:
        args.disable_ui = False

    load_dotenv(args.project_root / ".env")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )

    if not args.disable_ui:
        logging.getLogger("werkzeug").setLevel(logging.WARNING)

    config = AgentConfig.from_env(project_root=str(args.project_root))
    storage_path = config.project_root / "data" / "approvals.json"
    approval_manager = ApprovalManager(storage_path=storage_path)

    agent_executor = build_agent_executor(config=config, approval_manager=approval_manager)

    flask_thread = None
    if not args.disable_ui:
        app = create_app(approval_manager=approval_manager, config=config)
        flask_thread = start_ui(
            app,
            host=args.ui_host,
            port=args.ui_port,
            daemon=not args.ui_only,
        )
        logging.info("Approval UI running at http://%s:%s", args.ui_host, args.ui_port)

    if args.ui_only:
        try:
            while flask_thread and flask_thread.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            logging.info("Stopping Flask UI (Ctrl+C)")
        return

    history: list = []

    def shutdown(signum, frame):
        logging.info("Shutting down (signal %s)", signum)
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        interactive_loop(agent_executor, history)
    finally:
        if flask_thread and flask_thread.is_alive():
            logging.info("Stopping Flask thread...")


if __name__ == "__main__":
    main()
