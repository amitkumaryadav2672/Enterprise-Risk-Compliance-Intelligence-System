import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
import time
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AuditLog, Document, User


SESSION_COOKIE_NAME = "eris_session"
CSRF_COOKIE_NAME = "eris_csrf"
PBKDF2_ITERATIONS = 310_000
SAFE_HTTP_METHODS = {"GET", "HEAD", "OPTIONS"}


def clear_rate_limit_cache() -> None:
    """Kept for test fixture compatibility; rate limiting is persisted in PostgreSQL."""
    return None


def _rate_limit_key(email: str, request: Request) -> str:
    client_ip = request.client.host if request.client else "unknown"
    ip_hash = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()[:12]
    return f"{email.strip().lower()}::{ip_hash}"


def check_login_rate_limit(email: str, request: Request, db: Session) -> None:
    """Reject login attempts when too many recent failures occurred in DB."""
    settings = get_settings()
    key = _rate_limit_key(email, request)
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.login_lockout_seconds)

    last_success = db.scalar(
        select(func.max(AuditLog.created_at)).where(
            AuditLog.action == "USER_LOGIN",
            AuditLog.details == f"User {email.strip().lower()} signed in",
        )
    )
    if last_success is not None:
        if last_success.tzinfo is None:
            last_success = last_success.replace(tzinfo=timezone.utc)
        if last_success > cutoff:
            cutoff = last_success

    failed_count = int(
        db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.action == "LOGIN_FAILED",
                AuditLog.details == key,
                AuditLog.created_at > cutoff,
            )
        )
        or 0
    )
    if failed_count >= settings.max_login_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please wait a few minutes and try again.",
        )


def record_failed_login(
    email: str,
    request: Request,
    db: Session,
    user_id: int | None = None,
) -> None:
    """Persist failed login attempt in audit_logs for serverless-safe brute-force protection."""
    key = _rate_limit_key(email, request)
    db.add(
        AuditLog(
            user_id=user_id,
            action="LOGIN_FAILED",
            resource_type="auth",
            resource_id=user_id,
            details=key,
        )
    )
    db.commit()


