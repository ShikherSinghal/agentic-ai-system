from __future__ import annotations

import sys
from pathlib import Path

import pytest

from agent.config import AgentConfig
from agent.tools import ShellCommandTool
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
def shell_tool(tmp_path: Path) -> ShellCommandTool:
    config = AgentConfig(
        project_root=tmp_path,
        shell_commands={
            "list_python": [sys.executable, "-c", "print('ok')"],
        },
        allow_raw_shell_commands=False,
    )
    manager = AutoApproveManager()
    return ShellCommandTool(approval_manager=manager, config=config)


def test_shell_allowlisted_command(shell_tool: ShellCommandTool):
    result = shell_tool.invoke({"command": "list_python"})
    assert "ok" in result


def test_shell_alias_normalization(shell_tool: ShellCommandTool):
    result = shell_tool.invoke({"command": "List-Python"})
    assert "ok" in result


def test_shell_disallows_raw_when_disabled(shell_tool: ShellCommandTool):
    with pytest.raises(PermissionError):
        shell_tool.invoke({"raw_command": "echo hi"})


def test_shell_raw_when_enabled(tmp_path: Path, monkeypatch):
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
        shell_commands={},
        allow_raw_shell_commands=True,
    )
    manager = AutoApproveManager()
    tool = ShellCommandTool(approval_manager=manager, config=config)

    output = tool.invoke({"raw_command": "echo done"})
    assert "done" in output
    assert captured["kwargs"]["shell"] is True
    assert captured["kwargs"]["cwd"] == tmp_path
