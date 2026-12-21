from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class InternCreate(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=12, max_length=256)
    intern_code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    start_date: date
    end_date: date | None = None
    department_id: UUID | None = None
    team_id: UUID | None = None
    mentor_id: UUID | None = None
    stipend: Decimal | None = Field(default=None, ge=0, le=99999999)


class InternResponse(BaseModel):
    id: UUID
    intern_code: str
    display_name: str
    email: EmailStr
    department_id: UUID | None
    team_id: UUID | None
    mentor_id: UUID | None
    start_date: date
    end_date: date | None
    status: str
    certificate_status: str


class InternAdminResponse(InternResponse):
    stipend: Decimal | None


class InternEvaluationCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    feedback: str = Field(min_length=8, max_length=4000)


class InternStatusUpdate(BaseModel):
    status: str = Field(pattern=r"^(active|completed|converted|terminated)$")


class InternEvaluationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    intern_id: UUID
    reviewer_id: UUID
    rating: int
    feedback: str
    created_at: datetime


class InternCertificateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    intern_id: UUID
    certificate_code: str
    issued_by_id: UUID
    issued_at: datetime