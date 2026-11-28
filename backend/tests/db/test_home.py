from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import AuthSettings, Settings, get_auth_settings
from app.home.contract import HomeGroup, ProviderContext, ProviderResult
from app.home.registry import HomeRegistry
from app.home_registry import build_home_registry
from app.main import create_app
from tests.auth.fake_idp import FakeIdentityProvider
from tests.db.auth_helpers import Persona, make_persona
from tests.db.home_helpers import (
    add_action,
    add_application,
    add_application_event,
    add_company,
    add_contact,
    add_interaction,
    add_opportunity,
    add_review_item,
    row_counts,
    utc,
)

pytestmark = pytest.mark.db

NOW = utc(2026, 11, 20, 3, 0)
LOS_ANGELES = "America/Los_Angeles"
BACKEND = Path(__file__).resolve().parents[2]


class Clock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def __call__(self, session: Session) -> datetime:
        return self.moment


@pytest.fixture
def clock() -> Clock:
    return Clock(NOW)


@pytest.fixture
def home_app(
    db_settings: Settings,
    app_sessions: sessionmaker[Session],
    idp: FakeIdentityProvider,
    auth_settings: AuthSettings,
    clock: Clock,
) -> FastAPI:
    application = create_app(
        db_settings, session_factory=app_sessions, identity_provider=idp, home_clock=clock
    )
    application.dependency_overrides[get_auth_settings] = lambda: auth_settings
    return application


@pytest.fixture
def a(home_app: FastAPI, idp: FakeIdentityProvider) -> Persona:
    return make_persona(home_app, idp, "a")


@pytest.fixture
def b(home_app: FastAPI, idp: FakeIdentityProvider) -> Persona:
    return make_persona(home_app, idp, "b")


def get_home(persona: Persona, tz: str | None = None) -> dict[str, Any]:
    response = persona.request("GET", "/api/v1/home", params={"tz": tz} if tz else None)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def group(body: dict[str, Any], key: HomeGroup) -> dict[str, Any]:
    found: dict[str, Any] = next(row for row in body["groups"] if row["key"] == key.value)
    return found


def ids(body: dict[str, Any], key: HomeGroup) -> list[str]:
    return [item["entity_ref"]["id"] for item in group(body, key)["items"]]


def commit(session: Session) -> None:
    session.commit()


def test_a_new_user_sees_every_group_empty_in_a_fixed_order(a: Persona) -> None:
    body = get_home(a)

    assert [row["key"] for row in body["groups"]] == [
        "now",
        "pipeline",
        "decide",
        "review",
        "relationships",
    ]
    assert all(row["items"] == [] and row["total"] == 0 for row in body["groups"])
    assert all(row["counts"] == {} and row["error_code"] is None for row in body["groups"])
    assert body["generated_at"].startswith("2026-11-20T03:00:00")
    assert body["tz"] == "UTC"


def test_timezone_defaults_to_utc_and_invalid_names_are_rejected(a: Persona) -> None:
    assert get_home(a, LOS_ANGELES)["tz"] == LOS_ANGELES
    for bad in ("Not/AZone", "../etc/passwd", "x" * 80, ""):
        response = a.request("GET", "/api/v1/home", params={"tz": bad})
        assert response.status_code == 422, bad


