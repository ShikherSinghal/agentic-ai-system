from __future__ import annotations

import json
import logging
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, List, Optional
from langchain_core.messages import AIMessage, HumanMessage

from .approval import ApprovalManager
from .config import AgentConfig
from .types import ApprovalStatus

logger = logging.getLogger(__name__)


@dataclass
class SafetyLimits:
    max_iterations: int = 8
    max_pending_approvals: int = 3
    max_consecutive_failures: int = 2
    approval_interval: int = 3  # request human confirmation every N iterations
    max_new_tasks_per_iteration: int = 3


@dataclass
class Task:
    description: str
    priority: int = 1


@dataclass
class AutoLoopResult:
    objective: str
    completed_tasks: List[str] = field(default_factory=list)
    final_summary: Optional[str] = None
    iterations_run: int = 0
    halted_reason: Optional[str] = None


class AutoLoopRunner:
    """Auto-GPT/BabyAGI inspired controller around the base agent executor."""

    def __init__(
        self,
        objective: str,
        agent_executor: Any,
        approval_manager: ApprovalManager,
        config: AgentConfig,
        safety_limits: SafetyLimits | None = None,
    ):
        if not objective.strip():
            raise ValueError("Objective must be a non-empty string.")

        self.objective = objective.strip()
        self.agent_executor = agent_executor
        self.approval_manager = approval_manager
        self.config = config
        self.safety = safety_limits or SafetyLimits()
        self._history: List = []
        self._tasks: Deque[Task] = deque([Task(description=self.objective)])

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def run(self) -> AutoLoopResult:
        logger.info("Starting auto loop for objective: %s", self.objective)
        self._require_initial_approval()

        result = AutoLoopResult(objective=self.objective)
        consecutive_failures = 0

        while self._tasks and result.iterations_run < self.safety.max_iterations:
            self._enforce_pending_approval_limit()

            current_task = self._tasks.popleft()
            logger.info("Executing task (%s): %s", current_task.priority, current_task.description)

            if self._needs_periodic_approval(result.iterations_run):
                if not self._request_iteration_approval(current_task.description):
                    result.halted_reason = "Iteration approval denied."
                    break

            summary, new_tasks = self._execute_task(current_task.description)

            if summary:
                result.completed_tasks.append(summary)
                consecutive_failures = 0
            else:
                consecutive_failures += 1
                logger.warning("Iteration yielded empty summary (failure %s).", consecutive_failures)
                if consecutive_failures > self.safety.max_consecutive_failures:
                    result.halted_reason = "Exceeded failure threshold."
                    break

            self._schedule_new_tasks(new_tasks)
            result.iterations_run += 1

        if not result.halted_reason:
            result.halted_reason = "Max iterations reached" if self._tasks else "Task queue drained"

        result.final_summary = self._generate_summary(result.completed_tasks)
        return result

    # ------------------------------------------------------------------ #
    # Core helpers
    # ------------------------------------------------------------------ #
    def _execute_task(self, task_description: str) -> tuple[str, list[str]]:
        prompt = (
            "You are operating inside an autonomous research loop.\n"
            f"High-level objective: {self.objective}\n"
            f"Current task: {task_description}\n"
            "Instructions:\n"
            "  - Execute the task using the available tools when necessary.\n"
            "  - Respond in JSON with keys 'summary' (string) and 'suggested_tasks' (list of strings).\n"
            "  - Keep summaries terse (<= 3 sentences).\n"
            "  - Only suggest follow-up tasks that are essential.\n"
        )

        self._history.append(HumanMessage(content=prompt))

        try:
            response = self.agent_executor.invoke(
                {
                    "input": prompt,
                    "chat_history": self._history,
                }
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Agent execution failed: %s", exc)
            self._history.pop()  # remove human message we just added
            return "", []

        output = response.get("output", "").strip()
        self._history.append(AIMessage(content=output))

        summary, new_tasks = self._parse_agent_output(output)
        return summary, new_tasks

    def _parse_agent_output(self, output: str) -> tuple[str, list[str]]:
        try:
            payload = json.loads(output)
            summary = str(payload.get("summary", "")).strip()
            suggested = payload.get("suggested_tasks", [])
            if not isinstance(suggested, list):
                raise ValueError("suggested_tasks must be a list.")
            clean_suggested = [str(task).strip() for task in suggested if str(task).strip()]
            return summary, clean_suggested[: self.safety.max_new_tasks_per_iteration]
        except (json.JSONDecodeError, ValueError) as exc:
            logger.warning("Failed to parse agent output as JSON: %s", exc)
            return output, []

    def _schedule_new_tasks(self, tasks: list[str]) -> None:
        existing = {task.description for task in self._tasks}
        for idx, description in enumerate(tasks, start=1):
            if not description or description in existing:
                continue
            self._tasks.append(Task(description=description, priority=idx))
            existing.add(description)

    def _generate_summary(self, completed_tasks: list[str]) -> str:
        if not completed_tasks:
            return "No tasks completed."
        joined = "\n".join(f"- {item}" for item in completed_tasks)
        return f"Objective: {self.objective}\nCompleted:\n{joined}"

    # ------------------------------------------------------------------ #
    # Safety enforcement
    # ------------------------------------------------------------------ #
    def _require_initial_approval(self) -> None:
        request = self.approval_manager.create_request(
            title="Start autonomous loop",
            description=f"Objective: {self.objective}",
            payload={"objective": self.objective, "max_iterations": self.safety.max_iterations},
            risk_level="critical",
        )
        decision = self.approval_manager.await_decision(
            request.id,
            timeout_seconds=self.config.approval_timeout_seconds,
        )
        if decision.status != ApprovalStatus.APPROVED:
            raise PermissionError("Autonomous loop start denied by reviewer.")

    def _needs_periodic_approval(self, iterations_run: int) -> bool:
        return (
            self.safety.approval_interval > 0
            and iterations_run > 0
            and iterations_run % self.safety.approval_interval == 0
        )

    def _request_iteration_approval(self, upcoming_task: str) -> bool:
        request = self.approval_manager.create_request(
            title="Continue autonomous loop",
            description=f"Next task: {upcoming_task}",
            payload={"next_task": upcoming_task},
            risk_level="high",
        )
        decision = self.approval_manager.await_decision(
            request.id,
            timeout_seconds=self.config.approval_timeout_seconds,
        )
        return decision.status == ApprovalStatus.APPROVED

    def _enforce_pending_approval_limit(self) -> None:
        pending = list(self.approval_manager.list_requests(status=ApprovalStatus.PENDING))
        if len(pending) > self.safety.max_pending_approvals:
            raise RuntimeError(
                f"Too many pending approvals ({len(pending)}). Resolve them before continuing."
            )
