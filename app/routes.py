from __future__ import annotations

from uuid import UUID

from flask import Blueprint, abort, current_app, jsonify, render_template, request

from agent.types import ApprovalStatus


approval_bp = Blueprint("approval", __name__)


@approval_bp.get("/")
def index():
    return render_template("index.html")


@approval_bp.get("/api/approvals")
def list_approvals():
    manager = current_app.config["APPROVAL_MANAGER"]
    status_param = request.args.get("status")
    status = ApprovalStatus(status_param) if status_param else None
    approvals = [req.to_dict() for req in manager.list_requests(status=status)]
    approvals.sort(key=lambda item: item["created_at"], reverse=True)
    return jsonify({"approvals": approvals})


@approval_bp.post("/api/approvals/<request_id>")
def decide(request_id: str):
    data = request.get_json(force=True)
    decision = data.get("decision")
    reason = data.get("reason")

    try:
        decision_status = ApprovalStatus(decision)
    except ValueError:
        abort(400, description=f"Invalid decision value: {decision}")

    manager = current_app.config["APPROVAL_MANAGER"]
    try:
        result = manager.record_decision(UUID(request_id), status=decision_status, reason=reason)
    except KeyError as exc:
        abort(404, description=str(exc))

    return jsonify({"status": result.status.value, "reason": result.reason}), 200


def init_app(app):
    app.register_blueprint(approval_bp)
