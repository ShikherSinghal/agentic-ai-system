from __future__ import annotations

import os
import json
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_SYSTEM_COMMANDS: dict[str, list[str]] = {
    "open_chrome": ["powershell.exe", "-Command", "Start-Process", "chrome"],
    "launch_chrome": ["powershell.exe", "-Command", "Start-Process", "chrome"],
    "open_edge": ["powershell.exe", "-Command", "Start-Process", "msedge"],
    "open_file_explorer": ["powershell.exe", "-Command", "Start-Process", "explorer.exe"],
    "open_explorer": ["powershell.exe", "-Command", "Start-Process", "explorer.exe"],
    "launch_file_explorer": ["powershell.exe", "-Command", "Start-Process", "explorer.exe"],
    "open_start_menu": [
        "powershell.exe",
        "-Command",
        "$shell=New-Object -ComObject WScript.Shell; $shell.SendKeys('^{ESC}')",
    ],
    "start_menu": [
        "powershell.exe",
        "-Command",
        "$shell=New-Object -ComObject WScript.Shell; $shell.SendKeys('^{ESC}')",
    ],
    "open_start": [
        "powershell.exe",
        "-Command",
        "$shell=New-Object -ComObject WScript.Shell; $shell.SendKeys('^{ESC}')",
    ],
    "volume_up": [
        "powershell.exe",
        "-Command",
        "$shell=New-Object -ComObject WScript.Shell; $shell.SendKeys('{VOLUME_UP}')",
    ],
    "increase_volume": [
        "powershell.exe",
        "-Command",
        "$shell=New-Object -ComObject WScript.Shell; $shell.SendKeys('{VOLUME_UP}')",
    ],
    "volume_down": [
        "powershell.exe",
        "-Command",
        "$shell=New-Object -ComObject WScript.Shell; $shell.SendKeys('{VOLUME_DOWN}')",
    ],
    "decrease_volume": [
        "powershell.exe",
        "-Command",
        "$shell=New-Object -ComObject WScript.Shell; $shell.SendKeys('{VOLUME_DOWN}')",
    ],
    "mute_volume": [
        "powershell.exe",
        "-Command",
        "$shell=New-Object -ComObject WScript.Shell; $shell.SendKeys('{VOLUME_MUTE}')",
    ],
    "open_windows_settings": ["powershell.exe", "-Command", "Start-Process", "ms-settings:"],
    "open_settings": ["powershell.exe", "-Command", "Start-Process", "ms-settings:"],
}

DEFAULT_SHELL_COMMANDS: dict[str, list[str]] = {
    "list_workspace": ["bash", "-lc", "ls -lah"],
    "git_status": ["bash", "-lc", "git status --short"],
    "show_processes": ["bash", "-lc", "ps aux | head -n 20"],
}


@dataclass(frozen=True)
class AgentConfig:
    """Runtime configuration knobs for the agent."""

    project_root: Path
    llm_provider: str = "openai"
    llm_model: str = "gpt-4o-mini"
    temperature: float = 0.1
    max_tokens: int = 4096
    tavily_max_results: int = 5
    approval_timeout_seconds: int = 300
    allowed_file_suffixes: tuple[str, ...] = (
        ".txt",
        ".md",
        ".py",
        ".json",
        ".yaml",
        ".yml",
    )
    max_file_read_bytes: int = 64_000
    ollama_base_url: str | None = None
    system_commands: dict[str, list[str]] = field(default_factory=dict)
    shell_commands: dict[str, list[str]] = field(default_factory=dict)
    allow_raw_system_commands: bool = True
    allow_raw_shell_commands: bool = True

    @classmethod
    def from_env(cls, project_root: str | None = None) -> "AgentConfig":
        root = Path(project_root or Path.cwd()).resolve()

        provider = os.getenv("LLM_PROVIDER", cls.llm_provider).lower()
        default_model = "llama3.1" if provider == "ollama" else cls.llm_model
        model = os.getenv("LLM_MODEL", default_model)

        temperature = float(os.getenv("LLM_TEMPERATURE", str(cls.temperature)))
        max_tokens = int(os.getenv("LLM_MAX_TOKENS", str(cls.max_tokens)))
        tavily_max_results = int(os.getenv("TAVILY_MAX_RESULTS", str(cls.tavily_max_results)))
        approval_timeout_seconds = int(
            os.getenv("APPROVAL_TIMEOUT_SECONDS", str(cls.approval_timeout_seconds))
        )

        suffixes = os.getenv("ALLOWED_FILE_SUFFIXES")
        allowed_file_suffixes = (
            tuple(s.strip() for s in suffixes.split(",") if s.strip())
            if suffixes
            else cls.allowed_file_suffixes
        )

        max_file_read_bytes = int(os.getenv("MAX_FILE_READ_BYTES", str(cls.max_file_read_bytes)))
        ollama_base_url = os.getenv("OLLAMA_BASE_URL")

        commands_json = os.getenv("SYSTEM_COMMANDS_JSON")
        commands_file = os.getenv("SYSTEM_COMMANDS_FILE")
        system_commands: dict[str, list[str]] = {}
        if commands_json:
            try:
                system_commands = json.loads(commands_json)
            except json.JSONDecodeError as exc:  # pragma: no cover - configuration error
                raise ValueError(f"Invalid SYSTEM_COMMANDS_JSON: {exc}") from exc
        elif commands_file:
            path = Path(commands_file)
            if path.exists():
                system_commands = json.loads(path.read_text(encoding="utf-8"))

        system_commands = {k: list(v) for k, v in (system_commands or {}).items()}
        if not system_commands:
            system_commands = DEFAULT_SYSTEM_COMMANDS.copy()

        shell_cmds_json = os.getenv("SHELL_COMMANDS_JSON")
        shell_cmds_file = os.getenv("SHELL_COMMANDS_FILE")
        shell_commands: dict[str, list[str]] = {}
        if shell_cmds_json:
            try:
                shell_commands = json.loads(shell_cmds_json)
            except json.JSONDecodeError as exc:  # pragma: no cover - configuration error
                raise ValueError(f"Invalid SHELL_COMMANDS_JSON: {exc}") from exc
        elif shell_cmds_file:
            path = Path(shell_cmds_file)
            if path.exists():
                shell_commands = json.loads(path.read_text(encoding="utf-8"))

        shell_commands = {k: list(v) for k, v in (shell_commands or {}).items()}
        if not shell_commands:
            shell_commands = DEFAULT_SHELL_COMMANDS.copy()

        allow_raw_env = os.getenv("ALLOW_RAW_SYSTEM_COMMANDS")
        if allow_raw_env is None:
            allow_raw_system_commands = True
        else:
            allow_raw_system_commands = allow_raw_env.lower() in ("1", "true", "yes")

        allow_raw_shell_env = os.getenv("ALLOW_RAW_SHELL_COMMANDS")
        if allow_raw_shell_env is None:
            allow_raw_shell_commands = True
        else:
            allow_raw_shell_commands = allow_raw_shell_env.lower() in ("1", "true", "yes")

        return cls(
            project_root=root,
            llm_provider=provider,
            llm_model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            tavily_max_results=tavily_max_results,
            approval_timeout_seconds=approval_timeout_seconds,
            allowed_file_suffixes=allowed_file_suffixes,
            max_file_read_bytes=max_file_read_bytes,
            ollama_base_url=ollama_base_url,
            system_commands=system_commands,
            allow_raw_system_commands=allow_raw_system_commands,
             shell_commands=shell_commands,
             allow_raw_shell_commands=allow_raw_shell_commands,
        )
