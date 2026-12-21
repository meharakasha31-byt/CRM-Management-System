from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select

from app.api.dependencies import CurrentPrincipal, DbSession, Principal, has_permission, require_csrf
from app.models.collaboration import (
    Announcement,
    AnnouncementRead,
    ApprovalRequest,
    ApprovalStep,
    Meeting,
    MeetingActionItem,
    MeetingNote,
    MeetingParticipant,
    Notification,
)
from app.models.identity import Role, User, user_roles
from app.models.organization import Department, EmployeeProfile, Team, team_members
from app.models.projects import Project
from app.schemas.collaboration import (
    ApprovalCreate,
    ApprovalDecision,
    ApprovalResponse,
    AnnouncementCreate,
    AnnouncementResponse,
    AnnouncementUpdate,
    MeetingActionCreate,
    MeetingActionResponse,
    MeetingCreate,
    MeetingNoteCreate,
    MeetingNoteResponse,
    MeetingResponse,
    MeetingUpdate,
    MeetingResponseUpdate,
    NotificationResponse,
)
from app.services.audit import record_audit


router = APIRouter(prefix="/api/v1", tags=["collaboration"])


def _teams_for(user_id: UUID):
    return select(team_members.c.team_id).where(team_members.c.user_id == user_id)


def notify_user(
    db,
    recipient_id: UUID,
    category: str,
    title: str,
    body: str,
    resource_type: str | None = None,
    resource_id: UUID | None = None,
) -> None:
    db.add(
        Notification(
            recipient_id=recipient_id,
            category=category,
            title=title,
            body=body,
            resource_type=resource_type,
            resource_id=resource_id,
        )
    )


def _meeting_participant_ids(db, meeting_id: UUID) -> list[UUID]:
    return list(
        db.scalars(
            select(MeetingParticipant.user_id).where(MeetingParticipant.meeting_id == meeting_id)
        ).all()
    )


def _meeting_visible(db, principal: Principal, meeting: Meeting) -> bool:
    if principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "meetings.view.all"
    ):
        return True
    if principal.role.key == "team_lead" and meeting.team_id is not None:
        if meeting.team_id in set(db.scalars(_teams_for(principal.user.id)).all()):
            return has_permission(db, principal.user.id, principal.role.id, "meetings.manage.team") or has_permission(
                db, principal.user.id, principal.role.id, "meetings.view.team"
            )
    return db.scalar(
        select(MeetingParticipant.id).where(
            MeetingParticipant.meeting_id == meeting.id,
            MeetingParticipant.user_id == principal.user.id,
        )
    ) is not None


def _meeting_response(db, meeting: Meeting) -> MeetingResponse:
    return MeetingResponse(
        id=meeting.id,
        title=meeting.title,
        agenda=meeting.agenda,
        organizer_id=meeting.organizer_id,
        starts_at=meeting.starts_at,
        ends_at=meeting.ends_at,
        location=meeting.location,
        join_url=meeting.join_url,
        visibility=meeting.visibility,
        team_id=meeting.team_id,
        department_id=meeting.department_id,
        recurrence_rule=meeting.recurrence_rule,
        status=meeting.status,
        participant_ids=_meeting_participant_ids(db, meeting.id),
    )


@router.get("/meetings", response_model=list[MeetingResponse])
def list_meetings(principal: CurrentPrincipal, db: DbSession) -> list[MeetingResponse]:
    if principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "meetings.view.all"
    ):
        query = select(Meeting)
    elif principal.role.key == "team_lead" and has_permission(
        db, principal.user.id, principal.role.id, "meetings.manage.team"
    ):
        query = select(Meeting).where(
            (Meeting.team_id.in_(_teams_for(principal.user.id)))
            | (Meeting.organizer_id == principal.user.id)
        )
    else:
        query = select(Meeting).join(MeetingParticipant).where(
            MeetingParticipant.user_id == principal.user.id
        )
    rows = db.scalars(query.order_by(Meeting.starts_at)).unique().all()
    return [_meeting_response(db, meeting) for meeting in rows]


