# Agentic AI System

This project demonstrates a safety-conscious agentic AI stack for Windows + WSL:

- **Provisioning scripts** to bootstrap Windows and WSL environments.
- **LangChain agent** with restricted toolset (safe web search + sandboxed local file read/write/delete + allowlisted system/shell commands).
- **Flask approval console** that requires a human to approve sensitive tool invocations.
- **Safety checklist and automated test recommendations** (`docs/safety-checklist.md`, `docs/test-plan.md`).
- **Auto-GPT/BabyAGI style loop** with explicit safety gates (`agent/autoloop.py`).

## Quick Start

1. **Install tooling**
   ```powershell
   # Elevated PowerShell on Windows
   .\scripts\install_windows_wsl.ps1 -Distro "Ubuntu-22.04"
   ```

   ```bash
   # Inside WSL
   ./scripts/install_wsl_requirements.sh
   ```

2. **Configure secrets**
   ```bash
   cp .env.example .env
   # Choose LLM provider/model, set API keys if needed.
   ```

3. **Run the agent with approval UI (inside WSL)**
   ```bash
   source .venv/bin/activate
   python scripts/run_agent.py
   ```
   Open http://127.0.0.1:5001 to approve or reject tool usage.

4. **Autonomous loop (opt-in)**
   ```bash
   python scripts/run_autoloop.py "Research the latest LangChain safety practices"
   ```
   Each run requests explicit approval before proceeding and at configurable intervals.

## Project Layout

- `agent/` – Core agent runtime, tools, configuration, and safety loop.
- `app/` – Flask approval UI.
- `scripts/` – Installation helper scripts and launchers.
- `docs/` – Installation + safety documentation.
- `tests/` – Placeholder for automated tests.

For deeper configuration and safety notes, visit `docs/`.

## Model & Search Providers

- **Free option (local):** Install [Ollama](https://ollama.com/download) on Windows, run `ollama pull llama3.1`, then set in `.env`:
  ```
  LLM_PROVIDER=ollama
  LLM_MODEL=llama3.1
  # If Ollama runs on Windows while the agent runs in WSL:
  # OLLAMA_BASE_URL=http://127.0.0.1:11434
  ```
- **OpenAI (paid):** Keep `LLM_PROVIDER=openai` and provide `OPENAI_API_KEY`.
- **Search:** The default Tavily tool needs `TAVILY_API_KEY`. To swap in a free search provider (e.g., DuckDuckGo), update `agent/tools.py` and reflect the change in `docs/safety-checklist.md`.
- **System automations:** Default allowlists cover common actions (open_chrome, open_file_explorer, open_start_menu, volume controls, Windows settings) and shell helpers (list_workspace, git_status, show_processes). You can override or extend them via `SYSTEM_COMMANDS_JSON` / `SHELL_COMMANDS_JSON`, for example:
  ```
  SYSTEM_COMMANDS_JSON='{"open_chrome":["powershell.exe","-Command","Start-Process","chrome"]}'
  SHELL_COMMANDS_JSON='{"list_workspace":["bash","-lc","ls -lah"]}'
  ```
  Each tool invocation requires explicit approval and only commands in the allowlist can run.
- **Raw commands (high risk):** Raw execution is enabled by default; the agent will surface the exact command line for approval. Set `ALLOW_RAW_SYSTEM_COMMANDS=false` / `ALLOW_RAW_SHELL_COMMANDS=false` in `.env` if you need to disable them.