def test_today_overdue_and_soon_follow_the_callers_time_zone(
    a: Persona, owner_session: Session
) -> None:
    overdue = add_action(owner_session, a.user_id, due_at=utc(2026, 11, 18, 12))
    early_today = add_action(owner_session, a.user_id, due_at=utc(2026, 11, 20, 7))
    straddling = add_action(owner_session, a.user_id, due_at=utc(2026, 11, 20, 9))
    interview = add_action(
        owner_session, a.user_id, kind="attend_interview", due_at=utc(2026, 11, 20, 10)
    )
    tomorrow_utc = add_action(owner_session, a.user_id, due_at=utc(2026, 11, 21, 1))
    commit(owner_session)

    utc_view = group(get_home(a, "UTC"), HomeGroup.NOW)
    la_view = group(get_home(a, LOS_ANGELES), HomeGroup.NOW)

    assert [(i["entity_ref"]["id"], i["urgency"]) for i in utc_view["items"]] == [
        (str(overdue), "now"),
        (str(early_today), "now"),
        (str(straddling), "now"),
        (str(interview), "now"),
    ]
    assert str(tomorrow_utc) not in [i["entity_ref"]["id"] for i in utc_view["items"]]
    assert [(i["entity_ref"]["id"], i["urgency"]) for i in la_view["items"]] == [
        (str(overdue), "now"),
        (str(early_today), "now"),
        (str(interview), "soon"),
    ]


def test_soon_window_covers_the_next_seven_local_days_for_scheduled_kinds(
    a: Persona, owner_session: Session
) -> None:
    inside_both = add_action(
        owner_session, a.user_id, kind="complete_assessment", due_at=utc(2026, 11, 27, 7, 59)
    )
    utc_only = add_action(
        owner_session, a.user_id, kind="complete_assessment", due_at=utc(2026, 11, 27, 8, 0)
    )
    outside_both = add_action(
        owner_session, a.user_id, kind="complete_assessment", due_at=utc(2026, 11, 28, 0, 0)
    )
    plain = add_action(owner_session, a.user_id, kind="custom", due_at=utc(2026, 11, 22, 12))
    commit(owner_session)

    utc_ids = ids(get_home(a, "UTC"), HomeGroup.NOW)
    la_ids = ids(get_home(a, LOS_ANGELES), HomeGroup.NOW)

    assert utc_ids == [str(inside_both), str(utc_only)]
    assert la_ids == [str(inside_both)]
    assert str(outside_both) not in utc_ids + la_ids
    assert str(plain) not in utc_ids + la_ids


def test_now_excludes_every_state_that_should_not_nag(a: Persona, owner_session: Session) -> None:
    due = utc(2026, 11, 19, 12)
    visible = add_action(owner_session, a.user_id, due_at=due)
    woken = add_action(
        owner_session, a.user_id, due_at=due, status="snoozed", snoozed_until=utc(2026, 11, 20, 1)
    )
    add_action(
        owner_session, a.user_id, due_at=due, status="snoozed", snoozed_until=utc(2026, 11, 20, 4)
    )
    for status in ("done", "dismissed", "superseded"):
        add_action(owner_session, a.user_id, due_at=due, status=status)
    add_action(owner_session, a.user_id, due_at=None)
    commit(owner_session)

    body = get_home(a)

    assert sorted(ids(body, HomeGroup.NOW)) == sorted([str(visible), str(woken)])
    assert group(body, HomeGroup.NOW)["total"] == 2


def test_follow_ups_and_replies_live_only_in_relationships(
    a: Persona, owner_session: Session
) -> None:
    follow_up = add_action(owner_session, a.user_id, kind="follow_up", due_at=utc(2026, 11, 19))
    reply = add_action(owner_session, a.user_id, kind="reply", due_at=utc(2026, 11, 20, 1))
    custom = add_action(owner_session, a.user_id, kind="custom", due_at=utc(2026, 11, 19, 5))
    add_action(owner_session, a.user_id, kind="follow_up", due_at=utc(2026, 11, 22))
    commit(owner_session)

    body = get_home(a)

    assert ids(body, HomeGroup.NOW) == [str(custom)]
    assert ids(body, HomeGroup.RELATIONSHIPS) == [str(follow_up), str(reply)]
    assert {item["kind"] for item in group(body, HomeGroup.RELATIONSHIPS)["items"]} == {
        "follow_up_due"
    }