@router.post("/meetings", response_model=MeetingResponse, status_code=status.HTTP_201_CREATED)
def create_meeting(
    payload: MeetingCreate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> MeetingResponse:
    if payload.starts_at.tzinfo is None or payload.ends_at.tzinfo is None or payload.ends_at <= payload.starts_at:
        raise HTTPException(status_code=422, detail="Meeting times must include timezone and end after start")
    role_key = principal.role.key
    if role_key in {"admin", "ceo"}:
        allowed = has_permission(db, principal.user.id, principal.role.id, "meetings.manage.all")
        if role_key == "ceo" and not allowed:
            allowed = has_permission(db, principal.user.id, principal.role.id, "meetings.view.all")
    elif role_key == "team_lead":
        allowed = has_permission(db, principal.user.id, principal.role.id, "meetings.manage.team")
        if not payload.team_id or payload.team_id not in set(db.scalars(_teams_for(principal.user.id)).all()):
            allowed = False
        if payload.visibility in {"company", "department"}:
            allowed = False
    elif role_key == "employee":
        allowed = has_permission(db, principal.user.id, principal.role.id, "meetings.create.self")
        if payload.visibility != "participants" or payload.team_id or payload.department_id:
            allowed = False
        if set(payload.participant_ids) - {principal.user.id}:
            allowed = False
    else:
        allowed = False
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission denied")
    if payload.team_id and db.get(Team, payload.team_id) is None:
        raise HTTPException(status_code=404, detail="Team not found")
    if payload.department_id and db.get(Department, payload.department_id) is None:
        raise HTTPException(status_code=404, detail="Department not found")
    if payload.visibility == "company" and role_key not in {"admin", "ceo"}:
        raise HTTPException(status_code=403, detail="Company meetings require manager authorization")
    participant_ids = set(payload.participant_ids) | {principal.user.id}
    participants = [db.get(User, user_id) for user_id in participant_ids]
    if any(user is None or not user.is_active for user in participants):
        raise HTTPException(status_code=422, detail="Meeting participants must be active accounts")
    if role_key == "team_lead":
        lead_teams = set(db.scalars(_teams_for(principal.user.id)).all())
        for participant_id in participant_ids - {principal.user.id}:
            participant_teams = set(
                db.scalars(select(team_members.c.team_id).where(team_members.c.user_id == participant_id)).all()
            )
            if not (participant_teams & lead_teams):
                raise HTTPException(status_code=403, detail="A participant is outside your team")

    meeting = Meeting(
        title=payload.title.strip(),
        agenda=payload.agenda,
        organizer_id=principal.user.id,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        location=payload.location,
        join_url=payload.join_url,
        visibility=payload.visibility,
        team_id=payload.team_id,
        department_id=payload.department_id,
        recurrence_rule=payload.recurrence_rule,
    )
    db.add(meeting)
    db.flush()
    for participant_id in participant_ids:
        db.add(MeetingParticipant(meeting_id=meeting.id, user_id=participant_id))
        if participant_id != principal.user.id:
            notify_user(
                db,
                participant_id,
                "meeting.invitation",
                "Meeting invitation",
                meeting.title,
                "meeting",
                meeting.id,
            )
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="meeting.created",
        resource_type="meeting",
        resource_id=meeting.id,
        new_values={"visibility": meeting.visibility, "participant_count": len(participant_ids)},
    )
    db.commit()
    db.refresh(meeting)
    return _meeting_response(db, meeting)


