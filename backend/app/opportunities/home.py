from sqlalchemy import Select, and_, func, or_, select

from app.db.models import Company, Opportunity, OpportunityStatus, Priority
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
    priority_order,
)
from app.home.labels import company_and_title


def _joined[*Ts](statement: Select[*Ts]) -> Select[*Ts]:
    return statement.select_from(Opportunity).outerjoin(
        Company,
        and_(Company.user_id == Opportunity.user_id, Company.id == Opportunity.company_id),
    )


class DecisionsProvider:
    name = "decisions"
    group = HomeGroup.DECIDE
    newest_first = False

    def collect(self, context: ProviderContext) -> ProviderResult:
        where = and_(
            Opportunity.user_id == context.user_id,
            Opportunity.status == OpportunityStatus.NEW,
            or_(
                Opportunity.priority == Priority.HIGH,
                Company.strategic_priority == Priority.HIGH,
            ),
        )
        total: int = context.session.execute(
            _joined(select(func.count(Opportunity.id))).where(where)
        ).scalar_one()
        rows = context.session.execute(
            _joined(
                select(
                    Opportunity.id,
                    Opportunity.state_version,
                    Opportunity.discovered_at,
                    Opportunity.title,
                    Opportunity.priority,
                    Company.name,
                    Company.strategic_priority,
                )
            )
            .where(where)
            .order_by(
                Opportunity.discovered_at.asc(),
                priority_order(Opportunity.priority),
                priority_order(func.coalesce(Company.strategic_priority, Priority.NORMAL.value)),
                Opportunity.id,
            )
            .limit(GROUP_LIMIT)
        ).all()
        candidates = [
            Candidate(
                AttentionItem(
                    kind=AttentionKind.DECISION_NEEDED,
                    urgency=Urgency.LATER,
                    title=company_and_title(company, title),
                    subtitle="Waiting for your decision",
                    entity_ref=EntityRef(type=EntityType.OPPORTUNITY, id=str(opportunity_id)),
                    entity_version=version,
                    primary_action=PrimaryAction.DECIDE,
                    at=discovered_at,
                ),
                priority,
                strategic or Priority.NORMAL,
            )
            for opportunity_id, version, discovered_at, title, priority, company, strategic in rows
        ]
        return ProviderResult(candidates, total)
