import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentPrincipal, DbSession, get_principal, require_csrf
from app.core.config import settings
from app.core.security import (
    ACCESS_COOKIE,
    CHALLENGE_COOKIE,
    REFRESH_COOKIE,
    clear_auth_cookies,
    create_qr_data_url,
    create_signed_token,
    create_totp_secret,
    create_totp_uri,
    decode_signed_token,
    decrypt_totp_secret,
    dummy_password_hash,
    encrypt_totp_secret,
    hash_token,
    new_refresh_token,
    password_hash,
    password_is_strong,
    set_auth_cookies,
    set_challenge_cookie,
    set_csrf_cookie,
)
from app.models.identity import (
    AuthSession,
    LoginHistory,
    MfaChallenge,
    MfaRecoveryCode,
    MfaSetting,
    PasswordResetToken,
    Permission,
    RefreshToken,
    Role,
    User,
    UserPermission,
)
from app.schemas.auth import (
    AuthStatus,
    AuthenticatedUser,
    CsrfResponse,
    LoginChallenge,
    LoginRequest,
    MfaConfirmRequest,
    MfaEnrollRequest,
    MfaVerifyRequest,
    PasswordChangeRequest,
    RecoveryCodesResponse,
    RoleOption,
)


router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _record_login(
    db: Session,
    request: Request,
    email: str,
    succeeded: bool,
    method: str,
    user_id: UUID | None = None,
) -> None:
    db.add(
        LoginHistory(
            user_id=user_id,
            email_attempted=email,
            succeeded=succeeded,
            method=method,
            ip_address=_client_ip(request),
            user_agent=request.headers.get("user-agent", "")[:512] or None,
        )
    )


def _check_login_limit(db: Session, email: str, request: Request) -> None:
    since = datetime.now(timezone.utc) - timedelta(minutes=15)
    recent_failures = db.scalar(
        select(func.count(LoginHistory.id)).where(
            LoginHistory.email_attempted == email,
            LoginHistory.succeeded.is_(False),
            LoginHistory.created_at >= since,
        )
    ) or 0
    if recent_failures >= 10:
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")


def _authenticated_user(user: User, role: Role) -> AuthenticatedUser:
    return AuthenticatedUser(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=RoleOption(key=role.key, name=role.name),
    )


def _new_recovery_codes(db: Session, user_id: UUID) -> list[str]:
    db.query(MfaRecoveryCode).filter(MfaRecoveryCode.user_id == user_id).delete()
    codes = [secrets.token_urlsafe(12).replace("_", "-") for _ in range(10)]
    db.add_all(
        [MfaRecoveryCode(user_id=user_id, code_hash=hash_token(code)) for code in codes]
    )
    return codes


def _issue_session(
    db: Session,
    request: Request,
    response: Response,
    user: User,
    role: Role,
) -> None:
    now = datetime.now(timezone.utc)
    session_id = uuid4()
    refresh_expires = now + timedelta(days=settings.refresh_token_days)
    auth_session = AuthSession(
        id=session_id,
        user_id=user.id,
        role_id=role.id,
        user_agent=request.headers.get("user-agent", "")[:512] or None,
        ip_address=_client_ip(request),
        created_at=now,
        last_seen_at=now,
        expires_at=refresh_expires,
    )
    raw_refresh = new_refresh_token()
    db.add(auth_session)
    db.add(
        RefreshToken(
            session_id=session_id,
            token_hash=hash_token(raw_refresh),
            expires_at=refresh_expires,
        )
    )
    access_token = create_signed_token(
        user.id,
        "access",
        now + timedelta(minutes=settings.access_token_minutes),
        sid=str(session_id),
        rid=str(role.id),
    )
    db.flush()
    _record_login(db, request, user.email, True, "password+mfa" if user.mfa_setting and user.mfa_setting.is_enabled else "password", user.id)
    db.commit()
    set_auth_cookies(response, access_token, raw_refresh)


def _csrf_token(response: Response) -> str:
    return set_csrf_cookie(response)


