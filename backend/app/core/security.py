import base64
import hashlib
import secrets
from datetime import datetime, timezone
from io import BytesIO
from uuid import UUID

import jwt
import pyotp
import qrcode
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Response, status
from pwdlib import PasswordHash

from app.core.config import settings


password_hash = PasswordHash.recommended()
dummy_password_hash = password_hash.hash(secrets.token_urlsafe(32))
ACCESS_COOKIE = "deepvision_access"
REFRESH_COOKIE = "deepvision_refresh"
CHALLENGE_COOKIE = "deepvision_challenge"
CSRF_COOKIE = "deepvision_csrf"


def get_auth_secret() -> str:
    secret = settings.auth_secret_key
    if secret is None or len(secret.get_secret_value()) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured",
        )
    return secret.get_secret_value()


def get_fernet() -> Fernet:
    key = settings.mfa_encryption_key
    if key is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MFA encryption is not configured",
        )
    try:
        return Fernet(key.get_secret_value().encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MFA encryption is not configured",
        ) from None


def encrypt_totp_secret(secret: str) -> bytes:
    return get_fernet().encrypt(secret.encode("ascii"))


def decrypt_totp_secret(ciphertext: bytes) -> str:
    try:
        return get_fernet().decrypt(ciphertext).decode("ascii")
    except (InvalidToken, UnicodeDecodeError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MFA configuration is unavailable",
        ) from None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_signed_token(subject: UUID, purpose: str, expires_at: datetime, **claims: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "purpose": purpose,
        "iat": now,
        "exp": expires_at,
        **claims,
    }
    return jwt.encode(payload, get_auth_secret(), algorithm="HS256")


def decode_signed_token(token: str, purpose: str) -> dict:
    try:
        payload = jwt.decode(token, get_auth_secret(), algorithms=["HS256"])
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session") from None
    if payload.get("purpose") != purpose:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")
    return payload


def create_totp_secret() -> str:
    return pyotp.random_base32()


def create_totp_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="DeepVision CRM")


def create_qr_data_url(uri: str) -> str:
    image = qrcode.make(uri)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def set_csrf_cookie(response: Response) -> str:
    token = secrets.token_urlsafe(32)
    response.set_cookie(
        CSRF_COOKIE,
        token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api",
    )
    return token


def set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(
        ACCESS_COOKIE,
        access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api",
        max_age=settings.access_token_minutes * 60,
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/v1/auth",
        max_age=settings.refresh_token_days * 86400,
    )
    set_csrf_cookie(response)


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/api")
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    response.delete_cookie(CSRF_COOKIE, path="/api")
    response.delete_cookie(CHALLENGE_COOKIE, path="/api/v1/auth")


def set_challenge_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        CHALLENGE_COOKIE,
        token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/v1/auth",
        max_age=300,
    )


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def password_is_strong(password: str) -> bool:
    return (
        len(password) >= 12
        and any(char.islower() for char in password)
        and any(char.isupper() for char in password)
        and any(char.isdigit() for char in password)
        and any(not char.isalnum() for char in password)
    )