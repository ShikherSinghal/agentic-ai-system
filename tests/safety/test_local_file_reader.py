from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent.config import AgentConfig
from agent.tools import LocalFileReaderTool
from agent.types import ApprovalDecision, ApprovalRequest, ApprovalStatus


class AutoApproveManager:
    def __init__(self):
        self._requests: dict[str, ApprovalRequest] = {}

    def create_request(self, title, description, payload, risk_level):
        request = ApprovalRequest(
            title=title,
            description=description,
            payload=payload,
            risk_level=risk_level,
        )
        self._requests[str(request.id)] = request
        return request

    def await_decision(self, request_id, timeout_seconds=None):
        return ApprovalDecision(request_id=request_id, status=ApprovalStatus.APPROVED)

    def list_requests(self, status=None):
        return []


@pytest.fixture()
def tool(tmp_path: Path) -> LocalFileReaderTool:
    project_root = tmp_path
    safe_file = project_root / "notes.txt"
    safe_file.write_text("hello\nworld\n", encoding="utf-8")
    config = AgentConfig(project_root=project_root)
    manager = AutoApproveManager()
    return LocalFileReaderTool(approval_manager=manager, config=config)


def test_read_allowed_file(tool):
    content = tool.invoke({"relative_path": "notes.txt"})
    assert "hello" in content


def test_reject_outside_root(tool):
    with pytest.raises(PermissionError):
        tool.invoke({"relative_path": "../secret.txt"})


def test_reject_forbidden_extension(tool, tmp_path):
    forbidden = tmp_path / "data.bin"
    forbidden.write_bytes(os.urandom(32))
    with pytest.raises(PermissionError):
        tool.invoke({"relative_path": "data.bin"})
