from __future__ import annotations

import sys
from pathlib import Path

import pytest

from agent.config import AgentConfig
from agent.tools import SystemCommandTool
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
def config(tmp_path: Path) -> AgentConfig:
    return AgentConfig(
        project_root=tmp_path,
        system_commands={
            "echo": [sys.executable, "-c", "print('test')"],
        },
        allow_raw_system_commands=False,
    )


def test_system_command_executes_allowlisted_command(config: AgentConfig):
    manager = AutoApproveManager()
    tool = SystemCommandTool(approval_manager=manager, config=config)

    output = tool.invoke({"command": "echo"})
    assert "test" in output


def test_system_command_rejects_disallowed_command(config: AgentConfig):
    manager = AutoApproveManager()
    tool = SystemCommandTool(approval_manager=manager, config=config)

    with pytest.raises(PermissionError):
        tool.invoke({"command": "not-allowed"})


def test_raw_command_requires_flag(config: AgentConfig):
    manager = AutoApproveManager()
    tool = SystemCommandTool(approval_manager=manager, config=config)
    with pytest.raises(PermissionError):
        tool.invoke({"raw_command": "echo hi"})


def test_raw_command_executes_when_enabled(tmp_path: Path, monkeypatch):
    captured = {}

    def fake_run(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs

        class Result:
            stdout = "done\n"

        return Result()

    monkeypatch.setattr("agent.tools.subprocess.run", fake_run)

    config = AgentConfig(
        project_root=tmp_path,
        system_commands={},
        allow_raw_system_commands=True,
    )
    manager = AutoApproveManager()
    tool = SystemCommandTool(approval_manager=manager, config=config)

    output = tool.invoke({"raw_command": "powershell.exe -Command \"Write-Output 'done'\""})
    assert "done" in output
    assert captured["kwargs"]["shell"] is True
