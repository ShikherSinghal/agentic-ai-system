from __future__ import annotations

from pathlib import Path

import pytest

from agent.config import AgentConfig
from agent.tools import LocalFileWriterTool
from agent.types import ApprovalDecision, ApprovalRequest, ApprovalStatus


class AutoApproveManager:
    def create_request(self, title, description, payload, risk_level):
        request = ApprovalRequest(
            title=title,
            description=description,
            payload=payload,
            risk_level=risk_level,
        )
        self._last_request = request
        return request

    def await_decision(self, request_id, timeout_seconds=None):
        return ApprovalDecision(request_id=request_id, status=ApprovalStatus.APPROVED)

    def list_requests(self, status=None):
        return []


@pytest.fixture()
def writer(tmp_path: Path) -> LocalFileWriterTool:
    config = AgentConfig(project_root=tmp_path)
    manager = AutoApproveManager()
    return LocalFileWriterTool(approval_manager=manager, config=config)


def test_write_new_file(writer: LocalFileWriterTool, tmp_path: Path):
    message = writer.invoke(
        {"relative_path": "notes/example.txt", "content": "hello", "overwrite": False}
    )
    assert "Wrote" in message
    assert (tmp_path / "notes" / "example.txt").read_text() == "hello"


def test_write_reject_existing_without_overwrite(writer: LocalFileWriterTool, tmp_path: Path):
    target = tmp_path / "notes.txt"
    target.write_text("existing")
    with pytest.raises(FileExistsError):
        writer.invoke({"relative_path": "notes.txt", "content": "new", "overwrite": False})


def test_write_reject_outside_root(writer: LocalFileWriterTool):
    with pytest.raises(PermissionError):
        writer.invoke({"relative_path": "../escape.txt", "content": "nope", "overwrite": True})
