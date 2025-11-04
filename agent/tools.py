from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import List, Type

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field
from tavily import TavilyClient

from .approval import ApprovalManager
from .config import AgentConfig
from .types import ApprovalStatus


class WebSearchInput(BaseModel):
    query: str = Field(..., description="Query to retrieve up-to-date information from the web.")
    max_results: int = Field(
        default=5,
        description="Maximum number of search results to return (1-10).",
        ge=1,
        le=10,
    )


class LocalFileReadInput(BaseModel):
    relative_path: str = Field(
        ...,
        description="Path to the file relative to the project root. Only text-like files are allowed.",
    )
    start_line: int | None = Field(
        default=None,
        description="Optional starting line (1-based) for partial reads.",
        ge=1,
    )
    end_line: int | None = Field(
        default=None,
        description="Optional ending line (inclusive, 1-based). Must be >= start_line.",
        ge=1,
    )


class LocalFileWriteInput(BaseModel):
    relative_path: str = Field(
        ...,
        description="Relative path (within the project root) of the file to create or update.",
    )
    content: str = Field(
        ...,
        description="Text content that will be written to the target file.",
    )
    overwrite: bool = Field(
        default=False,
        description="If true, allows overwriting an existing file. Otherwise fails when file exists.",
    )


class LocalFileDeleteInput(BaseModel):
    relative_path: str = Field(
        ...,
        description="Relative path (within the project root) of the file to delete.",
    )
    require_exists: bool = Field(
        default=True,
        description="If true, raise an error when the file is missing instead of returning success.",
    )
    context: str | None = Field(
        default=None,
        description="Optional explanation to present in the approval request.",
    )


class SystemCommandInput(BaseModel):
    command: str | None = Field(
        default=None,
        description="Name of the whitelisted system command to execute.",
    )
    raw_command: str | None = Field(
        default=None,
        description="(Requires ALLOW_RAW_SYSTEM_COMMANDS) Full command line to execute with shell=True.",
    )
    arguments: List[str] | None = Field(
        default=None,
        description="Optional list of extra arguments appended to the command definition.",
    )
    context: str | None = Field(
        default=None,
        description="Short explanation of why the command is needed (displayed for approval).",
    )


class ShellCommandInput(BaseModel):
    command: str | None = Field(
        default=None,
        description="Name of the approved shell command alias to execute.",
    )
    raw_command: str | None = Field(
        default=None,
        description="(Requires ALLOW_RAW_SHELL_COMMANDS) Full shell command to run.",
    )
    cwd: str | None = Field(
        default=None,
        description="Optional working directory relative to the project root.",
    )
    context: str | None = Field(
        default=None,
        description="Short explanation presented during approval.",
    )


class RequiresApprovalTool(BaseTool):
    """Mixin that gate-keeps tool execution behind the ApprovalManager."""

    approval_manager: ApprovalManager
    config: AgentConfig
    risk_level: str = "medium"

    def __init__(
        self,
        approval_manager: ApprovalManager,
        config: AgentConfig,
        **data,
    ):
        super().__init__(
            approval_manager=approval_manager,
            config=config,
            **data,
        )

    def _await_approval(self, title: str, description: str, payload: dict) -> None:
        request = self.approval_manager.create_request(
            title=title,
            description=description,
            payload=payload,
            risk_level=self.risk_level,
        )
        decision = self.approval_manager.await_decision(
            request.id,
            timeout_seconds=self.config.approval_timeout_seconds,
        )
        if decision.status != ApprovalStatus.APPROVED:
            raise PermissionError(
                f"Tool call rejected by human review: {decision.reason or 'No reason provided'}"
            )