def test_each_entity_appears_in_exactly_one_group(a: Persona, owner_session: Session) -> None:
    company = add_company(owner_session, a.user_id, "Synthetic Co", strategic_priority="high")
    decide_me = add_opportunity(owner_session, a.user_id, company_id=company, status="new")
    applied = add_opportunity(owner_session, a.user_id, company_id=company, status="applied")
    application = add_application(owner_session, a.user_id, applied)
    add_application_event(
        owner_session, a.user_id, application, "APPLICATION_SUBMITTED", utc(2026, 11, 19)
    )
    add_application_event(
        owner_session, a.user_id, application, "ASSESSMENT_RECEIVED", utc(2026, 11, 19, 6)
    )
    contact = add_contact(owner_session, a.user_id)
    for hours in (1, 2, 3):
        add_interaction(owner_session, a.user_id, contact, occurred_at=NOW - timedelta(hours=hours))
    add_action(owner_session, a.user_id, due_at=utc(2026, 11, 19), opportunity_id=applied)
    add_action(owner_session, a.user_id, kind="follow_up", due_at=utc(2026, 11, 19))
    add_review_item(owner_session, a.user_id)
    commit(owner_session)

    body = get_home(a)
    seen = [
        (item["entity_ref"]["type"], item["entity_ref"]["id"])
        for row in body["groups"]
        for item in row["items"]
    ]

    assert len(seen) == len(set(seen))
    assert ("opportunity", str(decide_me)) in seen
    assert ids(body, HomeGroup.PIPELINE) == [str(application)]
    assert str(contact) in ids(body, HomeGroup.RELATIONSHIPS)
    assert ids(body, HomeGroup.RELATIONSHIPS).count(str(contact)) == 1


def test_pipeline_counts_active_applications_by_stage_and_lists_recent_changes(
    a: Persona, owner_session: Session
) -> None:
    def application(stage: str, *, terminal: bool = False) -> Any:
        opportunity = add_opportunity(owner_session, a.user_id, status="applied")
        return add_application(
            owner_session, a.user_id, opportunity, stage=stage, is_terminal=terminal
        )

    fresh = application("interviewing")
    application("interviewing")
    stale = application("applied")
    application("rejected", terminal=True)
    add_application_event(
        owner_session, a.user_id, fresh, "INTERVIEW_SCHEDULED", NOW - timedelta(days=2)
    )
    add_application_event(
        owner_session, a.user_id, stale, "APPLICATION_SUBMITTED", NOW - timedelta(days=8)
    )
    commit(owner_session)

    pipeline = group(get_home(a), HomeGroup.PIPELINE)

    assert pipeline["counts"] == {"interviewing": 2, "applied": 1}
    assert [item["entity_ref"]["id"] for item in pipeline["items"]] == [str(fresh)]
    assert pipeline["items"][0]["kind"] == "stage_changed"
    assert pipeline["items"][0]["subtitle"] == "Interview scheduled"


def test_pipeline_ignores_voided_events_and_keeps_the_newest_live_one(
    a: Persona, owner_session: Session
) -> None:
    opportunity = add_opportunity(owner_session, a.user_id, status="applied")
    application = add_application(owner_session, a.user_id, opportunity)
    older = add_application_event(
        owner_session, a.user_id, application, "ASSESSMENT_RECEIVED", NOW - timedelta(days=3)
    )
    newer = add_application_event(
        owner_session, a.user_id, application, "INTERVIEW_SCHEDULED", NOW - timedelta(days=1)
    )
    add_application_event(
        owner_session,
        a.user_id,
        application,
        "EVENT_VOIDED",
        NOW - timedelta(hours=1),
        voids_event_id=newer,
    )
    only_voided_opportunity = add_opportunity(owner_session, a.user_id, status="applied")
    only_voided = add_application(owner_session, a.user_id, only_voided_opportunity)
    gone = add_application_event(
        owner_session, a.user_id, only_voided, "APPLICATION_SUBMITTED", NOW - timedelta(days=1)
    )
    add_application_event(
        owner_session,
        a.user_id,
        only_voided,
        "EVENT_VOIDED",
        NOW - timedelta(hours=2),
        voids_event_id=gone,
    )
    commit(owner_session)

    pipeline = group(get_home(a), HomeGroup.PIPELINE)

    assert older != newer
    assert [item["entity_ref"]["id"] for item in pipeline["items"]] == [str(application)]
    assert pipeline["items"][0]["subtitle"] == "Assessment received"
    assert pipeline["total"] == 1


