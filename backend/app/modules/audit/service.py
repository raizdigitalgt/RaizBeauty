from fastapi import Request
from sqlalchemy import select

from app.core.security import digest
from app.modules.audit.models import AuditLog


def audit(
    db,
    request: Request | None,
    action: str,
    entity: str,
    *,
    actor=None,
    tenant=None,
    branch=None,
    record=None,
    result="success",
    details=None,
):
    db.add(
        AuditLog(
            actor_id=actor,
            tenant_id=tenant,
            branch_id=branch,
            action=action,
            entity=entity,
            record_id=record,
            result=result,
            details=details or {},
            source_hash=digest(request.client.host) if request and request.client else None,
            user_agent=request.headers.get("user-agent", "")[:250] if request else None,
        )
    )


def events(tenant_id=None):
    return (
        select(AuditLog)
        .where(AuditLog.tenant_id == tenant_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )


def event_view(event):
    return {
        field: getattr(event, field)
        for field in (
            "id",
            "created_at",
            "actor_id",
            "tenant_id",
            "branch_id",
            "action",
            "entity",
            "record_id",
            "result",
            "details",
        )
    }
