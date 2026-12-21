from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from typing_extensions import Annotated


RoleKey = Literal["employee", "team_lead", "admin", "ceo"]
OtpCode = Annotated[str, StringConstraints(pattern=r"^\d{6}$")]
RecoveryCode = Annotated[str, StringConstraints(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")]


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    selected_role: RoleKey


class MfaVerifyRequest(BaseModel):
    code: OtpCode | RecoveryCode


class MfaEnrollRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)


class MfaConfirmRequest(BaseModel):
    code: OtpCode


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class RoleOption(BaseModel):
    key: str
    name: str


class LoginChallenge(BaseModel):
    mfa_required: Literal[True] = True
    enrollment_required: bool
    qr_code_data_url: str | None = None


class RecoveryCodesResponse(BaseModel):
    recovery_codes: list[str]
    message: str = "Store these codes securely. They will not be shown again."


class AuthenticatedUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    display_name: str
    role: RoleOption


class AuthStatus(BaseModel):
    authenticated: bool
    user: AuthenticatedUser | None = None
    recovery_codes: list[str] | None = None


class CsrfResponse(BaseModel):
    csrf_token: str