def test_pipeline_lists_the_newest_change_first(a: Persona, owner_session: Session) -> None:
    applications = []
    for hours in (30, 5, 70):
        opportunity = add_opportunity(owner_session, a.user_id, status="applied")
        application = add_application(owner_session, a.user_id, opportunity)
        add_application_event(
            owner_session,
            a.user_id,
            application,
            "APPLICATION_SUBMITTED",
            NOW - timedelta(hours=hours),
        )
        applications.append(application)
    commit(owner_session)

    assert ids(get_home(a), HomeGroup.PIPELINE) == [
        str(applications[1]),
        str(applications[0]),
        str(applications[2]),
    ]


def test_decide_lists_new_opportunities_that_are_high_priority_or_strategic(
    a: Persona, owner_session: Session
) -> None:
    strategic = add_company(owner_session, a.user_id, "Strategic Co", strategic_priority="high")
    plain = add_company(owner_session, a.user_id, "Plain Co")
    by_priority = add_opportunity(
        owner_session, a.user_id, company_id=plain, priority="high", discovered_at=utc(2026, 11, 2)
    )
    by_company = add_opportunity(
        owner_session, a.user_id, company_id=strategic, discovered_at=utc(2026, 11, 1)
    )
    add_opportunity(owner_session, a.user_id, company_id=plain)
    add_opportunity(owner_session, a.user_id, company_id=plain, priority="low")
    add_opportunity(owner_session, a.user_id, company_id=strategic, status="saved")
    add_opportunity(owner_session, a.user_id, company_id=strategic, status="skipped")
    add_opportunity(owner_session, a.user_id, priority="high", status="applied")
    commit(owner_session)

    decide = group(get_home(a), HomeGroup.DECIDE)

    assert [item["entity_ref"]["id"] for item in decide["items"]] == [
        str(by_company),
        str(by_priority),
    ]
    assert decide["total"] == 2
    assert {item["primary_action"] for item in decide["items"]} == {"decide"}
    assert decide["items"][0]["title"] == "Strategic Co · Synthetic Role"


def test_review_counts_pending_items_by_source_without_showing_proposals(
    a: Persona, owner_session: Session
) -> None:
    for _ in range(3):
        add_review_item(owner_session, a.user_id, source="extraction")
    add_review_item(owner_session, a.user_id, source="chat")
    add_review_item(owner_session, a.user_id, source="extraction", status="confirmed")
    add_review_item(owner_session, a.user_id, source="gmail", status="rejected")
    commit(owner_session)

    review = group(get_home(a), HomeGroup.REVIEW)

    assert review["counts"] == {"extraction": 3, "chat": 1}
    assert review["total"] == 2
    titles = {item["entity_ref"]["id"]: item["title"] for item in review["items"]}
    assert titles == {"extraction": "3 proposals to review", "chat": "1 proposal to review"}
    assert "Synthetic skill" not in str(review)


def test_relationships_show_recent_inbound_interactions_once_per_contact(
    a: Persona, owner_session: Session
) -> None:
    recent = add_contact(owner_session, a.user_id, "Recent Contact")
    old = add_contact(owner_session, a.user_id, "Old Contact")
    outbound_only = add_contact(owner_session, a.user_id, "Outbound Contact")
    add_interaction(owner_session, a.user_id, recent, occurred_at=NOW - timedelta(days=2))
    add_interaction(owner_session, a.user_id, recent, occurred_at=NOW - timedelta(days=1))
    add_interaction(owner_session, a.user_id, old, occurred_at=NOW - timedelta(days=8))
    add_interaction(
        owner_session,
        a.user_id,
        outbound_only,
        occurred_at=NOW - timedelta(hours=1),
        direction="outbound",
    )
    commit(owner_session)

    relationships = group(get_home(a), HomeGroup.RELATIONSHIPS)

    assert [item["entity_ref"]["id"] for item in relationships["items"]] == [str(recent)]
    assert relationships["items"][0]["title"] == "Recent Contact"
    assert relationships["items"][0]["subtitle"] == "Email"


