from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ClientCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=180)
    business_details: str | None = Field(default=None, max_length=4000)
    contact_name: str | None = Field(default=None, max_length=160)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=32)


class ClientResponse(BaseModel):
    id: UUID
    company_name: str
    status: str
    created_at: datetime


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=10000)
    client_id: UUID | None = None
    department_id: UUID | None = None
    team_id: UUID | None = None
    start_date: date | None = None
    deadline: date | None = None
    priority: str = Field(default="medium", pattern=r"^(low|medium|high|urgent)$")
    member_ids: list[UUID] = Field(default_factory=list, max_length=100)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=10000)
    client_id: UUID | None = None
    department_id: UUID | None = None
    team_id: UUID | None = None
    start_date: date | None = None
    deadline: date | None = None
    priority: str | None = Field(default=None, pattern=r"^(low|medium|high|urgent)$")
    status: str | None = Field(default=None, pattern=r"^(planned|active|on_hold|delayed|completed|cancelled|archived)$")
    progress: Decimal | None = Field(default=None, ge=0, le=100)


class ProjectClosureRequest(BaseModel):
    reason: str = Field(min_length=10, max_length=1000)


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    client_id: UUID | None
    department_id: UUID | None
    team_id: UUID | None
    start_date: date | None
    deadline: date | None
    priority: str
    status: str
    progress: Decimal
    created_at: datetime
    archived_at: datetime | None = None


class ProjectMemberAdd(BaseModel):
    user_id: UUID
    membership_role: str = Field(default="member", max_length=32)


class ProjectMemberResponse(BaseModel):
    user_id: UUID
    display_name: str
    membership_role: str
    created_at: datetime


class MilestoneCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    due_date: date | None = None


class MilestoneResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    due_date: date | None
    status: str
    completed_at: datetime | None


class TaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=240)
    description: str | None = Field(default=None, max_length=10000)
    project_id: UUID | None = None
    parent_task_id: UUID | None = None
    assigned_to_id: UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    priority: str = Field(default="medium", pattern=r"^(low|medium|high|urgent)$")


class TaskUpdate(BaseModel):
    status: str | None = Field(default=None, pattern=r"^(to_do|in_progress|in_review|blocked|completed|cancelled)$")
    progress: Decimal | None = Field(default=None, ge=0, le=100)
    title: str | None = Field(default=None, min_length=2, max_length=240)
    description: str | None = Field(default=None, max_length=10000)
    priority: str | None = Field(default=None, pattern=r"^(low|medium|high|urgent)$")
    due_date: date | None = None
    assigned_to_id: UUID | None = None


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID | None
    parent_task_id: UUID | None
    title: str
    description: str | None
    created_by_id: UUID
    assigned_to_id: UUID | None
    start_date: date | None
    due_date: date | None
    priority: str
    status: str
    progress: Decimal
    created_at: datetime
    updated_at: datetime


class TaskCommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class TaskCommentResponse(BaseModel):
    id: UUID
    task_id: UUID
    author_id: UUID
    author_name: str
    body: str
    created_at: datetime


class TaskHistoryResponse(BaseModel):
    id: UUID
    task_id: UUID
    actor_id: UUID | None
    actor_name: str | None
    field_name: str
    old_value: str | None
    new_value: str | None
    created_at: datetime


class TimeLogCreate(BaseModel):
    task_id: UUID | None = None
    started_at: datetime
    ended_at: datetime
    description: str | None = Field(default=None, max_length=1000)


class TimeLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID | None
    user_id: UUID
    started_at: datetime
    ended_at: datetime | None
    description: str | None
    approval_status: str
    approved_by_id: UUID | None = None
    reviewed_by_id: UUID | None = None
    reviewed_at: datetime | None = None
    review_reason: str | None = None


class TimeLogReviewResponse(TimeLogResponse):
    user_name: str
    task_title: str | None


class TimeLogDecision(BaseModel):
    decision: str = Field(pattern=r"^(approved|rejected)$")
    reason: str | None = Field(default=None, max_length=500)