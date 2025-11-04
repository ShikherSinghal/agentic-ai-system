from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

import pytest

from agent.approval import ApprovalManager
from agent.types import ApprovalStatus


def test_create_and_decide(tmp_path):
    manager = ApprovalManager(tmp_path / "approvals.json")

    request = manager.create_request(
        title="Read sensitive file",
        description="Inspect config",
        payload={"path": "config.yaml"},
        risk_level="high",
    )

    assert request.status == ApprovalStatus.PENDING
    assert isinstance(UUID(str(request.id)), UUID)

    decision = manager.record_decision(request.id, status=ApprovalStatus.APPROVED, reason="OK")
    assert decision.status == ApprovalStatus.APPROVED

    retrieved = manager.get_request(request.id)
    assert retrieved.status == ApprovalStatus.APPROVED
    assert retrieved.decision_reason == "OK"


def test_await_timeout(tmp_path):
    manager = ApprovalManager(tmp_path / "approvals.json")
    request = manager.create_request(
        title="Web search",
        description="Look up secrets",
        payload={},
        risk_level="medium",
    )

    with pytest.raises(TimeoutError):
        manager.await_decision(request.id, timeout_seconds=0.1)


def test_list_requests_filters(tmp_path):
    manager = ApprovalManager(tmp_path / "approvals.json")
    req1 = manager.create_request("Task1", "desc", {}, "low")
    req2 = manager.create_request("Task2", "desc", {}, "low")
    manager.record_decision(req2.id, status=ApprovalStatus.REJECTED, reason="Denied")

    pending = list(manager.list_requests(status=ApprovalStatus.PENDING))
    assert len(pending) == 1
    assert pending[0].id == req1.id
