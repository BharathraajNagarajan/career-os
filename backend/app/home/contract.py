import uuid
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from enum import StrEnum
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import ColumnElement, case
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.db.models import Priority

GROUP_LIMIT = 5
SOON_DAYS = 7
RECENT_DAYS = 7


class HomeGroup(StrEnum):
    NOW = "now"
    PIPELINE = "pipeline"
    DECIDE = "decide"
    REVIEW = "review"
    RELATIONSHIPS = "relationships"


class AttentionKind(StrEnum):
    ACTION_DUE = "action_due"
    INTERVIEW_UPCOMING = "interview_upcoming"
    REVIEW_PENDING = "review_pending"
    STAGE_CHANGED = "stage_changed"
    DECISION_NEEDED = "decision_needed"
    FOLLOW_UP_DUE = "follow_up_due"
    INBOUND_INTERACTION = "inbound_interaction"


class Urgency(StrEnum):
    NOW = "now"
    SOON = "soon"
    LATER = "later"


class PrimaryAction(StrEnum):
    OPEN = "open"
    CONFIRM = "confirm"
    COMPLETE = "complete"
    DECIDE = "decide"


class EntityType(StrEnum):
    OPPORTUNITY = "opportunity"
    APPLICATION = "application"
    CONTACT = "contact"
    ACTION = "action"
    INTERACTION = "interaction"
    REVIEW_SOURCE = "review_source"


class EntityRef(BaseModel):
    type: EntityType
    id: str


class AttentionItem(BaseModel):
    kind: AttentionKind
    urgency: Urgency
    title: str
    subtitle: str
    entity_ref: EntityRef
    entity_version: int | None = None
    primary_action: PrimaryAction
    at: AwareDatetime


class GroupResponse(BaseModel):
    key: HomeGroup
    items: list[AttentionItem]
    total: int
    counts: dict[str, int]
    error_code: str | None


class HomeResponse(BaseModel):
    generated_at: AwareDatetime
    tz: str
    groups: list[GroupResponse] = Field(min_length=1)


@dataclass(frozen=True)
class Window:
    now: datetime
    tz: ZoneInfo
    today_start: datetime
    today_end: datetime
    soon_end: datetime
    recent_start: datetime

    @classmethod
    def at(cls, now: datetime, tz: ZoneInfo) -> "Window":
        local_today = now.astimezone(tz).date()

        def midnight(days: int) -> datetime:
            return datetime.combine(local_today + timedelta(days=days), time.min, tzinfo=tz)

        return cls(
            now=now,
            tz=tz,
            today_start=midnight(0),
            today_end=midnight(1),
            soon_end=midnight(1 + SOON_DAYS),
            recent_start=now - timedelta(days=RECENT_DAYS),
        )


@dataclass(frozen=True)
class ProviderContext:
    session: Session
    user_id: uuid.UUID
    window: Window


@dataclass(frozen=True)
class Candidate:
    item: AttentionItem
    priority: Priority = Priority.NORMAL
    strategic_priority: Priority = Priority.NORMAL


@dataclass(frozen=True)
class ProviderResult:
    candidates: list[Candidate]
    total: int
    counts: dict[str, int] = field(default_factory=dict)


class AttentionProvider(Protocol):
    name: str
    group: HomeGroup
    newest_first: bool

    def collect(self, context: ProviderContext) -> ProviderResult: ...


PRIORITY_RANK = {Priority.HIGH: 0, Priority.NORMAL: 1, Priority.LOW: 2}
URGENCY_RANK = {Urgency.NOW: 0, Urgency.SOON: 1, Urgency.LATER: 2}


def priority_order(column: ColumnElement[Any] | InstrumentedAttribute[Any]) -> ColumnElement[int]:
    return case(
        {priority.value: rank for priority, rank in PRIORITY_RANK.items()},
        value=column,
        else_=len(PRIORITY_RANK),
    )
