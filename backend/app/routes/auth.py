import secrets
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AuditLog, User
from app.schemas.auth import (
    AuthTokenResponse,
    LogoutResponse,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    UserLoginRequest,
    UserProfile,
    UserRegisterRequest,
    UserRoleUpdateRequest,
)
from app.services.auth_service import (
    CSRF_COOKIE_NAME,
    check_login_rate_limit,
    clear_auth_cookies,
    create_access_token,
    decode_access_token,
    extract_request_token,
    get_current_user,
    hash_password,
    record_failed_login,
    require_roles,
    revoke_token_jti,
    set_auth_cookies,
    verify_password,
)


router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


def _issue_session(
    user: User,
    response: Response,
    remember_me: bool = False,
) -> AuthTokenResponse:
    settings = get_settings()
    ttl = settings.remember_me_ttl_seconds if remember_me else settings.access_token_ttl_seconds
    token, expires_in = create_access_token(user, ttl_seconds=ttl)
    csrf_token = secrets.token_urlsafe(24)
    set_auth_cookies(response, token=token, csrf_token=csrf_token, max_age=expires_in)
    return AuthTokenResponse(
        access_token=token,
        csrf_token=csrf_token,
        expires_in=expires_in,
        user=UserProfile.model_validate(user),
    )


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: UserRegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Register a new consultant user account and establish an authenticated session."""
    normalized_email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == normalized_email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        name=payload.name.strip(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role="risk_analyst",
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="USER_REGISTERED",
            resource_type="user",
            resource_id=user.id,
            details=f"Registered account {user.email}",
        )
    )
    db.commit()
    db.refresh(user)
    return _issue_session(user, response, remember_me=payload.remember_me)


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: UserLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Authenticate credentials with DB-backed rate limiting and HttpOnly session cookie."""
    normalized_email = payload.email.strip().lower()
    check_login_rate_limit(normalized_email, request, db)

    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        record_failed_login(normalized_email, request, db, user_id=user.id if user else None)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    db.add(
        AuditLog(
            user_id=user.id,
            action="USER_LOGIN",
            resource_type="user",
            resource_id=user.id,
            details=f"User {user.email} signed in",
        )
    )
    db.commit()
    return _issue_session(user, response, remember_me=payload.remember_me)


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke current token JTI, clear HttpOnly cookies, and log logout."""
    token, _ = extract_request_token(request)
    if token:
        claims = decode_access_token(token)
        revoke_token_jti(db, current_user.id, claims.get("jti"))

    db.add(
        AuditLog(
            user_id=current_user.id,
            action="USER_LOGOUT",
            resource_type="user",
            resource_id=current_user.id,
            details=f"User {current_user.email} signed out",
        )
    )
    db.commit()
    clear_auth_cookies(response)
    return LogoutResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserProfile)
def get_me(request: Request, current_user: User = Depends(get_current_user)) -> UserProfile:
    """Return the authenticated user's profile and active CSRF token for SPA session restore."""
    profile = UserProfile.model_validate(current_user)
    profile.csrf_token = request.cookies.get(CSRF_COOKIE_NAME)
    return profile


@router.patch("/me", response_model=UserProfile)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfile:
    """Update the authenticated user's display name."""
    current_user.name = payload.name
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="USER_PROFILE_UPDATED",
            resource_type="user",
            resource_id=current_user.id,
            details=f"Updated profile name to '{current_user.name}'",
        )
    )
    db.commit()
    db.refresh(current_user)
    return UserProfile.model_validate(current_user)


@router.post("/change-password", response_model=AuthTokenResponse)
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Verify current password, store new PBKDF2 hash, revoke old token, and rotate session."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    token, _ = extract_request_token(request)
    if token:
        claims = decode_access_token(token)
        revoke_token_jti(db, current_user.id, claims.get("jti"))

    current_user.password_hash = hash_password(payload.new_password)
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="USER_PASSWORD_CHANGED",
            resource_type="user",
            resource_id=current_user.id,
            details="Password updated by user",
        )
    )
    db.commit()
    db.refresh(current_user)
    return _issue_session(current_user, response, remember_me=False)


@router.get("/users", response_model=list[UserProfile])
def list_users_for_admin(
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[UserProfile]:
    """List platform users (Administrator only)."""
    users = list(db.scalars(select(User).order_by(User.id.asc())).all())
    return [UserProfile.model_validate(u) for u in users]


@router.patch("/users/{user_id}/role", response_model=UserProfile)
def assign_user_role(
    user_id: int,
    payload: UserRoleUpdateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserProfile:
    """Assign a user's RBAC role (Administrator only)."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )
    previous_role = target.role
    target.role = payload.role
    db.add(
        AuditLog(
            user_id=admin_user.id,
            action="USER_ROLE_UPDATED",
            resource_type="user",
            resource_id=target.id,
            details=f"Changed role of '{target.email}' from {previous_role} to {target.role}",
        )
    )
    db.commit()
    db.refresh(target)
    return UserProfile.model_validate(target)