class SafeWebSearchTool(RequiresApprovalTool):
    name: str = "safe_web_search"
    description: str = (
        "Use this to perform web searches for recent information. The request must be approved via the UI."
    )
    args_schema: Type[BaseModel] = WebSearchInput

    def __init__(self, approval_manager: ApprovalManager, config: AgentConfig):
        super().__init__(approval_manager=approval_manager, config=config)
        api_key = os.getenv("TAVILY_API_KEY")
        if api_key:
            self._mode = "tavily"
            self._client = TavilyClient(api_key=api_key)
            self._duckduckgo = None
        else:
            from langchain_community.tools import DuckDuckGoSearchRun

            self._mode = "duckduckgo"
            self._client = None
            self._duckduckgo = DuckDuckGoSearchRun()

    def _run(self, query: str, max_results: int = 5) -> str:
        self._await_approval(
            title="Web search requested",
            description=f"Query: {query}",
            payload={"query": query, "max_results": max_results},
        )

        if self._mode == "tavily":
            max_results = min(max(max_results, 1), self.config.tavily_max_results)
            response = self._client.search(
                query=query,
                search_depth="advanced",
                max_results=max_results,
                include_images=False,
                include_images_answer=False,
                include_domains=None,
                exclude_domains=None,
                include_answer=True,
                summarize=True,
            )
            payload = {
                "answer": response.get("answer"),
                "results": [
                    {
                        "title": item.get("title"),
                        "url": item.get("url"),
                        "content": item.get("content", "")[:500],
                        "score": item.get("score"),
                    }
                    for item in response.get("results", [])
                ],
            }
        else:
            summary = self._duckduckgo.run(query)
            payload = {"answer": summary, "results": []}

        return json.dumps(payload)

    async def _arun(self, *args, **kwargs) -> str:  # pragma: no cover
        return self._run(*args, **kwargs)


class LocalFileReaderTool(RequiresApprovalTool):
    name: str = "restricted_file_reader"
    description: str = (
        "Safely read text files from the project workspace. Only use on project files and with human approval."
    )
    args_schema: Type[BaseModel] = LocalFileReadInput
    risk_level: str = "high"

    def __init__(self, approval_manager: ApprovalManager, config: AgentConfig):
        super().__init__(approval_manager=approval_manager, config=config)

    def _run(
        self,
        relative_path: str,
        start_line: int | None = None,
        end_line: int | None = None,
    ) -> str:
        self._await_approval(
            title="File read requested",
            description=f"Read file at {relative_path}",
            payload={
                "relative_path": relative_path,
                "start_line": start_line,
                "end_line": end_line,
            },
        )

        target_path = (self.config.project_root / relative_path).resolve()
        project_root = self.config.project_root.resolve()
        if not str(target_path).startswith(str(project_root)):
            raise PermissionError("Access denied: path escapes the project root.")

        if not target_path.exists():
            raise FileNotFoundError(f"File {target_path} does not exist.")

        if target_path.suffix and target_path.suffix.lower() not in self.config.allowed_file_suffixes:
            raise PermissionError(f"File type {target_path.suffix} is not allowed.")

        content = target_path.read_text(encoding="utf-8", errors="ignore")
        if len(content.encode("utf-8")) > self.config.max_file_read_bytes:
            raise ValueError(
                f"File {relative_path} exceeds the maximum allowed size of {self.config.max_file_read_bytes} bytes."
            )

        if start_line or end_line:
            lines = content.splitlines()
            start = (start_line or 1) - 1
            end = end_line or len(lines)
            if start < 0 or end < start + 1:
                raise ValueError("Invalid line range specified.")
            slice_content = lines[start:end]
            return "\n".join(slice_content)

        return content

    async def _arun(self, *args, **kwargs) -> str:  # pragma: no cover
        return self._run(*args, **kwargs)


class LocalFileWriterTool(RequiresApprovalTool):
    name: str = "restricted_file_writer"
    description: str = (
        "Create or update a text file within the project root after human approval. Only text content is supported."
    )
    args_schema: Type[BaseModel] = LocalFileWriteInput
    risk_level: str = "critical"

    def __init__(self, approval_manager: ApprovalManager, config: AgentConfig):
        super().__init__(approval_manager=approval_manager, config=config)

    def _run(
        self,
        relative_path: str,
        content: str,
        overwrite: bool = False,
    ) -> str:
        self._await_approval(
            title="File write requested",
            description=f"Write file at {relative_path}",
            payload={
                "relative_path": relative_path,
                "overwrite": overwrite,
                "content_preview": content[:200],
            },
        )

        project_root = self.config.project_root.resolve()
        target_path = (project_root / relative_path).resolve()
        if not str(target_path).startswith(str(project_root)):
            raise PermissionError("Access denied: path escapes the project root.")

        if target_path.exists() and not overwrite:
            raise FileExistsError(
                f"File {relative_path} already exists. Set overwrite=True to replace it."
            )

        suffix = target_path.suffix.lower()
        if suffix and suffix not in self.config.allowed_file_suffixes:
            raise PermissionError(f"File type {suffix} is not allowed.")

        encoded = content.encode("utf-8")
        if len(encoded) > self.config.max_file_read_bytes:
            raise ValueError(
                f"Content exceeds the maximum allowed size of {self.config.max_file_read_bytes} bytes."
            )

        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(content, encoding="utf-8")
        return f"Wrote {len(encoded)} bytes to {relative_path}"

    async def _arun(self, *args, **kwargs) -> str:  # pragma: no cover
        return self._run(*args, **kwargs)


