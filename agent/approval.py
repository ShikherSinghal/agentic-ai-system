from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, Optional
from uuid import UUID

from .types import ApprovalDecision, ApprovalRequest, ApprovalStatus


class ApprovalManager:
    """Thread-safe approval workflow shared between the agent runtime and the Flask UI."""

    def __init__(self, storage_path: Path):
        self._storage_path = storage_path
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._requests: Dict[UUID, ApprovalRequest] = {}
        self._load()

    # --------------------------------------------------------------------- #
    # Internal persistence helpers
    # --------------------------------------------------------------------- #
    def _load(self) -> None:
        if not self._storage_path.exists():
            return
        with self._storage_path.open("r", encoding="utf-8") as handle:
            raw_items = json.load(handle)
        for item in raw_items:
            request = ApprovalRequest(
                title=item["title"],
                description=item["description"],
                payload=item.get("payload", {}),
                risk_level=item.get("risk_level", "low"),
            )
            # Restore metadata
            request.id = UUID(item["id"])
            request.status = ApprovalStatus(item["status"])
            if item.get("created_at"):
                request.created_at = datetime.fromisoformat(item["created_at"])
            if item.get("decided_at"):
                request.decided_at = datetime.fromisoformat(item["decided_at"])
            if item.get("decision_reason"):
                request.decision_reason = item["decision_reason"]
            self._requests[request.id] = request

    def _persist(self) -> None:
        serialized = [req.to_dict() for req in self._requests.values()]
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        with self._storage_path.open("w", encoding="utf-8") as handle:
            json.dump(serialized, handle, indent=2)

    # --------------------------------------------------------------------- #
    # CRUD operations
    # --------------------------------------------------------------------- #
    def create_request(
        self,
        title: str,
        description: str,
        payload: dict,
        risk_level: str = "medium",
    ) -> ApprovalRequest:
        request = ApprovalRequest(
            title=title,
            description=description,
            payload=payload,
            risk_level=risk_level,
        )
        with self._condition:
            self._requests[request.id] = request
            self._persist()
            self._condition.notify_all()
        return request

    def list_requests(
        self, status: Optional[ApprovalStatus] = None
    ) -> Iterable[ApprovalRequest]:
        with self._lock:
            for req in self._requests.values():
                if status and req.status != status:
                    continue
                yield req

    def get_request(self, request_id: UUID) -> ApprovalRequest:
        with self._lock:
            request = self._requests.get(request_id)
            if not request:
                raise KeyError(f"Unknown approval request {request_id}")
            return request

    def record_decision(
        self,
        request_id: UUID,
        status: ApprovalStatus,
        reason: Optional[str] = None,
    ) -> ApprovalDecision:
        with self._condition:
            request = self._requests.get(request_id)
            if not request:
                raise KeyError(f"Unknown approval request {request_id}")
            request.status = status
            request.decision_reason = reason
            request.decided_at = datetime.utcnow()
            self._persist()
            self._condition.notify_all()
            return ApprovalDecision(request_id=request_id, status=status, reason=reason)

    def await_decision(
        self,
        request_id: UUID,
        timeout_seconds: Optional[float] = None,
    ) -> ApprovalDecision:
        with self._condition:
            request = self._requests.get(request_id)
            if not request:
                raise KeyError(f"Unknown approval request {request_id}")

            if request.status != ApprovalStatus.PENDING:
                return ApprovalDecision(
                    request_id=request_id,
                    status=request.status,
                    reason=request.decision_reason,
                )

            if not self._condition.wait_for(
                lambda: self._requests[request_id].status != ApprovalStatus.PENDING,
                timeout=timeout_seconds,
            ):
                raise TimeoutError(
                    f"Approval decision timed out after {timeout_seconds} seconds."
                )

            updated = self._requests[request_id]
            return ApprovalDecision(
                request_id=request_id,
                status=updated.status,
                reason=updated.decision_reason,
            )
