# Installation Guide

This project uses a dual-environment setup:

1. **Windows host provisioning:** Enables WSL, installs developer tooling, and prepares the workspace.
2. **WSL guest provisioning:** Installs Linux build dependencies and configures the Python environment that powers the agent.

All commands have been tested on Windows 11 Pro (23H2) + Ubuntu 22.04 (WSL2). They should work on Windows 10 (22H2) as long as you update to the latest WSL package.

---

## 1. Windows Host Preparation

> **Run the following from an elevated PowerShell terminal** (`Run as administrator`) located at the repo root.

```powershell
Set-Location <path-to>\agentic-ai-system
.\scripts\install_windows_wsl.ps1 -Distro "Ubuntu-22.04"
```

What the script does:

- Enables Windows capabilities `Microsoft-Windows-Subsystem-Linux` and `VirtualMachinePlatform` (idempotent).
- Updates winget sources (unless `-SkipWingetUpdates` is provided).
- Installs Git, Python 3.12, and Visual Studio Code via winget.
- Ensures WSL is installed/updated and defaulted to version 2.
- Optionally clones the repo when `-RepoUrl` is supplied.

**Manual verification commands** (optional):

```powershell
wsl --status
wsl --list --verbose
winget list Git.Git
python --version
```

If prompted for reboot during WSL feature installation, restart Windows and rerun the script.

---

## 2. WSL Guest Preparation

After Windows reboot (if required) and the first-run setup of the distro (username/password), open the Ubuntu terminal and execute:

```bash
cd ~/agentic-ai-system   # or your checkout location
chmod +x scripts/install_wsl_requirements.sh
./scripts/install_wsl_requirements.sh
```

What the script does:

- Updates `apt` and installs toolchain dependencies (`build-essential`, `python3`, `python3-venv`, `ripgrep`, etc.).
- Installs the Astral `uv` package manager (fast alternative to pip).
- Creates/updates the project Python virtual environment in `.venv`.
- Installs project dependencies when `requirements.lock` or `requirements.txt` exists.
- Generates `.env.example` scaffolding for API keys, LLM provider settings, and optional system/shell command allowlists (defaults cover Chrome/File Explorer/Start Menu/volume controls plus shell helpers, with raw commands enabled by default).

**Manual verification commands** (optional):

```bash
source .venv/bin/activate
python --version
uv pip list
```

---

## 3. Post-Install Sanity Checks

Run these from inside the WSL environment with the virtual environment activated.

```bash
python -m compileall .
pytest -q  # when tests are available
```

If everything succeeds, proceed to the development workflow documented in `README.md`.