def hash_password(password: str, salt: str | None = None) -> str:
    """Hash password with PBKDF2-HMAC-SHA256 using 310,000 iterations and a unique salt."""
    used_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        used_salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${used_salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify plaintext password against stored PBKDF2 hash (supports current and legacy format)."""
    parts = stored_hash.split("$")
    if len(parts) == 4 and parts[0] == "pbkdf2_sha256":
        try:
            iterations = int(parts[1])
        except ValueError:
            return False
        salt, expected = parts[2], parts[3]
        candidate = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        ).hex()
        return hmac.compare_digest(candidate, expected)

    if len(parts) == 2:
        salt, expected = parts
        candidate = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            120_000,
        ).hex()
        return hmac.compare_digest(candidate, expected)

    return False


def create_access_token(user: User, ttl_seconds: int | None = None) -> tuple[str, int]:
    """Create a signed HMAC-SHA256 session token and return (token, ttl_seconds)."""
    settings = get_settings()
    ttl = ttl_seconds or settings.access_token_ttl_seconds
    now = int(time.time())
    payload = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "jti": secrets.token_hex(12),
        "iat": now,
        "exp": now + ttl,
    }
    encoded_payload = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    secret = settings.effective_auth_secret.encode("utf-8")
    sig = hmac.new(secret, encoded_payload.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded_payload}.{sig}", ttl


def decode_access_token(token: str) -> dict:
    """Validate token signature and expiration."""
    if "." not in token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        )
    encoded_payload, sig = token.split(".", 1)
    secret = get_settings().effective_auth_secret.encode("utf-8")
    expected_sig = hmac.new(secret, encoded_payload.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        )
    try:
        payload = json.loads(
            base64.urlsafe_b64decode(encoded_payload.encode("ascii")).decode("utf-8")
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token.",
        ) from exc
    if payload.get("exp", 0) < int(time.time()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        )
    return payload


def extract_request_token(request: Request) -> tuple[str | None, bool]:
    """Return (raw_token, via_cookie) from Authorization header or HttpOnly session cookie."""
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1].strip(), False
    if SESSION_COOKIE_NAME in request.cookies:
        return request.cookies.get(SESSION_COOKIE_NAME), True
    return None, False


def revoke_token_jti(db: Session, user_id: int, jti: str | None) -> None:
    """Record a revoked token JTI in audit_logs so logged-out tokens are rejected."""
    if not jti:
        return
    exists = db.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "TOKEN_REVOKED",
            AuditLog.details == jti,
        )
    )
    if exists is None:
        db.add(
            AuditLog(
                user_id=user_id,
                action="TOKEN_REVOKED",
                resource_type="auth_token",
                resource_id=user_id,
                details=jti,
            )
        )


def set_auth_cookies(response: Response, token: str, csrf_token: str, max_age: int) -> None:
    """Set HttpOnly session cookie and double-submit CSRF cookie."""
    settings = get_settings()
    is_prod = settings.is_production
    samesite_policy = "none" if is_prod else "lax"

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=is_prod,
        samesite=samesite_policy,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=is_prod,
        samesite=samesite_policy,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    """Clear session and CSRF cookies on logout."""
    settings = get_settings()
    is_prod = settings.is_production
    samesite_policy = "none" if is_prod else "lax"
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=is_prod,
        samesite=samesite_policy,
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        httponly=False,
        secure=is_prod,
        samesite=samesite_policy,
    )


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Authenticate request via Bearer token or HttpOnly cookie, verifying CSRF and revocation."""
    token, via_cookie = extract_request_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if via_cookie and request.method.upper() not in SAFE_HTTP_METHODS:
        csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
        csrf_header = request.headers.get("X-CSRF-Token", "")
        if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF validation failed.",
            )

    claims = decode_access_token(token)
    jti = claims.get("jti")
    if jti:
        revoked = db.scalar(
            select(AuditLog.id).where(
                AuditLog.action == "TOKEN_REVOKED",
                AuditLog.details == jti,
            )
        )
        if revoked is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been revoked. Please sign in again.",
            )

    user = db.get(User, claims.get("sub"))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account not found or inactive.",
        )
    return user


def require_roles(*allowed_roles: str):
    """Dependency factory enforcing RBAC roles for privileged endpoints."""
    normalized_allowed = {r.lower() for r in allowed_roles}

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.lower() not in normalized_allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires one of roles: {', '.join(sorted(normalized_allowed))}.",
            )
        return current_user

    return _checker


def scoped_owner_id(current_user: User) -> int | None:
    """Return None for admin (all records) or current_user.id for non-admin ownership filtering."""
    return None if current_user.role.lower() == "admin" else current_user.id


def ensure_document_access(document: Document | None, current_user: User) -> Document:
    """Verify document exists and belongs to current_user (unless admin)."""
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    if current_user.role != "admin" and document.uploaded_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this document.",
        )
    return document


def seed_demo_user(db: Session) -> None:
    """Seed a development-only demo consultant account and adopt any legacy unowned documents."""
    settings = get_settings()
    if settings.is_production:
        return

    demo_email = "consultant@enterprise-risk.local"
    demo_user = db.scalar(select(User).where(User.email == demo_email))
    if demo_user is None:
        demo_user = User(
            name="PwC Risk Consultant (Demo)",
            email=demo_email,
            password_hash=hash_password("Demo@1234"),
            role="consultant",
            is_active=True,
        )
        db.add(demo_user)
        db.commit()
        db.refresh(demo_user)

    unowned_docs = list(db.scalars(select(Document).where(Document.uploaded_by.is_(None))).all())
    if unowned_docs:
        for doc in unowned_docs:
            doc.uploaded_by = demo_user.id
        db.commit()
