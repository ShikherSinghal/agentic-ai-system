from __future__ import annotations

from flask import Flask

from agent.approval import ApprovalManager
from agent.config import AgentConfig


def create_app(approval_manager: ApprovalManager, config: AgentConfig) -> Flask:
    """Factory to create the Flask web application."""

    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["APPROVAL_MANAGER"] = approval_manager
    app.config["AGENT_CONFIG"] = config

    from . import routes

    routes.init_app(app)

    return app
