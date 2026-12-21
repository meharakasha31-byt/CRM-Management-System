from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from typing_extensions import Annotated


EmployeeCode = Annotated[str, StringConstraints(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")]
ShortCode = Annotated[str, StringConstraints(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")]


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: ShortCode


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    code: str
    is_active: bool


class TeamCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    department_id: UUID


class TeamResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    department_id: UUID
    is_active: bool


class DesignationCreate(BaseModel):
    title: str = Field(min_length=2, max_length=120)


class DesignationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    is_active: bool


class DirectoryEntry(BaseModel):
    id: UUID
    display_name: str
    email: EmailStr
    department: str | None
    designation: str | None


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=500)
    profile_photo_url: str | None = Field(default=None, max_length=500)
    theme_preference: str | None = Field(default=None, pattern=r"^(light|dark|system)$")


class OwnProfileResponse(BaseModel):
    id: UUID
    email: EmailStr
    display_name: str
    employee_code: str | None
    department: str | None
    team: str | None
    designation: str | None
    phone: str | None
    address: str | None
    profile_photo_url: str | None
    theme_preference: str
    joined_on: date | None
    employment_status: str | None


class EmployeeCreate(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=12, max_length=256)
    role_key: str = Field(pattern=r"^(employee|team_lead|admin|ceo)$")
    employee_code: EmployeeCode
    department_id: UUID | None = None
    team_id: UUID | None = None
    designation_id: UUID | None = None
    shift_id: UUID | None = None
    manager_id: UUID | None = None
    joined_on: date | None = None


class EmployeeResponse(BaseModel):
    id: UUID
    email: EmailStr
    display_name: str
    role: str
    employee_code: str
    department: str | None
    team: str | None
    designation: str | None
    employment_status: str