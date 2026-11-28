import os
import statistics
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.auth.fake_idp import FakeIdentityProvider
from tests.db.auth_helpers import Persona, make_persona
from tests.db.home_helpers import (
    NOW,
    add_action,
    add_application,
    add_application_event,
    add_company,
    add_contact,
    add_interaction,
    add_opportunity,
    add_review_item,
    get_home,
)

pytestmark = pytest.mark.db

P95_BUDGET_MS = 300.0
RUNS = 60
COLD_RUNS = 10
WARMUP = 5
OPPORTUNITIES = 500
APPLICATIONS = 300
ACTIONS = 200
INTERACTIONS = 100
REVIEWS = 50


def seed_volume(session: Session, user_id: uuid.UUID) -> None:
    strategic = add_company(session, user_id, "Volume Strategic Co", strategic_priority="high")
    plain = add_company(session, user_id, "Volume Plain Co")
    stages = ["applied", "assessment", "interviewing", "offer"]
    opportunities: list[uuid.UUID] = []
    for index in range(OPPORTUNITIES):
        applied = index < APPLICATIONS
        opportunities.append(
            add_opportunity(
                session,
                user_id,
                company_id=strategic if index % 5 == 0 else plain,
                status="applied" if applied else "new",
                priority="high" if index % 3 == 0 else "normal",
                discovered_at=NOW - timedelta(hours=index),
            )
        )
        if applied:
            application = add_application(
                session, user_id, opportunities[index], stage=stages[index % len(stages)]
            )
            add_application_event(
                session,
                user_id,
                application,
                "APPLICATION_SUBMITTED",
                NOW - timedelta(days=index % 12, minutes=index),
            )
            add_application_event(
                session,
                user_id,
                application,
                "ASSESSMENT_RECEIVED",
                NOW - timedelta(days=index % 6, minutes=index),
            )
    kinds = ["custom", "follow_up", "attend_interview", "reply"]
    for index in range(ACTIONS):
        add_action(
            session,
            user_id,
            title=f"Volume action {index}",
            kind=kinds[index % len(kinds)],
            due_at=NOW + timedelta(hours=(index % 48) - 24),
            opportunity_id=opportunities[index],
        )
    for index in range(INTERACTIONS):
        contact = add_contact(session, user_id, f"Volume Contact {index}")
        add_interaction(
            session, user_id, contact, occurred_at=NOW - timedelta(hours=index), channel="email"
        )
    for _ in range(REVIEWS):
        add_review_item(session, user_id)
    session.commit()


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * fraction))]


def measure(persona: Persona, runs: int) -> list[float]:
    durations: list[float] = []
    for _ in range(runs):
        started = time.perf_counter()
        get_home(persona)
        durations.append((time.perf_counter() - started) * 1000)
    return durations


def summary(label: str, durations: list[float]) -> str:
    return (
        f"{label}: p50={statistics.median(durations):.1f} ms "
        f"p95={percentile(durations, 0.95):.1f} ms max={max(durations):.1f} ms"
    )


def test_home_stays_under_the_latency_target_on_mvp_volume(
    home_app: FastAPI, idp: FakeIdentityProvider, owner_session: Session
) -> None:
    persona: Persona = make_persona(home_app, idp, "a")
    seed_volume(owner_session, persona.user_id)
    cold = measure(persona, COLD_RUNS)
    owner_session.execute(text("ANALYZE"))
    owner_session.commit()
    for _ in range(WARMUP):
        get_home(persona)
    warm = measure(persona, RUNS)

    report = (
        f"home latency on {OPPORTUNITIES} opportunities, {APPLICATIONS} applications, "
        f"{ACTIONS} actions, {INTERACTIONS} interactions, {REVIEWS} pending reviews. "
        f"{summary(f'cold, no planner statistics yet ({COLD_RUNS} calls)', cold)}. "
        f"{summary(f'after ANALYZE, as autovacuum leaves a live database ({RUNS} calls)', warm)}"
    )
    print(report)
    destination = os.environ.get("HOME_LATENCY_REPORT")
    if destination:
        Path(destination).write_text(report + "\n", encoding="utf-8")
    body = get_home(persona)
    assert all(len(group["items"]) <= 5 for group in body["groups"])
    assert body["groups"][0]["total"] > 5
    assert percentile(warm, 0.95) < P95_BUDGET_MS
