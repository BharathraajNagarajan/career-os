from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import aliased

from app.db.models import (
    AggregateType,
    Application,
    Company,
    DomainEvent,
    Opportunity,
    Priority,
)
from app.home.contract import (
    GROUP_LIMIT,
    AttentionItem,
    AttentionKind,
    Candidate,
    EntityRef,
    EntityType,
    HomeGroup,
    PrimaryAction,
    ProviderContext,
    ProviderResult,
    Urgency,
)
from app.home.labels import company_and_title
from app.state_machines.application import STAGE_EFFECT

STAGE_EVENT_TYPES = [event_type.value for event_type in STAGE_EFFECT]


def event_label(event_type: str) -> str:
    return event_type.replace("_", " ").capitalize()


class PipelineProvider:
    name = "pipeline"
    group = HomeGroup.PIPELINE
    newest_first = True

    def collect(self, context: ProviderContext) -> ProviderResult:
        session = context.session
        window = context.window
        counts = {
            stage.value: count
            for stage, count in session.execute(
                select(Application.stage, func.count(Application.id))
                .where(Application.user_id == context.user_id, Application.is_terminal.is_(False))
                .group_by(Application.stage)
            )
        }
        voiding = aliased(DomainEvent)
        latest = (
            select(
                DomainEvent.aggregate_id.label("application_id"),
                DomainEvent.event_type.label("event_type"),
                DomainEvent.occurred_at.label("occurred_at"),
            )
            .where(
                DomainEvent.user_id == context.user_id,
                DomainEvent.aggregate_type == AggregateType.APPLICATION,
                DomainEvent.event_type.in_(STAGE_EVENT_TYPES),
                DomainEvent.occurred_at >= window.recent_start,
                DomainEvent.occurred_at <= window.now,
                DomainEvent.id.not_in(
                    select(voiding.voids_event_id).where(
                        voiding.user_id == context.user_id, voiding.voids_event_id.is_not(None)
                    )
                ),
            )
            .ext(distinct_on(DomainEvent.aggregate_id))
            .order_by(
                DomainEvent.aggregate_id,
                DomainEvent.occurred_at.desc(),
                DomainEvent.recorded_at.desc(),
                DomainEvent.id.desc(),
            )
            .subquery()
        )
        total = session.execute(select(func.count()).select_from(latest)).scalar_one()
        rows = session.execute(
            select(
                latest.c.application_id,
                latest.c.event_type,
                latest.c.occurred_at,
                Company.name,
                Opportunity.title,
                Opportunity.priority,
                Company.strategic_priority,
            )
            .select_from(latest)
            .join(
                Application,
                and_(
                    Application.user_id == context.user_id,
                    Application.id == latest.c.application_id,
                ),
            )
            .join(
                Opportunity,
                and_(
                    Opportunity.user_id == Application.user_id,
                    Opportunity.id == Application.opportunity_id,
                ),
            )
            .outerjoin(
                Company,
                and_(Company.user_id == Opportunity.user_id, Company.id == Opportunity.company_id),
            )
            .order_by(latest.c.occurred_at.desc(), latest.c.application_id)
            .limit(GROUP_LIMIT)
        ).all()
        candidates = [
            Candidate(
                AttentionItem(
                    kind=AttentionKind.STAGE_CHANGED,
                    urgency=Urgency.LATER,
                    title=company_and_title(company, title),
                    subtitle=event_label(event_type),
                    entity_ref=EntityRef(type=EntityType.APPLICATION, id=str(application_id)),
                    primary_action=PrimaryAction.OPEN,
                    at=occurred_at,
                ),
                priority or Priority.NORMAL,
                strategic or Priority.NORMAL,
            )
            for application_id, event_type, occurred_at, company, title, priority, strategic in rows
        ]
        return ProviderResult(candidates, total, counts)
