from __future__ import annotations

from pathlib import Path

import pytest

from agent.config import AgentConfig
from agent.tools import LocalFileDeleteTool
from agent.types import ApprovalDecision, ApprovalRequest, ApprovalStatus


class AutoApproveManager:
    def create_request(self, title, description, payload, risk_level):
        request = ApprovalRequest(
            title=title,
            description=description,
            payload=payload,
            risk_level=risk_level,
        )
        self._request = request
        return request

    def await_decision(self, request_id, timeout_seconds=None):
        return ApprovalDecision(request_id=request_id, status=ApprovalStatus.APPROVED)

    def list_requests(self, status=None):
        return []


@pytest.fixture()
def delete_tool(tmp_path: Path) -> LocalFileDeleteTool:
    sample = tmp_path / "notes.txt"
    sample.write_text("hello", encoding="utf-8")
    config = AgentConfig(project_root=tmp_path)
    manager = AutoApproveManager()
    return LocalFileDeleteTool(approval_manager=manager, config=config)


def test_delete_existing_file(delete_tool: LocalFileDeleteTool, tmp_path: Path):
    message = delete_tool.invoke({"relative_path": "notes.txt"})
    assert "Deleted" in message
    assert not (tmp_path / "notes.txt").exists()


def test_delete_missing_file_with_flag(delete_tool: LocalFileDeleteTool):
    msg = delete_tool.invoke({"relative_path": "missing.txt", "require_exists": False})
    assert "did not exist" in msg


def test_delete_disallowed_extension(delete_tool: LocalFileDeleteTool, tmp_path: Path):
    binary = tmp_path / "data.bin"
    binary.write_bytes(b"abc")
    with pytest.raises(PermissionError):
        delete_tool.invoke({"relative_path": "data.bin"})


def test_delete_path_escape(delete_tool: LocalFileDeleteTool):
    with pytest.raises(PermissionError):
        delete_tool.invoke({"relative_path": "../outside.txt"})
