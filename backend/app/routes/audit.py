from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog, User
from app.schemas.report import AuditLogOut
from app.services.auth_service import get_current_user


router = APIRouter(prefix="/api/v1/audit-logs", tags=["Audit Trail"])


@router.get(
    "",
    response_model=list[AuditLogOut],
    summary="List immutable audit log records scoped to current user (or all for admin)",
)
def list_audit_logs(
    action: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.action != "TOKEN_REVOKED")
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
    )
    if current_user.role.lower() != "admin":
        stmt = stmt.where(AuditLog.user_id == current_user.id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)

    rows = list(db.scalars(stmt).all())
    return [AuditLogOut.model_validate(r) for r in rows]