@router.get("/csrf", response_model=CsrfResponse)
def csrf_token(response: Response) -> CsrfResponse:
    return CsrfResponse(csrf_token=_csrf_token(response))


@router.get("/roles", response_model=list[RoleOption])
def available_roles(db: DbSession) -> list[RoleOption]:
    roles = db.scalars(select(Role).where(Role.is_system.is_(True)).order_by(Role.id)).all()
    return [RoleOption(key=role.key, name=role.name) for role in roles]


@router.post("/login", response_model=LoginChallenge | AuthStatus)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> LoginChallenge | AuthStatus:
    email = str(payload.email).strip().lower()
    _check_login_limit(db, email, request)
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    valid_password = password_hash.verify(
        payload.password,
        user.password_hash if user else dummy_password_hash,
    )
    role = next((item for item in user.roles if item.key == payload.selected_role), None) if user else None
    if not valid_password or user is None or not user.is_active or role is None:
        _record_login(db, request, email, False, "password", user.id if user else None)
        db.commit()
        raise HTTPException(status_code=401, detail="Email, password, or selected role is incorrect")

    mfa_setting = db.get(MfaSetting, user.id)
    requires_mfa = any(
        assigned_role.key in settings.mfa_required_role_keys for assigned_role in user.roles
    ) or bool(
        mfa_setting and (mfa_setting.is_enabled or mfa_setting.secret_ciphertext)
    )
    if requires_mfa:
        setup_required = not bool(mfa_setting and mfa_setting.is_enabled)
        if setup_required:
            if mfa_setting is None:
                mfa_setting = MfaSetting(user_id=user.id)
                db.add(mfa_setting)
            secret = create_totp_secret()
            mfa_setting.secret_ciphertext = encrypt_totp_secret(secret)
            mfa_setting.is_enabled = False
        challenge_id = uuid4()
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
        challenge_token = create_signed_token(
            user.id,
            "mfa_challenge",
            expires_at,
            cid=str(challenge_id),
            rid=str(role.id),
        )
        db.add(
            MfaChallenge(
                id=challenge_id,
                user_id=user.id,
                role_id=role.id,
                token_hash=hash_token(challenge_token),
                setup_required=setup_required,
                expires_at=expires_at,
            )
        )
        db.commit()
        set_challenge_cookie(response, challenge_token)
        if setup_required:
            secret = decrypt_totp_secret(mfa_setting.secret_ciphertext)
            uri = create_totp_uri(secret, user.email)
            return LoginChallenge(
                enrollment_required=True,
                qr_code_data_url=create_qr_data_url(uri),
            )
        return LoginChallenge(enrollment_required=False)

    _issue_session(db, request, response, user, role)
    return AuthStatus(authenticated=True, user=_authenticated_user(user, role))