@router.patch("/meetings/{meeting_id}", response_model=MeetingResponse)
def update_meeting(
    meeting_id: UUID,
    payload: MeetingUpdate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> MeetingResponse:
    meeting = db.get(Meeting, meeting_id)
    if meeting is None or not _meeting_visible(db, principal, meeting):
        raise HTTPException(status_code=404, detail="Meeting not found")
    if principal.role.key not in {"admin", "ceo"} or not has_permission(
        db, principal.user.id, principal.role.id, "meetings.manage.all"
    ):
        if principal.role.key != "team_lead" or meeting.organizer_id != principal.user.id:
            raise HTTPException(status_code=403, detail="Permission denied")
    starts_at = payload.starts_at or meeting.starts_at
    ends_at = payload.ends_at or meeting.ends_at
    if starts_at.tzinfo is None or ends_at.tzinfo is None or ends_at <= starts_at:
        raise HTTPException(status_code=422, detail="Meeting times must include timezone and end after start")
    old_values = {
        "title": meeting.title,
        "starts_at": meeting.starts_at.isoformat(),
        "ends_at": meeting.ends_at.isoformat(),
        "status": meeting.status,
    }
    if payload.title is not None:
        meeting.title = payload.title.strip()
    if payload.agenda is not None:
        meeting.agenda = payload.agenda
    meeting.starts_at = starts_at
    meeting.ends_at = ends_at
    if payload.location is not None:
        meeting.location = payload.location
    if payload.join_url is not None:
        meeting.join_url = payload.join_url
    if payload.recurrence_rule is not None:
        meeting.recurrence_rule = payload.recurrence_rule
    if payload.participant_ids is not None:
        participant_ids = set(payload.participant_ids) | {principal.user.id}
        participants = [db.get(User, user_id) for user_id in participant_ids]
        if any(user is None or not user.is_active for user in participants):
            raise HTTPException(status_code=422, detail="Meeting participants must be active accounts")
        existing_ids = set(_meeting_participant_ids(db, meeting.id))
        for user_id in existing_ids - participant_ids:
            row = db.scalar(
                select(MeetingParticipant).where(
                    MeetingParticipant.meeting_id == meeting.id,
                    MeetingParticipant.user_id == user_id,
                )
            )
            if row is not None:
                db.delete(row)
        for user_id in participant_ids - existing_ids:
            db.add(MeetingParticipant(meeting_id=meeting.id, user_id=user_id))
            notify_user(db, user_id, "meeting.invitation", "Meeting invitation", meeting.title, "meeting", meeting.id)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="meeting.updated",
        resource_type="meeting",
        resource_id=meeting.id,
        old_values=old_values,
        new_values={"title": meeting.title, "starts_at": meeting.starts_at.isoformat(), "ends_at": meeting.ends_at.isoformat()},
    )
    db.commit()
    db.refresh(meeting)
    return _meeting_response(db, meeting)


@router.post("/meetings/{meeting_id}/cancel", response_model=MeetingResponse)
def cancel_meeting(
    meeting_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> MeetingResponse:
    meeting = db.get(Meeting, meeting_id)
    if meeting is None:
        raise HTTPException(status_code=404, detail="Meeting not found")
    can_manage = principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "meetings.manage.all"
    )
    if not can_manage and not (principal.role.key == "team_lead" and meeting.organizer_id == principal.user.id):
        raise HTTPException(status_code=403, detail="Permission denied")
    meeting.status = "cancelled"
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="meeting.cancelled",
        resource_type="meeting",
        resource_id=meeting.id,
        old_values={"status": "scheduled"},
        new_values={"status": "cancelled"},
    )
    db.commit()
    db.refresh(meeting)
    return _meeting_response(db, meeting)


@router.delete("/meetings/{meeting_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_meeting(
    meeting_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> None:
    meeting = db.get(Meeting, meeting_id)
    if meeting is None:
        raise HTTPException(status_code=404, detail="Meeting not found")
    can_manage = principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "meetings.manage.all"
    )
    if not can_manage:
        raise HTTPException(status_code=403, detail="Permission denied")
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="meeting.deleted",
        resource_type="meeting",
        resource_id=meeting.id,
        old_values={"title": meeting.title, "status": meeting.status},
    )
    for row in db.scalars(select(MeetingParticipant).where(MeetingParticipant.meeting_id == meeting.id)).all():
        db.delete(row)
    for row in db.scalars(select(MeetingNote).where(MeetingNote.meeting_id == meeting.id)).all():
        db.delete(row)
    for row in db.scalars(select(MeetingActionItem).where(MeetingActionItem.meeting_id == meeting.id)).all():
        db.delete(row)
    db.delete(meeting)
    db.commit()


