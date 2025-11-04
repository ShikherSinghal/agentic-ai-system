from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional
from uuid import UUID, uuid4


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(slots=True)
class ApprovalRequest:
    """Represents an approval request for a potentially sensitive tool call."""

    title: str
    description: str
    payload: Dict[str, Any]
    risk_level: str
    created_at: datetime = field(default_factory=datetime.utcnow)
    id: UUID = field(default_factory=uuid4)
    status: ApprovalStatus = field(default=ApprovalStatus.PENDING)
    decided_at: Optional[datetime] = None
    decision_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": str(self.id),
            "title": self.title,
            "description": self.description,
            "payload": self.payload,
            "risk_level": self.risk_level,
            "created_at": self.created_at.isoformat(),
            "status": self.status.value,
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
            "decision_reason": self.decision_reason,
        }


@dataclass(slots=True)
class ApprovalDecision:
    request_id: UUID
    status: ApprovalStatus
    reason: Optional[str] = None