@router.post("/mfa/verify", response_model=AuthStatus, dependencies=[Depends(require_csrf)])
def verify_mfa(
    payload: MfaVerifyRequest,
    request: Request,
    response: Response,
    db: DbSession,
) -> AuthStatus:
    raw_challenge = request.cookies.get(CHALLENGE_COOKIE)
    if not raw_challenge:
        raise HTTPException(status_code=401, detail="MFA verification required")
    claims = decode_signed_token(raw_challenge, "mfa_challenge")
    try:
        challenge_id = UUID(claims["cid"])
        user_id = UUID(claims["sub"])
        role_id = UUID(claims["rid"])
    except (KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired MFA challenge") from None

    challenge = db.scalar(
        select(MfaChallenge).where(MfaChallenge.id == challenge_id).with_for_update()
    )
    now = datetime.now(timezone.utc)
    if (
        challenge is None
        or challenge.user_id != user_id
        or challenge.role_id != role_id
        or challenge.consumed_at is not None
        or challenge.expires_at <= now
        or challenge.failed_attempts >= 5
        or not hmac.compare_digest(challenge.token_hash, hash_token(raw_challenge))
    ):
        raise HTTPException(status_code=401, detail="Invalid or expired MFA challenge")

    user = db.get(User, user_id)
    role = db.get(Role, role_id)
    mfa_setting = db.get(MfaSetting, user_id)
    if user is None or role is None or not user.is_active or role not in user.roles or not mfa_setting:
        raise HTTPException(status_code=401, detail="Invalid or expired MFA challenge")

    code = str(payload.code)
    recovery_used = False
    if code.isdigit():
        secret = decrypt_totp_secret(mfa_setting.secret_ciphertext or b"")
        valid = pyotp.TOTP(secret).verify(code, valid_window=1)
    else:
        recovery_codes = db.scalars(
            select(MfaRecoveryCode).where(
                MfaRecoveryCode.user_id == user_id,
                MfaRecoveryCode.used_at.is_(None),
            )
        ).all()
        matched = next(
            (item for item in recovery_codes if hmac.compare_digest(item.code_hash, hash_token(code))),
            None,
        )
        valid = matched is not None and mfa_setting.is_enabled
        if matched is not None and valid:
            matched.used_at = now
            recovery_used = True

    if not valid:
        challenge.failed_attempts += 1
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid authenticator code")

    challenge.consumed_at = now
    new_codes: list[str] = []
    if challenge.setup_required and not recovery_used:
        mfa_setting.is_enabled = True
        mfa_setting.enrolled_at = now
        new_codes = _new_recovery_codes(db, user_id)
    _issue_session(db, request, response, user, role)
    clear_response_cookie(response, CHALLENGE_COOKIE, "/api/v1/auth")
    if new_codes:
        response.headers["Cache-Control"] = "no-store"
    return AuthStatus(
        authenticated=True,
        user=_authenticated_user(user, role),
        recovery_codes=new_codes or None,
    )


@router.post("/mfa/enroll/start", response_model=LoginChallenge, dependencies=[Depends(require_csrf)])
def start_mfa_enrollment(
    payload: MfaEnrollRequest,
    principal: CurrentPrincipal,
    db: DbSession,
) -> LoginChallenge:
    if not password_hash.verify(payload.current_password, principal.user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    setting = db.get(MfaSetting, principal.user.id)
    if setting and setting.is_enabled:
        raise HTTPException(status_code=409, detail="MFA is already enabled")
    if setting is None:
        setting = MfaSetting(user_id=principal.user.id)
        db.add(setting)
    secret = create_totp_secret()
    setting.secret_ciphertext = encrypt_totp_secret(secret)
    setting.is_enabled = False
    db.commit()
    uri = create_totp_uri(secret, principal.user.email)
    return LoginChallenge(enrollment_required=True, qr_code_data_url=create_qr_data_url(uri))


@router.post("/mfa/enroll/confirm", response_model=RecoveryCodesResponse, dependencies=[Depends(require_csrf)])
def confirm_mfa_enrollment(
    payload: MfaConfirmRequest,
    principal: CurrentPrincipal,
    response: Response,
    db: DbSession,
) -> RecoveryCodesResponse:
    setting = db.get(MfaSetting, principal.user.id)
    if setting is None or setting.is_enabled or not setting.secret_ciphertext:
        raise HTTPException(status_code=409, detail="No pending MFA enrollment")
    secret = decrypt_totp_secret(setting.secret_ciphertext)
    if not pyotp.TOTP(secret).verify(payload.code, valid_window=1):
        raise HTTPException(status_code=401, detail="Invalid authenticator code")
    setting.is_enabled = True
    setting.enrolled_at = datetime.now(timezone.utc)
    codes = _new_recovery_codes(db, principal.user.id)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return RecoveryCodesResponse(recovery_codes=codes)


@router.get("/me", response_model=AuthStatus)
def current_user(principal: CurrentPrincipal) -> AuthStatus:
    return AuthStatus(
        authenticated=True,
        user=_authenticated_user(principal.user, principal.role),
    )


@router.post("/refresh", response_model=AuthStatus, dependencies=[Depends(require_csrf)])
def refresh_session(request: Request, response: Response, db: DbSession) -> AuthStatus:
    raw_token = request.cookies.get(REFRESH_COOKIE)
    if not raw_token:
        raise HTTPException(status_code=401, detail="Refresh session required")
    token = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)).with_for_update()
    )
    now = datetime.now(timezone.utc)
    if token is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    auth_session = db.get(AuthSession, token.session_id)
    if token.used_at is not None or token.revoked_at is not None:
        if auth_session:
            auth_session.revoked_at = now
            db.query(RefreshToken).filter(RefreshToken.session_id == auth_session.id).update(
                {RefreshToken.revoked_at: now}
            )
            db.commit()
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    if (
        token.expires_at <= now
        or auth_session is None
        or auth_session.revoked_at is not None
        or auth_session.expires_at <= now
    ):
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    user = db.get(User, auth_session.user_id)
    role = db.get(Role, auth_session.role_id)
    if user is None or not user.is_active or role is None or role not in user.roles:
        auth_session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    token.used_at = now
    next_refresh = new_refresh_token()
    refresh_expires = min(auth_session.expires_at, now + timedelta(days=settings.refresh_token_days))
    db.add(
        RefreshToken(
            session_id=auth_session.id,
            token_hash=hash_token(next_refresh),
            expires_at=refresh_expires,
        )
    )
    access = create_signed_token(
        user.id,
        "access",
        now + timedelta(minutes=settings.access_token_minutes),
        sid=str(auth_session.id),
        rid=str(role.id),
    )
    auth_session.last_seen_at = now
    db.commit()
    set_auth_cookies(response, access, next_refresh)
    return AuthStatus(authenticated=True, user=_authenticated_user(user, role))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_csrf)])
