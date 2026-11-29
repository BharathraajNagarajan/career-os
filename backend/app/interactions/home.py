from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import distinct_on

from app.db.models import (
    Company,
    Contact,
    Interaction,
    InteractionChannel,
    InteractionDirection,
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
from app.home.labels import company_and_title, one_line

CHANNEL_LABELS = {
    InteractionChannel.EMAIL: "Email",
    InteractionChannel.LINKEDIN: "LinkedIn",
    InteractionChannel.PHONE: "Phone",
    InteractionChannel.IN_PERSON: "In person",
    InteractionChannel.OTHER: "Message",
}


def _subtitle(channel: InteractionChannel, company: str | None, title: str | None) -> str:
    label = CHANNEL_LABELS[channel]
    if company or title:
        return f"{label} · {company_and_title(company, title)}"
    return label


class InboundInteractionsProvider:
    name = "inbound_interactions"
    group = HomeGroup.RELATIONSHIPS
    newest_first = True

    def collect(self, context: ProviderContext) -> ProviderResult:
        window = context.window
        latest = (
            select(
                Interaction.contact_id.label("contact_id"),
                Interaction.channel.label("channel"),
                Interaction.occurred_at.label("occurred_at"),
                Interaction.opportunity_id.label("opportunity_id"),
            )
            .where(
                Interaction.user_id == context.user_id,
                Interaction.direction == InteractionDirection.INBOUND,
                Interaction.occurred_at >= window.recent_start,
                Interaction.occurred_at <= window.now,
            )
            .ext(distinct_on(Interaction.contact_id))
            .order_by(Interaction.contact_id, Interaction.occurred_at.desc(), Interaction.id.desc())
            .subquery()
        )
        total = context.session.execute(select(func.count()).select_from(latest)).scalar_one()
        rows = context.session.execute(
            select(
                latest.c.contact_id,
                latest.c.channel,
                latest.c.occurred_at,
                Contact.full_name,
                Company.name,
                Opportunity.title,
                Opportunity.priority,
                Company.strategic_priority,
            )
            .select_from(latest)
            .join(
                Contact,
                and_(Contact.user_id == context.user_id, Contact.id == latest.c.contact_id),
            )
            .outerjoin(
                Opportunity,
                and_(
                    Opportunity.user_id == context.user_id,
                    Opportunity.id == latest.c.opportunity_id,
                ),
            )
            .outerjoin(
                Company,
                and_(Company.user_id == Opportunity.user_id, Company.id == Opportunity.company_id),
            )
            .order_by(latest.c.occurred_at.desc(), latest.c.contact_id)
            .limit(GROUP_LIMIT)
        ).all()
        candidates = [
            Candidate(
                AttentionItem(
                    kind=AttentionKind.INBOUND_INTERACTION,
                    urgency=Urgency.LATER,
                    title=one_line(name),
                    subtitle=_subtitle(channel, company, title),
                    entity_ref=EntityRef(type=EntityType.CONTACT, id=str(contact_id)),
                    primary_action=PrimaryAction.OPEN,
                    at=occurred_at,
                ),
                priority or Priority.NORMAL,
                strategic or Priority.NORMAL,
            )
            for contact_id, channel, occurred_at, name, company, title, priority, strategic in rows
        ]
        return ProviderResult(candidates, total)
