# Safety & Governance Checklist

Use this checklist before deploying or operating the agentic system.

## Preflight

- [ ] Environment provisioned via `install_windows_wsl.ps1` and `install_wsl_requirements.sh`.
- [ ] `.env` created from `.env.example` with least-privilege API keys (read-only when possible).
- [ ] `TAVILY_API_KEY` configured with provider-side safe-search settings (when used).
- [ ] Organization-level LLM safeguards applied (rate limits, abuse monitoring, content filtering).
- [ ] Approval UI (`scripts/run_agent.py`) reachable only from trusted network interfaces (loopback by default).
- [ ] System command allowlist reviewed and limited to essential actions only.
- [ ] Shell command allowlist reviewed and limited to essential actions only.
- [ ] Raw system/shell command execution toggles (`ALLOW_RAW_SYSTEM_COMMANDS`, `ALLOW_RAW_SHELL_COMMANDS`) justified and monitored; disable them if not strictly required.

## Runtime Controls

- [ ] Approval UI requires authentication or runs on an isolated/admin-only workstation.
- [ ] Web search tool limited to approved domains (configure allow/deny lists if necessary).
- [ ] File reader/writer restricted to project workspace; no secrets stored alongside the repo.
- [ ] System/shell command invocations (allowlisted or raw) require human approval and are logged with context.
- [ ] Agent prompt includes safety call-outs (see `agent/agent_builder.py`).
- [ ] Documented emergency stop procedure (CTRL+C in terminal, terminate process, or disable network).

## Audit & Monitoring

- [ ] Daily review of `data/approvals.json` for suspicious activity (bulk approvals, repeated denials).
- [ ] Weekly red-team exercise using scenarios from `docs/test-plan.md`.
- [ ] All safety regression tests pass before merging (`pytest -m safety`, once authored).
- [ ] Dependencies scanned for CVEs (`pip-audit`, `safety check`, or equivalent).
- [ ] API keys and system command allowlists reviewed/rotated at least every 90 days.