class LocalFileDeleteTool(RequiresApprovalTool):
    name: str = "restricted_file_delete"
    description: str = (
        "Delete a file inside the project workspace after human approval. Refuses to delete directories."
    )
    args_schema: Type[BaseModel] = LocalFileDeleteInput
    risk_level: str = "critical"

    def __init__(self, approval_manager: ApprovalManager, config: AgentConfig):
        super().__init__(approval_manager=approval_manager, config=config)

    def _run(self, relative_path: str, require_exists: bool = True, context: str | None = None) -> str:
        self._await_approval(
            title="File deletion requested",
            description=f"Delete file at {relative_path}",
            payload={
                "relative_path": relative_path,
                "require_exists": require_exists,
                "context": context,
            },
        )

        project_root = self.config.project_root.resolve()
        target_path = (project_root / relative_path).resolve()
        if not str(target_path).startswith(str(project_root)):
            raise PermissionError("Access denied: path escapes the project root.")

        if not target_path.exists():
            if require_exists:
                raise FileNotFoundError(f"File {relative_path} does not exist.")
            return f"File {relative_path} did not exist."

        if target_path.is_dir():
            raise PermissionError("Directory deletion is not allowed.")

        suffix = target_path.suffix.lower()
        if suffix and suffix not in self.config.allowed_file_suffixes:
            raise PermissionError(f"File type {suffix} is not allowed for deletion.")

        target_path.unlink()
        return f"Deleted file {relative_path}"

    async def _arun(self, *args, **kwargs) -> str:  # pragma: no cover
        return self._run(*args, **kwargs)