def test_ordering_is_deterministic_with_ties_and_uses_priority_then_id(
    a: Persona, owner_session: Session
) -> None:
    due = utc(2026, 11, 19, 12)
    high_company = add_company(owner_session, a.user_id, "High Co", strategic_priority="high")
    high_opportunity = add_opportunity(owner_session, a.user_id, priority="high")
    strategic_opportunity = add_opportunity(owner_session, a.user_id, company_id=high_company)
    low_opportunity = add_opportunity(owner_session, a.user_id, priority="low")
    expected = [
        add_action(owner_session, a.user_id, due_at=due, opportunity_id=high_opportunity),
        add_action(owner_session, a.user_id, due_at=due, opportunity_id=strategic_opportunity),
    ]
    plain = sorted(add_action(owner_session, a.user_id, due_at=due) for _ in range(2))
    expected += plain
    expected.append(
        add_action(owner_session, a.user_id, due_at=due, opportunity_id=low_opportunity)
    )
    commit(owner_session)

    first = ids(get_home(a), HomeGroup.NOW)
    second = ids(get_home(a), HomeGroup.NOW)

    assert first == second == [str(action) for action in expected]


def test_groups_cap_at_five_items_and_report_the_full_total(
    a: Persona, owner_session: Session
) -> None:
    for minute in range(8):
        add_action(owner_session, a.user_id, due_at=utc(2026, 11, 19, 12, minute))
    commit(owner_session)

    now_group = group(get_home(a), HomeGroup.NOW)

    assert len(now_group["items"]) == 5
    assert now_group["total"] == 8


def test_two_users_never_see_each_others_items(
    a: Persona, b: Persona, owner_session: Session
) -> None:
    mine = add_action(owner_session, a.user_id, due_at=utc(2026, 11, 19))
    theirs = add_action(owner_session, b.user_id, due_at=utc(2026, 11, 19))
    add_review_item(owner_session, b.user_id)
    commit(owner_session)

    assert ids(get_home(a), HomeGroup.NOW) == [str(mine)]
    assert ids(get_home(b), HomeGroup.NOW) == [str(theirs)]
    assert group(get_home(a), HomeGroup.REVIEW)["counts"] == {}


def test_action_items_carry_the_version_needed_to_complete_them(
    a: Persona, owner_session: Session
) -> None:
    action = add_action(owner_session, a.user_id, due_at=utc(2026, 11, 19))
    commit(owner_session)

    item = group(get_home(a), HomeGroup.NOW)["items"][0]

    assert item["entity_ref"] == {"type": "action", "id": str(action)}
    assert item["entity_version"] == 1
    assert item["primary_action"] == "complete"
    done = a.request(
        "POST",
        f"/api/v1/actions/{action}/complete",
        json={"expected_state_version": item["entity_version"]},
    )
    assert done.status_code == 200
    assert group(get_home(a), HomeGroup.NOW)["items"] == []


class FailingProvider:
    name = "failing"
    group = HomeGroup.NOW
    newest_first = False

    def collect(self, context: ProviderContext) -> ProviderResult:
        context.session.execute(text("SELECT * FROM table_that_does_not_exist"))
        raise AssertionError("unreachable")