def logout(request: Request, response: Response, db: DbSession) -> Response:
    raw_refresh = request.cookies.get(REFRESH_COOKIE)
    if raw_refresh:
        token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_refresh)))
        if token:
            auth_session = db.get(AuthSession, token.session_id)
            if auth_session:
                now = datetime.now(timezone.utc)
                auth_session.revoked_at = now
                db.query(RefreshToken).filter(RefreshToken.session_id == auth_session.id).update(
                    {RefreshToken.revoked_at: now}
                )
                db.commit()
    clear_auth_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/password/change", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_csrf)])
def change_password(
    payload: PasswordChangeRequest,
    principal: CurrentPrincipal,
    db: DbSession,
) -> Response:
    if not password_hash.verify(payload.current_password, principal.user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    if not password_is_strong(payload.new_password):
        raise HTTPException(
            status_code=422,
            detail="Use at least 12 characters with upper- and lowercase letters, a number, and a symbol",
        )
    if password_hash.verify(payload.new_password, principal.user.password_hash):
        raise HTTPException(status_code=422, detail="Choose a password not used before")
    now = datetime.now(timezone.utc)
    principal.user.password_hash = password_hash.hash(payload.new_password)
    principal.user.password_changed_at = now
    db.query(AuthSession).filter(
        AuthSession.user_id == principal.user.id,
        AuthSession.revoked_at.is_(None),
    ).update({AuthSession.revoked_at: now})
    db.query(RefreshToken).join(AuthSession).filter(
        AuthSession.user_id == principal.user.id,
        RefreshToken.revoked_at.is_(None),
    ).update({RefreshToken.revoked_at: now}, synchronize_session=False)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/password-reset/request",
    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
    dependencies=[Depends(require_csrf)],
)
def request_password_reset() -> None:
    raise HTTPException(status_code=503, detail="Password reset email delivery is not configured")


@router.post("/password-reset/complete", status_code=status.HTTP_204_NO_CONTENT)
def complete_password_reset(payload: dict[str, str], db: DbSession) -> Response:
    raise HTTPException(status_code=503, detail="Password reset delivery is not configured")


def clear_response_cookie(response: Response, key: str, path: str) -> None:
    response.delete_cookie(key, path=path)