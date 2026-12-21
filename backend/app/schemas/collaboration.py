from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MeetingCreate(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    agenda: str | None = Field(default=None, max_length=8000)
    starts_at: datetime
    ends_at: datetime
    location: str | None = Field(default=None, max_length=240)
    join_url: str | None = Field(default=None, max_length=1000)
    visibility: str = Field(default="participants", pattern=r"^(participants|team|department|company)$")
    team_id: UUID | None = None
    department_id: UUID | None = None
    recurrence_rule: str | None = Field(default=None, max_length=500)
    participant_ids: list[UUID] = Field(default_factory=list, max_length=200)


class MeetingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=180)
    agenda: str | None = Field(default=None, max_length=8000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    location: str | None = Field(default=None, max_length=240)
    join_url: str | None = Field(default=None, max_length=1000)
    recurrence_rule: str | None = Field(default=None, max_length=500)
    participant_ids: list[UUID] | None = Field(default=None, max_length=200)


class MeetingResponse(BaseModel):
    id: UUID
    title: str
    agenda: str | None
    organizer_id: UUID
    starts_at: datetime
    ends_at: datetime
    location: str | None
    join_url: str | None
    visibility: str
    team_id: UUID | None
    department_id: UUID | None
    recurrence_rule: str | None
    status: str
    participant_ids: list[UUID]


class MeetingResponseUpdate(BaseModel):
    status: str = Field(pattern=r"^(accepted|declined)$")


class MeetingNoteCreate(BaseModel):
    body: str = Field(min_length=1, max_length=12000)
    is_private: bool = False


class MeetingNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    meeting_id: UUID
    author_id: UUID
    body: str
    is_private: bool
    created_at: datetime


class MeetingActionCreate(BaseModel):
    owner_id: UUID
    title: str = Field(min_length=2, max_length=240)
    due_at: datetime | None = None


class MeetingActionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    meeting_id: UUID
    owner_id: UUID
    title: str
    due_at: datetime | None
    status: str


class AnnouncementCreate(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=1, max_length=12000)
    scope_type: str = Field(default="company", pattern=r"^(company|department|team|role)$")
    scope_id: UUID | None = None
    publish_at: datetime | None = None
    expires_at: datetime | None = None


class AnnouncementUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=180)
    body: str | None = Field(default=None, min_length=1, max_length=12000)
    scope_type: str | None = Field(default=None, pattern=r"^(company|department|team|role)$")
    scope_id: UUID | None = None
    publish_at: datetime | None = None
    expires_at: datetime | None = None


class AnnouncementResponse(BaseModel):
    id: UUID
    title: str
    body: str
    created_by_id: UUID
    scope_type: str
    scope_id: UUID | None
    status: str
    published_at: datetime | None
    expires_at: datetime | None
    is_read: bool
    created_at: datetime


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    category: str
    title: str
    body: str
    resource_type: str | None
    resource_id: UUID | None
    read_at: datetime | None
    created_at: datetime


class ApprovalCreate(BaseModel):
    request_type: str = Field(min_length=2, max_length=64)
    resource_type: str = Field(min_length=2, max_length=80)
    resource_id: UUID | None = None
    scope_type: str = Field(default="company", pattern=r"^(company|department|team|project)$")
    scope_id: UUID | None = None
    payload: dict[str, Any]
    approver_ids: list[UUID] = Field(min_length=1, max_length=10)


class ApprovalDecision(BaseModel):
    decision: str = Field(pattern=r"^(approved|rejected)$")
    reason: str | None = Field(default=None, max_length=1000)


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    request_type: str
    resource_type: str
    resource_id: UUID | None
    requested_by_id: UUID
    scope_type: str
    scope_id: UUID | None
    payload: dict[str, Any]
    status: str
    created_at: datetime
    can_decide: bool = False