def test_a_failing_provider_marks_its_group_and_spares_the_others(
    db_settings: Settings,
    app_sessions: sessionmaker[Session],
    idp: FakeIdentityProvider,
    auth_settings: AuthSettings,
    clock: Clock,
    owner_session: Session,
) -> None:
    registry = HomeRegistry()
    for provider in build_home_registry().providers:
        if provider.group is HomeGroup.NOW:
            registry.register(FailingProvider())
        else:
            registry.register(provider)
    application = create_app(
        db_settings,
        session_factory=app_sessions,
        identity_provider=idp,
        home_registry=registry,
        home_clock=clock,
    )
    application.dependency_overrides[get_auth_settings] = lambda: auth_settings
    persona = make_persona(application, idp, "a")
    add_review_item(owner_session, persona.user_id)
    commit(owner_session)

    body = get_home(persona)

    assert group(body, HomeGroup.NOW)["error_code"] == "provider_failed"
    assert group(body, HomeGroup.NOW)["items"] == []
    assert group(body, HomeGroup.REVIEW)["error_code"] is None
    assert group(body, HomeGroup.REVIEW)["counts"] == {"extraction": 1}
    assert len(body["groups"]) == 5


def test_a_provider_name_can_only_be_registered_once() -> None:
    registry = build_home_registry()

    with pytest.raises(ValueError, match="already registered"):
        registry.register(registry.providers[0])


def seed_everything(session: Session, user_id: Any, *, copies: int) -> None:
    company = add_company(session, user_id, f"Volume Co {copies}", strategic_priority="high")
    for index in range(copies):
        opportunity = add_opportunity(
            session, user_id, company_id=company, status="applied", priority="high"
        )
        application = add_application(session, user_id, opportunity)
        add_application_event(
            session, user_id, application, "APPLICATION_SUBMITTED", NOW - timedelta(hours=index + 1)
        )
        add_opportunity(session, user_id, company_id=company, priority="high")
        add_action(
            session, user_id, due_at=NOW - timedelta(hours=index + 1), opportunity_id=opportunity
        )
        add_action(session, user_id, kind="follow_up", due_at=NOW - timedelta(hours=index + 1))
        contact = add_contact(session, user_id, f"Volume Contact {index}")
        add_interaction(session, user_id, contact, occurred_at=NOW - timedelta(hours=index + 1))
        add_review_item(session, user_id)
    session.commit()


def count_statements(app_sessions: sessionmaker[Session]) -> Callable[[], int]:
    engine = app_sessions.kw["bind"]
    seen: list[str] = []

    def record(*args: Any) -> None:
        seen.append(args[2])

    event.listen(engine, "before_cursor_execute", record)

    def total() -> int:
        count = len(seen)
        seen.clear()
        return count

    return total


def test_query_count_does_not_grow_with_the_amount_of_data(
    a: Persona, owner_session: Session, app_sessions: sessionmaker[Session]
) -> None:
    total = count_statements(app_sessions)
    get_home(a)
    total()
    seed_everything(owner_session, a.user_id, copies=3)
    get_home(a)
    small = total()
    seed_everything(owner_session, a.user_id, copies=60)
    get_home(a)
    large = total()

    assert small == large
    assert large <= 40


def test_loading_home_writes_nothing_and_never_touches_the_model_layer(
    a: Persona, owner_session: Session
) -> None:
    seed_everything(owner_session, a.user_id, copies=4)
    tables = [
        row[0]
        for row in owner_session.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
            )
        )
    ]
    before = row_counts(owner_session, tables)

    get_home(a)
    get_home(a, LOS_ANGELES)

    assert row_counts(owner_session, tables) == before
    for table in ("llm_runs", "jobs", "review_items", "recruiting_actions", "domain_events"):
        assert row_counts(owner_session, [table]) == {table: before[table]}


def test_home_code_does_not_import_the_model_gateway_or_job_queue() -> None:
    sources = [
        *(BACKEND / "app" / "home").glob("*.py"),
        *(BACKEND / "app").glob("*/home.py"),
        BACKEND / "app" / "home_registry.py",
    ]
    assert len(sources) >= 9
    for path in sources:
        text_ = path.read_text(encoding="utf-8")
        for forbidden in ("app.llm", "app.jobs", "ModelGateway", "enqueue"):
            assert forbidden not in text_, f"{path.name} mentions {forbidden}"
