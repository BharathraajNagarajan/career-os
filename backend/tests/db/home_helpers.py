import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.db.auth_helpers import Persona
from tests.db.contact_helpers import insert_row

NOW = datetime(2026, 11, 20, 3, 0, tzinfo=UTC)


def utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def add_company(
    session: Session, user_id: uuid.UUID, name: str, *, strategic_priority: str = "normal"
) -> uuid.UUID:
    return insert_row(
        session,
        "companies",
        user_id=user_id,
        name=name,
        normalized_name=name.lower(),
        strategic_priority=strategic_priority,
        origin="user",
    )


def add_opportunity(
    session: Session,
    user_id: uuid.UUID,
    *,
    title: str | None = "Synthetic Role",
    company_id: uuid.UUID | None = None,
    status: str = "new",
    priority: str = "normal",
    discovered_at: datetime | None = None,
) -> uuid.UUID:
    artifact_id = insert_row(
        session,
        "artifacts",
        user_id=user_id,
        kind="jd_snapshot",
        storage_key=f"synthetic/{uuid.uuid4()}",
        sha256=os.urandom(32),
        mime_type="text/plain",
        byte_size=1,
        original_filename="jd.txt",
    )
    values: dict[str, Any] = {
        "user_id": user_id,
        "title": title,
        "company_id": company_id,
        "status": status,
        "priority": priority,
        "source": "manual_paste",
        "jd_artifact_id": artifact_id,
        "locations": {},
        "extraction_status": "succeeded",
    }
    if discovered_at is not None:
        values["discovered_at"] = discovered_at
    return insert_row(session, "opportunities", **values)


def add_application(
    session: Session,
    user_id: uuid.UUID,
    opportunity_id: uuid.UUID,
    *,
    stage: str = "applied",
    is_terminal: bool = False,
    applied_at: datetime | None = None,
) -> uuid.UUID:
    return insert_row(
        session,
        "applications",
        user_id=user_id,
        opportunity_id=opportunity_id,
        stage=stage,
        is_terminal=is_terminal,
        applied_at=applied_at or datetime.now(UTC),
    )


def add_application_event(
    session: Session,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    event_type: str,
    occurred_at: datetime,
    *,
    voids_event_id: uuid.UUID | None = None,
) -> uuid.UUID:
    return insert_row(
        session,
        "domain_events",
        user_id=user_id,
        aggregate_type="application",
        aggregate_id=application_id,
        event_type=event_type,
        occurred_at=occurred_at,
        actor="user",
        payload={"schema_version": 1},
        voids_event_id=voids_event_id,
    )


def add_action(
    session: Session,
    user_id: uuid.UUID,
    *,
    title: str = "Synthetic action",
    kind: str = "custom",
    due_at: datetime | None = None,
    status: str = "open",
    snoozed_until: datetime | None = None,
    opportunity_id: uuid.UUID | None = None,
    contact_id: uuid.UUID | None = None,
) -> uuid.UUID:
    return insert_row(
        session,
        "recruiting_actions",
        user_id=user_id,
        kind=kind,
        title=title,
        due_at=due_at,
        status=status,
        snoozed_until=snoozed_until,
        opportunity_id=opportunity_id,
        contact_id=contact_id,
        origin="user",
    )


def add_contact(session: Session, user_id: uuid.UUID, name: str = "Synthetic Contact") -> uuid.UUID:
    return insert_row(
        session,
        "contacts",
        user_id=user_id,
        full_name=name,
        emails={"schema_version": 1, "items": []},
    )


def add_interaction(
    session: Session,
    user_id: uuid.UUID,
    contact_id: uuid.UUID,
    *,
    occurred_at: datetime,
    direction: str = "inbound",
    channel: str = "email",
    opportunity_id: uuid.UUID | None = None,
) -> uuid.UUID:
    return insert_row(
        session,
        "interactions",
        user_id=user_id,
        contact_id=contact_id,
        channel=channel,
        direction=direction,
        occurred_at=occurred_at,
        opportunity_id=opportunity_id,
    )


def add_review_item(
    session: Session, user_id: uuid.UUID, *, source: str = "extraction", status: str = "pending"
) -> uuid.UUID:
    values: dict[str, Any] = {
        "user_id": user_id,
        "source": source,
        "proposal_type": "skill",
        "proposed_payload": {"schema_version": 1, "name": "Synthetic skill"},
        "status": status,
    }
    if status != "pending":
        values["decided_at"] = datetime.now(UTC)
    return insert_row(session, "review_items", **values)


def row_counts(session: Session, tables: list[str]) -> dict[str, int]:
    session.rollback()
    return {
        table: session.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()  # noqa: S608
        for table in tables
    }


def days_ago(now: datetime, days: float) -> datetime:
    return now - timedelta(days=days)


class Clock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def __call__(self, session: Session) -> datetime:
        return self.moment


def get_home(persona: Persona, tz: str | None = None) -> dict[str, Any]:
    response = persona.request("GET", "/api/v1/home", params={"tz": tz} if tz else None)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body
