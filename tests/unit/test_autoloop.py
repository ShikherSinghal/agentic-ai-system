from __future__ import annotations

import json
from uuid import UUID

from agent.autoloop import AutoLoopRunner, SafetyLimits
from agent.config import AgentConfig
from agent.types import ApprovalDecision, ApprovalRequest, ApprovalStatus


class DummyApprovalManager:
    def __init__(self):
        self.requests: dict[UUID, ApprovalRequest] = {}

    def create_request(self, title, description, payload, risk_level):
        request = ApprovalRequest(
            title=title,
            description=description,
            payload=payload,
            risk_level=risk_level,
        )
        self.requests[request.id] = request
        return request

    def await_decision(self, request_id, timeout_seconds=None):
        request = self.requests[request_id]
        request.status = ApprovalStatus.APPROVED
        return ApprovalDecision(request_id=request_id, status=ApprovalStatus.APPROVED)

    def list_requests(self, status=None):
        values = self.requests.values()
        if status:
            values = [req for req in values if req.status == status]
        return values


class StubAgentExecutor:
    def __init__(self):
        self.calls = 0

    def invoke(self, inputs):
        self.calls += 1
        suggested = ["Follow up item"] if self.calls == 1 else []
        return {
            "output": json.dumps(
                {
                    "summary": f"Completed task {self.calls}",
                    "suggested_tasks": suggested,
                }
            )
        }


def test_autoloop_runs_until_iteration_cap(tmp_path):
    config = AgentConfig(project_root=tmp_path)
    manager = DummyApprovalManager()
    executor = StubAgentExecutor()
    safety = SafetyLimits(max_iterations=2, approval_interval=5)

    runner = AutoLoopRunner(
        objective="Summarize repository",
        agent_executor=executor,
        approval_manager=manager,
        config=config,
        safety_limits=safety,
    )

    result = runner.run()

    assert result.iterations_run == 2
    assert result.completed_tasks
    assert "Completed task" in result.final_summary