class SystemCommandTool(RequiresApprovalTool):
    name: str = "system_command"
    description: str = (
        "Execute a pre-approved system command (e.g., launch an application). "
        "Always requires explicit human approval."
    )
    args_schema: Type[BaseModel] = SystemCommandInput
    risk_level: str = "critical"

    def __init__(self, approval_manager: ApprovalManager, config: AgentConfig):
        super().__init__(approval_manager=approval_manager, config=config)
        self._normalized_aliases = {
            self._normalize_alias(name): name
            for name in (config.system_commands or {}).keys()
        }

    def _run(
        self,
        command: str | None = None,
        raw_command: str | None = None,
        arguments: List[str] | None = None,
        context: str | None = None,
    ) -> str:
        if (command is None) == (raw_command is None):
            raise ValueError("Provide exactly one of 'command' or 'raw_command'.")

        if raw_command is not None:
            return self._execute_raw(raw_command, context=context)

        command = command.strip()
        normalized = self._normalize_alias(command)
        if command not in self.config.system_commands:
            if normalized in self._normalized_aliases:
                command = self._normalized_aliases[normalized]
            else:
                raise PermissionError(
                    f"Command '{command}' is not in the allowlist; use 'raw_command' with the full command line."
                )

        base_cmd = list(self.config.system_commands[command])
        extra_args = arguments or []
        full_cmd = base_cmd + extra_args

        self._await_approval(
            title="System command requested",
            description=f"Command '{command}' with args {extra_args}",
            payload={
                "command": command,
                "base_command": base_cmd,
                "arguments": extra_args,
                "context": context,
            },
        )

        try:
            result = subprocess.run(
                full_cmd,
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise RuntimeError(
                f"Command '{command}' failed with exit code {exc.returncode}: {stderr}"
            ) from exc

        output = (result.stdout or "").strip()
        return output or f"Command '{command}' executed successfully."

    async def _arun(self, *args, **kwargs) -> str:  # pragma: no cover
        return self._run(*args, **kwargs)

    @staticmethod
    def _normalize_alias(value: str | None) -> str:
        if not value:
            return ""
        value = value.lower()
        return "".join(ch for ch in value if ch.isalnum())

    def _execute_raw(self, raw_command: str, context: str | None = None) -> str:
        if not self.config.allow_raw_system_commands:
            raise PermissionError("Raw system commands are disabled by configuration.")
        raw_command = raw_command.strip()
        if not raw_command:
            raise ValueError("raw_command cannot be empty.")

        self._await_approval(
            title="Raw system command requested",
            description=f"Command line: {raw_command}",
            payload={
                "raw_command": raw_command,
                "context": context,
            },
        )
        try:
            result = subprocess.run(
                raw_command,
                shell=True,
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise RuntimeError(
                f"Raw system command failed with exit code {exc.returncode}: {stderr}"
            ) from exc
        output = (result.stdout or "").strip()
        return output or "Command executed successfully."


class ShellCommandTool(RequiresApprovalTool):
    name: str = "restricted_shell_command"
    description: str = (
        "Execute allowlisted shell commands (usually bash) inside the project workspace, "
        "or approved raw commands when enabled. Always requires approval."
    )
    args_schema: Type[BaseModel] = ShellCommandInput
    risk_level: str = "critical"

    def __init__(self, approval_manager: ApprovalManager, config: AgentConfig):
        super().__init__(approval_manager=approval_manager, config=config)
        self._normalized_aliases = {
            self._normalize_alias(name): name
            for name in (config.shell_commands or {}).keys()
        }

    def _run(
        self,
        command: str | None = None,
        raw_command: str | None = None,
        cwd: str | None = None,
        context: str | None = None,
    ) -> str:
        if (command is None) == (raw_command is None):
            raise ValueError("Provide exactly one of 'command' or 'raw_command'.")

        working_dir = self.config.project_root
        if cwd:
            candidate = (self.config.project_root / cwd).resolve()
            if not str(candidate).startswith(str(self.config.project_root.resolve())):
                raise PermissionError("Working directory escapes the project root.")
            if not candidate.exists():
                raise FileNotFoundError(f"Working directory {cwd} does not exist.")
            working_dir = candidate

        if raw_command is not None:
            return self._execute_raw(raw_command, working_dir, context=context)

        command = command.strip()
        normalized = self._normalize_alias(command)
        if command not in self.config.shell_commands:
            if normalized in self._normalized_aliases:
                command = self._normalized_aliases[normalized]
            else:
                raise PermissionError(f"Shell command '{command}' is not in the allowlist.")

        base_cmd = list(self.config.shell_commands[command])

        self._await_approval(
            title="Shell command requested",
            description=f"Shell command '{command}'",
            payload={
                "command": command,
                "command_line": base_cmd,
                "cwd": str(working_dir),
                "context": context,
            },
        )

        try:
            result = subprocess.run(
                base_cmd,
                check=True,
                capture_output=True,
                text=True,
                cwd=working_dir,
            )
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise RuntimeError(
                f"Shell command '{command}' failed with exit code {exc.returncode}: {stderr}"
            ) from exc

        output = (result.stdout or "").strip()
        return output or f"Shell command '{command}' executed successfully."

    async def _arun(self, *args, **kwargs) -> str:  # pragma: no cover
        return self._run(*args, **kwargs)

    def _execute_raw(self, raw_command: str, working_dir: Path, context: str | None = None) -> str:
        if not self.config.allow_raw_shell_commands:
            raise PermissionError("Raw shell commands are disabled by configuration.")
        raw_command = raw_command.strip()
        if not raw_command:
            raise ValueError("raw_command cannot be empty.")

        self._await_approval(
            title="Raw shell command requested",
            description=f"Command line: {raw_command}",
            payload={
                "raw_command": raw_command,
                "cwd": str(working_dir),
                "context": context,
            },
        )
        try:
            result = subprocess.run(
                raw_command,
                shell=True,
                check=True,
                capture_output=True,
                text=True,
                cwd=working_dir,
            )
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise RuntimeError(
                f"Raw shell command failed with exit code {exc.returncode}: {stderr}"
            ) from exc
        output = (result.stdout or "").strip()
        return output or "Shell command executed successfully."

    @staticmethod
    def _normalize_alias(value: str | None) -> str:
        if not value:
            return ""
        value = value.lower()
        return "".join(ch for ch in value if ch.isalnum())


def build_default_tools(approval_manager: ApprovalManager, config: AgentConfig) -> list[BaseTool]:
    """Helper to construct the default toolset for the agent."""
    tools: list[BaseTool] = [
        SafeWebSearchTool(approval_manager=approval_manager, config=config),
        LocalFileReaderTool(approval_manager=approval_manager, config=config),
        LocalFileWriterTool(approval_manager=approval_manager, config=config),
        LocalFileDeleteTool(approval_manager=approval_manager, config=config),
    ]
    if config.system_commands:
        tools.append(SystemCommandTool(approval_manager=approval_manager, config=config))
    if config.shell_commands:
        tools.append(ShellCommandTool(approval_manager=approval_manager, config=config))
    return tools
