import getpass
import sys
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import password_hash, password_is_strong
from app.db.database import SessionLocal
from app.models.identity import (
    AuthSession,
    MfaChallenge,
    MfaRecoveryCode,
    MfaSetting,
    RefreshToken,
    Role,
    User,
)


def create_initial_admin() -> int:
    email = input("Admin email: ").strip().lower()
    display_name = input("Admin display name: ").strip()
    password = getpass.getpass("Admin password: ")
    confirmation = getpass.getpass("Confirm password: ")
    if not email or not display_name:
        print("Email and display name are required.", file=sys.stderr)
        return 2
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        return 2
    if not password_is_strong(password):
        print(
            "Use at least 12 characters with upper- and lowercase letters, a number, and a symbol.",
            file=sys.stderr,
        )
        return 2

    with SessionLocal() as db:
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        if admin_role is None:
            print("Database migrations are not applied.", file=sys.stderr)
            return 2
        existing_admin = db.scalar(
            select(User.id).join(User.roles).where(Role.key == "admin", User.is_active.is_(True)).limit(1)
        )
        if existing_admin:
            print("An active administrator already exists.", file=sys.stderr)
            return 2
        if db.scalar(select(User.id).where(User.email == email)):
            print("That email already belongs to an account.", file=sys.stderr)
            return 2

        user = User(
            email=email,
            display_name=display_name,
            password_hash=password_hash.hash(password),
            roles=[admin_role],
        )
        db.add(user)
        db.commit()
    print("Initial Admin created. MFA enrollment will be required at first login.")
    return 0


def reset_admin_mfa_for_email(db: Session, email: str, confirmation: str) -> str:
    normalized_email = email.strip().lower()
    if not normalized_email or confirmation.strip().lower() != normalized_email:
        return "confirmation_mismatch"
    user = db.scalar(
        select(User)
        .join(User.roles)
        .where(
            User.email == normalized_email,
            User.is_active.is_(True),
            Role.key == "admin",
        )
    )
    if user is None:
        return "admin_not_found"

    setting = db.get(MfaSetting, user.id)
    if setting is None:
        setting = MfaSetting(user_id=user.id)
        db.add(setting)
    else:
        setting.secret_ciphertext = None
        setting.is_enabled = False
        setting.enrolled_at = None

    now = datetime.now(timezone.utc)
    for session in db.scalars(
        select(AuthSession).where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        )
    ).all():
        session.revoked_at = now
        for token in db.scalars(
            select(RefreshToken).where(
                RefreshToken.session_id == session.id,
                RefreshToken.revoked_at.is_(None),
            )
        ).all():
            token.revoked_at = now

    db.query(MfaChallenge).filter(MfaChallenge.user_id == user.id).delete(
        synchronize_session=False
    )
    db.query(MfaRecoveryCode).filter(MfaRecoveryCode.user_id == user.id).delete(
        synchronize_session=False
    )
    db.commit()
    return "reset"


def reset_admin_mfa() -> int:
    email = input("Active Admin email to reset: ").strip().lower()
    confirmation = input(f"Type {email} to revoke sessions and reset MFA: ").strip().lower()
    with SessionLocal() as db:
        result = reset_admin_mfa_for_email(db, email, confirmation)
    if result == "confirmation_mismatch":
        print("Confirmation did not match; MFA was not changed.", file=sys.stderr)
        return 2
    if result == "admin_not_found":
        print("No active Admin account found for that email.", file=sys.stderr)
        return 2
    print("MFA reset. Sign in with the Admin password to display a new enrollment QR code.")
    return 0


if __name__ == "__main__":
    commands = {
        "create-initial-admin": create_initial_admin,
        "reset-admin-mfa": reset_admin_mfa,
    }
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        print(
            "Usage: python -m app.cli {create-initial-admin|reset-admin-mfa}",
            file=sys.stderr,
        )
        raise SystemExit(2)
    raise SystemExit(commands[sys.argv[1]]())