from typing import Any
from sqlalchemy.orm import Session

from app.models import AuditLog


SENSITIVE_METADATA_KEYS = {
    "password",
    "password_hash",
    "current_password",
    "new_password",
    "token",
    "access_token",
    "csrf_token",
    "secret",
    "secret_key",
    "auth_secret",
    "api_key",
    "gemini_api_key",
    "extracted_text",
    "file_data",
}


def sanitize_audit_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip sensitive keys recursively before persisting structured audit metadata."""
    if not metadata:
        return None
    cleaned: dict[str, Any] = {}
    for key, val in metadata.items():
        if str(key).lower() in SENSITIVE_METADATA_KEYS:
            cleaned[str(key)] = "[REDACTED]"
        elif isinstance(val, dict):
            cleaned[str(key)] = sanitize_audit_metadata(val)
        elif isinstance(val, str) and len(val) > 500:
            cleaned[str(key)] = val[:500] + "..."
        else:
            cleaned[str(key)] = val
    return cleaned


def record_audit_event(
    db: Session,
    *,
    user_id: int | None,
    action: str,
    resource_type: str,
    resource_id: int | None = None,
    details: str | None = None,
    outcome: str = "success",
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Centralized audit log writer enforcing non-secret metadata and consistent outcome tracking."""
    entry = AuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details,
        outcome=outcome if outcome in {"success", "failure", "denied"} else "success",
        metadata_json=sanitize_audit_metadata(metadata),
    )
    db.add(entry)
    return entry