@router.post("/meetings/{meeting_id}/response", status_code=status.HTTP_204_NO_CONTENT)
def respond_to_meeting(
    meeting_id: UUID,
    payload: MeetingResponseUpdate,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> None:
    participant = db.scalar(
        select(MeetingParticipant).where(
            MeetingParticipant.meeting_id == meeting_id,
            MeetingParticipant.user_id == principal.user.id,
        )
    )
    if participant is None:
        raise HTTPException(status_code=404, detail="Meeting invitation not found")
    participant.invitation_status = payload.status
    db.commit()


@router.post("/meetings/{meeting_id}/notes", response_model=MeetingNoteResponse, status_code=status.HTTP_201_CREATED)
def add_meeting_note(
    meeting_id: UUID,
    payload: MeetingNoteCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> MeetingNoteResponse:
    meeting = db.get(Meeting, meeting_id)
    if meeting is None or not _meeting_visible(db, principal, meeting):
        raise HTTPException(status_code=404, detail="Meeting not found")
    if payload.is_private and principal.role.key not in {"admin", "team_lead"}:
        raise HTTPException(status_code=403, detail="Private meeting notes require manager authorization")
    note = MeetingNote(
        meeting_id=meeting.id,
        author_id=principal.user.id,
        body=payload.body,
        is_private=payload.is_private,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return MeetingNoteResponse.model_validate(note)


@router.get("/meetings/{meeting_id}/notes", response_model=list[MeetingNoteResponse])
def list_meeting_notes(meeting_id: UUID, principal: CurrentPrincipal, db: DbSession) -> list[MeetingNoteResponse]:
    meeting = db.get(Meeting, meeting_id)
    if meeting is None or not _meeting_visible(db, principal, meeting):
        raise HTTPException(status_code=404, detail="Meeting not found")
    query = select(MeetingNote).where(MeetingNote.meeting_id == meeting.id)
    if principal.role.key not in {"admin", "ceo"}:
        query = query.where((MeetingNote.is_private.is_(False)) | (MeetingNote.author_id == principal.user.id))
    notes = db.scalars(query.order_by(MeetingNote.created_at)).all()
    return [MeetingNoteResponse.model_validate(note) for note in notes]


@router.post("/meetings/{meeting_id}/actions", response_model=MeetingActionResponse, status_code=status.HTTP_201_CREATED)
def create_meeting_action(
    meeting_id: UUID,
    payload: MeetingActionCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> MeetingActionResponse:
    meeting = db.get(Meeting, meeting_id)
    if meeting is None or not _meeting_visible(db, principal, meeting):
        raise HTTPException(status_code=404, detail="Meeting not found")
    if principal.role.key not in {"admin", "team_lead"} or meeting.organizer_id != principal.user.id:
        raise HTTPException(status_code=403, detail="Permission denied")
    if db.scalar(
        select(MeetingParticipant.id).where(
            MeetingParticipant.meeting_id == meeting.id,
            MeetingParticipant.user_id == payload.owner_id,
        )
    ) is None:
        raise HTTPException(status_code=422, detail="Action owner must be a meeting participant")
    action = MeetingActionItem(
        meeting_id=meeting.id,
        owner_id=payload.owner_id,
        title=payload.title.strip(),
        due_at=payload.due_at,
    )
    db.add(action)
    notify_user(db, payload.owner_id, "meeting.action", "Meeting action assigned", action.title, "meeting_action", action.id)
    db.commit()
    db.refresh(action)
    return MeetingActionResponse.model_validate(action)


def _announcement_visible(db, principal: Principal, announcement: Announcement) -> bool:
    if announcement.status != "published":
        return False
    now = datetime.now(timezone.utc)
    if announcement.expires_at and announcement.expires_at <= now:
        return False
    if announcement.scope_type == "company":
        return True
    if announcement.scope_type == "role":
        role = db.get(Role, announcement.scope_id) if announcement.scope_id else None
        return role is not None and role.id == principal.role.id
    if announcement.scope_type == "team":
        return announcement.scope_id in set(db.scalars(_teams_for(principal.user.id)).all())
    if announcement.scope_type == "department":
        profile = db.get(EmployeeProfile, principal.user.id)
        return profile is not None and profile.department_id == announcement.scope_id
    return False


@router.get("/announcements", response_model=list[AnnouncementResponse])
def list_announcements(principal: CurrentPrincipal, db: DbSession) -> list[AnnouncementResponse]:
    rows = db.scalars(
        select(Announcement).where(Announcement.status == "published").order_by(Announcement.published_at.desc())
    ).all()
    visible = [announcement for announcement in rows if _announcement_visible(db, principal, announcement)]
    reads = set(
        db.scalars(
            select(AnnouncementRead.announcement_id).where(
                AnnouncementRead.user_id == principal.user.id,
                AnnouncementRead.announcement_id.in_([item.id for item in visible]),
            )
        ).all()
    ) if visible else set()
    return [
        AnnouncementResponse(
            id=item.id,
            title=item.title,
            body=item.body,
            created_by_id=item.created_by_id,
            scope_type=item.scope_type,
            scope_id=item.scope_id,
            status=item.status,
            published_at=item.published_at,
            expires_at=item.expires_at,
            is_read=item.id in reads,
            created_at=item.created_at,
        )
        for item in visible
    ]


@router.post("/announcements", response_model=AnnouncementResponse, status_code=status.HTTP_201_CREATED)
def create_announcement(
    payload: AnnouncementCreate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> AnnouncementResponse:
    if payload.expires_at and payload.publish_at and payload.expires_at <= payload.publish_at:
        raise HTTPException(status_code=422, detail="Expiration must be after publication")
    if principal.role.key in {"admin", "ceo"}:
        allowed = has_permission(db, principal.user.id, principal.role.id, "announcements.publish")
    elif principal.role.key == "team_lead":
        allowed = (
            payload.scope_type == "team"
            and has_permission(db, principal.user.id, principal.role.id, "announcements.publish.team")
            and payload.scope_id in set(db.scalars(_teams_for(principal.user.id)).all())
        )
    else:
        allowed = False
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission denied")
    now = datetime.now(timezone.utc)
    publish_at = payload.publish_at or now
    status_value = "scheduled" if publish_at > now else "published"
    announcement = Announcement(
        title=payload.title.strip(),
        body=payload.body,
        created_by_id=principal.user.id,
        scope_type=payload.scope_type,
        scope_id=payload.scope_id,
        status=status_value,
        published_at=publish_at if status_value == "published" else None,
        expires_at=payload.expires_at,
    )
    db.add(announcement)
    if status_value == "published":
        if payload.scope_type == "company":
            recipient_ids = db.scalars(select(User.id).where(User.is_active.is_(True))).all()
        elif payload.scope_type == "team":
            recipient_ids = db.scalars(
                select(team_members.c.user_id).where(team_members.c.team_id == payload.scope_id)
            ).all()
        elif payload.scope_type == "department":
            recipient_ids = db.scalars(
                select(EmployeeProfile.user_id).where(EmployeeProfile.department_id == payload.scope_id)
            ).all()
        else:
            recipient_ids = db.scalars(
                select(user_roles.c.user_id).where(user_roles.c.role_id == payload.scope_id)
            ).all()
        for recipient_id in set(recipient_ids) - {principal.user.id}:
            notify_user(
                db,
                recipient_id,
                "announcement.published",
                announcement.title,
                announcement.body[:1000],
                "announcement",
                announcement.id,
            )
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="announcement.created",
        resource_type="announcement",
        resource_id=announcement.id,
        new_values={"scope_type": announcement.scope_type, "status": status_value},
    )
    db.commit()
    db.refresh(announcement)
    return AnnouncementResponse(
        id=announcement.id,
        title=announcement.title,
        body=announcement.body,
        created_by_id=announcement.created_by_id,
        scope_type=announcement.scope_type,
        scope_id=announcement.scope_id,
        status=announcement.status,
        published_at=announcement.published_at,
        expires_at=announcement.expires_at,
        is_read=False,
        created_at=announcement.created_at,
    )


@router.patch("/announcements/{announcement_id}", response_model=AnnouncementResponse)
def update_announcement(
    announcement_id: UUID,
    payload: AnnouncementUpdate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> AnnouncementResponse:
    announcement = db.get(Announcement, announcement_id)
    if announcement is None:
        raise HTTPException(status_code=404, detail="Announcement not found")
    can_manage = principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "announcements.publish"
    )
    if not can_manage and not (
        principal.role.key == "team_lead"
        and announcement.created_by_id == principal.user.id
        and has_permission(db, principal.user.id, principal.role.id, "announcements.publish.team")
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    if payload.title is not None:
        announcement.title = payload.title.strip()
    if payload.body is not None:
        announcement.body = payload.body
    if payload.scope_type is not None:
        announcement.scope_type = payload.scope_type
    if payload.scope_id is not None:
        announcement.scope_id = payload.scope_id
    if payload.publish_at is not None:
        now = datetime.now(timezone.utc)
        announcement.published_at = payload.publish_at if payload.publish_at <= now else None
        announcement.status = "scheduled" if payload.publish_at > now else "published"
    if payload.expires_at is not None:
        announcement.expires_at = payload.expires_at
    if announcement.expires_at and announcement.published_at and announcement.expires_at <= announcement.published_at:
        raise HTTPException(status_code=422, detail="Expiration must be after publication")
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="announcement.updated",
        resource_type="announcement",
        resource_id=announcement.id,
        new_values={"status": announcement.status, "scope_type": announcement.scope_type},
    )
    db.commit()
    db.refresh(announcement)
    return AnnouncementResponse(
        id=announcement.id,
        title=announcement.title,
        body=announcement.body,
        created_by_id=announcement.created_by_id,
        scope_type=announcement.scope_type,
        scope_id=announcement.scope_id,
        status=announcement.status,
        published_at=announcement.published_at,
        expires_at=announcement.expires_at,
        is_read=False,
        created_at=announcement.created_at,
    )


@router.post("/announcements/{announcement_id}/publish", response_model=AnnouncementResponse)
def publish_announcement(
    announcement_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> AnnouncementResponse:
    announcement = db.get(Announcement, announcement_id)
    if announcement is None:
        raise HTTPException(status_code=404, detail="Announcement not found")
    if principal.role.key not in {"admin", "ceo"} or not has_permission(
        db, principal.user.id, principal.role.id, "announcements.publish"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    now = datetime.now(timezone.utc)
    if announcement.expires_at and announcement.expires_at <= now:
        raise HTTPException(status_code=409, detail="Expired announcements cannot be published")
    announcement.status = "published"
    announcement.published_at = now
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="announcement.published",
        resource_type="announcement",
        resource_id=announcement.id,
    )
    db.commit()
    db.refresh(announcement)
    return AnnouncementResponse(
        id=announcement.id,
        title=announcement.title,
        body=announcement.body,
        created_by_id=announcement.created_by_id,
        scope_type=announcement.scope_type,
        scope_id=announcement.scope_id,
        status=announcement.status,
        published_at=announcement.published_at,
        expires_at=announcement.expires_at,
        is_read=False,
        created_at=announcement.created_at,
    )


@router.post("/announcements/{announcement_id}/unpublish", response_model=AnnouncementResponse)
def unpublish_announcement(
    announcement_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> AnnouncementResponse:
    announcement = db.get(Announcement, announcement_id)
    if announcement is None:
        raise HTTPException(status_code=404, detail="Announcement not found")
    if principal.role.key not in {"admin", "ceo"} or not has_permission(
        db, principal.user.id, principal.role.id, "announcements.publish"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    announcement.status = "archived"
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="announcement.unpublished",
        resource_type="announcement",
        resource_id=announcement.id,
    )
    db.commit()
    db.refresh(announcement)
    return AnnouncementResponse(
        id=announcement.id,
        title=announcement.title,
        body=announcement.body,
        created_by_id=announcement.created_by_id,
        scope_type=announcement.scope_type,
        scope_id=announcement.scope_id,
        status=announcement.status,
        published_at=announcement.published_at,
        expires_at=announcement.expires_at,
        is_read=False,
        created_at=announcement.created_at,
    )


@router.delete("/announcements/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_announcement(
    announcement_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> None:
    announcement = db.get(Announcement, announcement_id)
    if announcement is None:
        raise HTTPException(status_code=404, detail="Announcement not found")
    if principal.role.key not in {"admin", "ceo"} or not has_permission(
        db, principal.user.id, principal.role.id, "announcements.publish"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="announcement.deleted",
        resource_type="announcement",
        resource_id=announcement.id,
        old_values={"title": announcement.title, "status": announcement.status},
    )
    for row in db.scalars(
        select(AnnouncementRead).where(AnnouncementRead.announcement_id == announcement.id)
    ).all():
        db.delete(row)
    db.delete(announcement)
    db.commit()


@router.post("/announcements/{announcement_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_announcement_read(
    announcement_id: UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> None:
    announcement = db.get(Announcement, announcement_id)
    if announcement is None or not _announcement_visible(db, principal, announcement):
        raise HTTPException(status_code=404, detail="Announcement not found")
    existing = db.scalar(
        select(AnnouncementRead.id).where(
            AnnouncementRead.announcement_id == announcement_id,
            AnnouncementRead.user_id == principal.user.id,
        )
    )
    if existing is None:
        db.add(AnnouncementRead(announcement_id=announcement_id, user_id=principal.user.id))
        db.commit()


@router.get("/notifications", response_model=list[NotificationResponse])
def list_notifications(principal: CurrentPrincipal, db: DbSession) -> list[NotificationResponse]:
    rows = db.scalars(
        select(Notification)
        .where(Notification.recipient_id == principal.user.id)
        .order_by(Notification.created_at.desc())
        .limit(100)
    ).all()
    return [NotificationResponse.model_validate(row) for row in rows]


@router.post("/notifications/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_notification_read(
    notification_id: UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> None:
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.recipient_id == principal.user.id,
        )
    )
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.commit()


@router.get("/approvals", response_model=list[ApprovalResponse])
def list_approvals(principal: CurrentPrincipal, db: DbSession) -> list[ApprovalResponse]:
    query = (
        select(ApprovalRequest)
        .outerjoin(ApprovalStep, ApprovalStep.approval_request_id == ApprovalRequest.id)
        .where(
            (ApprovalRequest.requested_by_id == principal.user.id)
            | (ApprovalStep.approver_id == principal.user.id)
        )
        .order_by(ApprovalRequest.created_at.desc())
    )
    rows = db.scalars(query).unique().all()
    assigned_pending = set(
        db.scalars(
            select(ApprovalStep.approval_request_id).where(
                ApprovalStep.approver_id == principal.user.id,
                ApprovalStep.decision == "pending",
            )
        ).all()
    )
    return [
        ApprovalResponse.model_validate(row).model_copy(update={"can_decide": row.id in assigned_pending})
        for row in rows
    ]


@router.post("/approvals", response_model=ApprovalResponse, status_code=status.HTTP_201_CREATED)
def create_approval_request(
    payload: ApprovalCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> ApprovalResponse:
    if payload.request_type == "project_closure":
        raise HTTPException(status_code=422, detail="Use the project closure request workflow")
    if principal.role.key == "admin":
        can_configure = has_permission(db, principal.user.id, principal.role.id, "approvals.configure")
    elif principal.role.key == "team_lead":
        can_configure = (
            payload.scope_type == "team"
            and has_permission(db, principal.user.id, principal.role.id, "approvals.configure.team")
            and payload.scope_id in set(db.scalars(_teams_for(principal.user.id)).all())
        )
    else:
        can_configure = False
    if not can_configure:
        raise HTTPException(status_code=403, detail="Permission denied")
    approvers = [db.get(User, approver_id) for approver_id in set(payload.approver_ids)]
    if not approvers or any(approver is None or not approver.is_active for approver in approvers):
        raise HTTPException(status_code=422, detail="Approvers must be active accounts")
    if principal.user.id in set(payload.approver_ids):
        raise HTTPException(status_code=422, detail="Requester cannot approve their own request")
    approval = ApprovalRequest(
        request_type=payload.request_type,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        requested_by_id=principal.user.id,
        scope_type=payload.scope_type,
        scope_id=payload.scope_id,
        payload=payload.payload,
    )
    db.add(approval)
    db.flush()
    for step_order, approver_id in enumerate(dict.fromkeys(payload.approver_ids), start=1):
        db.add(
            ApprovalStep(
                approval_request_id=approval.id,
                step_order=step_order,
                approver_id=approver_id,
            )
        )
        notify_user(db, approver_id, "approval.pending", "Approval requested", payload.request_type, "approval", approval.id)
    db.commit()
    db.refresh(approval)
    return ApprovalResponse.model_validate(approval)


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalResponse)
def decide_approval(
    approval_id: UUID,
    payload: ApprovalDecision,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> ApprovalResponse:
    permission_key = "approvals.execute" if principal.role.key == "ceo" else "approvals.execute.assigned"
    if principal.role.key not in {"admin", "team_lead", "ceo"} or not has_permission(
        db, principal.user.id, principal.role.id, permission_key
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    step = db.scalar(
        select(ApprovalStep)
        .where(
            ApprovalStep.approval_request_id == approval_id,
            ApprovalStep.approver_id == principal.user.id,
            ApprovalStep.decision == "pending",
        )
        .order_by(ApprovalStep.step_order)
        .with_for_update()
    )
    approval = db.scalar(select(ApprovalRequest).where(ApprovalRequest.id == approval_id).with_for_update())
    if step is None or approval is None or approval.status != "pending":
        raise HTTPException(status_code=404, detail="Pending approval not found")
    if principal.role.key == "team_lead":
        if approval.scope_type != "team" or approval.scope_id not in set(db.scalars(_teams_for(principal.user.id)).all()):
            raise HTTPException(status_code=403, detail="Approval is outside your team scope")
    if payload.decision == "rejected" and not (payload.reason and payload.reason.strip()):
        raise HTTPException(status_code=422, detail="A reason is required when rejecting")
    earlier = db.scalar(
        select(ApprovalStep.id).where(
            ApprovalStep.approval_request_id == approval_id,
            ApprovalStep.step_order < step.step_order,
            ApprovalStep.decision != "approved",
        )
    )
    if earlier:
        raise HTTPException(status_code=409, detail="Earlier approval steps are still pending")
    now = datetime.now(timezone.utc)
    step.decision = payload.decision
    step.reason = payload.reason
    step.decided_at = now
    if payload.decision == "rejected":
        approval.status = "rejected"
        approval.decided_at = now
    else:
        remaining = db.scalar(
            select(func.count(ApprovalStep.id)).where(
                ApprovalStep.approval_request_id == approval_id,
                ApprovalStep.decision == "pending",
                ApprovalStep.id != step.id,
            )
        ) or 0
        if remaining == 0:
            approval.status = "approved"
            approval.decided_at = now
    if approval.request_type == "project_closure" and approval.status == "approved":
        if principal.role.key != "admin" or approval.resource_type != "project" or approval.resource_id is None:
            raise HTTPException(status_code=403, detail="Project closure requires Admin approval")
        project = db.scalar(select(Project).where(Project.id == approval.resource_id).with_for_update())
        if project is None or project.archived_at is not None or project.team_id != approval.scope_id:
            raise HTTPException(status_code=409, detail="Project is no longer available for closure")
        old_status = project.status
        project.status = "archived"
        project.archived_at = now
        record_audit(
            db,
            request,
            actor_id=principal.user.id,
            action="project.archived",
            resource_type="project",
            resource_id=project.id,
            old_values={"status": old_status, "archived_at": None},
            new_values={"status": project.status, "archived_at": now.isoformat(), "approval_id": str(approval.id)},
        )
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action=f"approval.{payload.decision}",
        resource_type="approval_request",
        resource_id=approval.id,
        old_values={"status": "pending"},
        new_values={"status": approval.status, "reason": payload.reason},
    )
    requester_id = approval.requested_by_id
    notify_user(db, requester_id, "approval.updated", "Approval updated", approval.status, "approval", approval.id)
    db.commit()
    db.refresh(approval)
    return ApprovalResponse.model_validate(approval)