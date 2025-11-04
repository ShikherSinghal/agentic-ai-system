from __future__ import annotations

import json
from typing import Any, Dict, List

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from .approval import ApprovalManager
from .config import AgentConfig
from .tools import build_default_tools


class SimpleAgentExecutor:
    """Minimal agent executor that orchestrates tool-calling chat models."""

    def __init__(
        self,
        llm: Any,
        tools,
        system_prompt: str,
        system_aliases: list[str],
        shell_aliases: list[str],
        allow_raw_system_commands: bool,
        allow_raw_shell_commands: bool,
        max_tool_loops: int = 5,
    ):
        self._llm = llm
        self._tools = {tool.name: tool for tool in tools}
        tool_list = ", ".join(self._tools.keys())
        system_aliases_text = ", ".join(system_aliases) if system_aliases else "none"
        shell_aliases_text = ", ".join(shell_aliases) if shell_aliases else "none"
        raw_system_note = (
            "Raw system commands are permitted after approval; provide the full command line in 'raw_command'."
            if allow_raw_system_commands
            else "Raw system commands are disabled; only use allowlisted aliases."
        )
        raw_shell_note = (
            "Raw shell commands are permitted after approval."
            if allow_raw_shell_commands
            else "Raw shell commands are disabled; only use allowlisted aliases."
        )
        tool_protocol = (
            f"Available tools: {tool_list or 'none'}.\n"
            "Always consider whether an allowlisted system command or shell command can address user requests. "
            f"System command aliases: {system_aliases_text}. {raw_system_note}\n"
            f"Shell command aliases: {shell_aliases_text}. {raw_shell_note}\n"
            "Map natural language requests to the closest available alias when possible. Examples:\n"
            "  - \"Open Chrome\" -> {\"action\": \"system_command\", \"args\": {\"command\": \"open_chrome\", \"context\": \"Launch Chrome browser\"}}\n"
            "  - \"Open Start Menu\" -> {\"action\": \"system_command\", \"args\": {\"command\": \"open_start_menu\", \"context\": \"Show Start Menu\"}}\n"
            "  - \"Open File Explorer\" -> {\"action\": \"system_command\", \"args\": {\"command\": \"open_file_explorer\", \"context\": \"Launch File Explorer\"}}\n"
            "  - \"List workspace\" -> {\"action\": \"restricted_shell_command\", \"args\": {\"command\": \"list_workspace\", \"context\": \"List project files\"}}\n"
            "If no alias fits and raw commands are allowed, respond with 'raw_command' containing the full command line.\n"
            "When you need to use a tool, respond strictly with JSON in the form "
            '{"action": "<tool_name>", "args": {...}}. For example, to open Chrome you might respond with '
            '{"action": "system_command", "args": {"command": "open_chrome", "context": "Launch Chrome for the user"}}.\n'
            'When you are ready to answer the user, respond with {"action": "final", "output": "..."} and keep the output concise.\n'
            "Tool outputs will be returned to you as human messages prefixed with 'Tool result'. "
            "Do not request tools that are unavailable."
        )
        self._system_prompt = f"{system_prompt}\n\n{tool_protocol}"
        self._max_tool_loops = max_tool_loops

    def invoke(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        user_input = inputs.get("input", "")
        history: List[BaseMessage] = inputs.get("chat_history", [])

        messages: List[BaseMessage] = [SystemMessage(content=self._system_prompt)]
        messages.extend(history)

        if (
            user_input
            and (not history or not isinstance(history[-1], HumanMessage) or history[-1].content != user_input)
        ):
            messages.append(HumanMessage(content=user_input))

        for _ in range(self._max_tool_loops):
            response: AIMessage = self._llm.invoke(messages)  # type: ignore[assignment]
            messages.append(response)

            action = self._parse_action(response)
            if action["action"] == "final":
                return {"output": action.get("output", ""), "raw": response.content}

            tool_name = action["action"]
            if tool_name not in self._tools:
                raise ValueError(f"Unknown tool requested: {tool_name}")

            tool = self._tools[tool_name]
            tool_args = action.get("args", {})
            try:
                result = tool.invoke(tool_args)
            except Exception as exc:  # noqa: BLE001
                result = f"Tool {tool_name} failed: {exc}"

            result_text = str(result)
            if len(result_text) > 2000:
                result_text = result_text[:2000] + "... [truncated]"
            messages.append(
                HumanMessage(content=f"Tool result ({tool_name}):\n{result_text}")
            )

        raise RuntimeError("Agent exceeded maximum tool loop iterations.")

    def _parse_action(self, response: AIMessage) -> Dict[str, Any]:
        content = response.content
        if isinstance(content, list):
            text = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        else:
            text = str(content)
        text = text.strip()
        if not text:
            raise ValueError("Agent returned empty response.")
        if not text.startswith("{"):
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1 and end > start:
                text = text[start : end + 1]
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            return {"action": "final", "output": text}

        if "action" not in payload:
            if "summary" in payload:
                return {"action": "final", "output": json.dumps(payload)}
            raise ValueError(f"Agent response missing 'action': {payload}")
        if payload["action"] != "final" and payload["action"] not in self._tools:
            raise ValueError(f"Agent requested unknown action {payload['action']}")
        return payload


def _build_llm(config: AgentConfig) -> Any:
    if config.llm_provider == "ollama":
        from langchain_community.chat_models import ChatOllama

        kwargs: Dict[str, Any] = {"model": config.llm_model, "temperature": config.temperature}
        if config.ollama_base_url:
            kwargs["base_url"] = config.ollama_base_url
        return ChatOllama(**kwargs)
    if config.llm_provider == "openai":
        return ChatOpenAI(
            model=config.llm_model,
            temperature=config.temperature,
            max_tokens=config.max_tokens,
        )
    raise ValueError(f"Unsupported llm provider: {config.llm_provider}")


def build_agent_executor(
    config: AgentConfig,
    approval_manager: ApprovalManager,
) -> SimpleAgentExecutor:
    """Constructs the LangChain agent executor with the default safe toolset."""

    tools = build_default_tools(approval_manager=approval_manager, config=config)

    system_prompt = (
        "You are a cautious AI assistant running in a controlled environment. "
        "You must stay within the provided tools and respect user approvals. "
        "Annotate your reasoning with clear, concise steps and never fabricate file contents."
    )

    llm = _build_llm(config)

    system_aliases = sorted(set(config.system_commands.keys()))
    shell_aliases = sorted(set(config.shell_commands.keys()))

    return SimpleAgentExecutor(
        llm=llm,
        tools=tools,
        system_prompt=system_prompt,
        system_aliases=system_aliases,
        shell_aliases=shell_aliases,
        allow_raw_system_commands=config.allow_raw_system_commands,
        allow_raw_shell_commands=config.allow_raw_shell_commands,
    )
