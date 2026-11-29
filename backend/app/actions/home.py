from datetime import datetime
from typing import NamedTuple, cast

from sqlalchemy import ColumnElement, Select, and_, case, func, or_, select

from app.db.models import (
    Company,
    Contact,
    Opportunity,
    Priority,
    RecruitingAction,
    RecruitingActionKind,
    RecruitingActionStatus,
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
    priority_order,
)
from app.home.labels import company_and_title, one_line

SCHEDULED_KINDS = (RecruitingActionKind.ATTEND_INTERVIEW, RecruitingActionKind.COMPLETE_ASSESSMENT)
RELATIONSHIP_KINDS = (RecruitingActionKind.FOLLOW_UP, RecruitingActionKind.REPLY)

KIND_LABELS = {
    RecruitingActionKind.FOLLOW_UP: "Follow-up",
    RecruitingActionKind.REPLY: "Reply",
    RecruitingActionKind.COMPLETE_ASSESSMENT: "Assessment",
    RecruitingActionKind.ATTEND_INTERVIEW: "Interview",
    RecruitingActionKind.SCHEDULE_INTERVIEW: "Schedule an interview",
    RecruitingActionKind.OUTREACH: "Outreach",
    RecruitingActionKind.CUSTOM: "Task",
}


def _available(now: datetime) -> ColumnElement[bool]:
    return or_(
        RecruitingAction.status == RecruitingActionStatus.OPEN,
        and_(
            RecruitingAction.status == RecruitingActionStatus.SNOOZED,
            RecruitingAction.snoozed_until <= now,
        ),
    )


def _joined[*Ts](statement: Select[*Ts]) -> Select[*Ts]:
    return (
        statement.select_from(RecruitingAction)
        .outerjoin(
            Opportunity,
            and_(
                Opportunity.user_id == RecruitingAction.user_id,
                Opportunity.id == RecruitingAction.opportunity_id,
            ),
        )
        .outerjoin(
            Company,
            and_(Company.user_id == Opportunity.user_id, Company.id == Opportunity.company_id),
        )
        .outerjoin(
            Contact,
            and_(
                Contact.user_id == RecruitingAction.user_id,
                Contact.id == RecruitingAction.contact_id,
            ),
        )
    )


def _subtitle(
    action: RecruitingAction, company: str | None, title: str | None, contact: str | None
) -> str:
    if action.opportunity_id is not None:
        return company_and_title(company, title)
    if contact:
        return one_line(contact)
    return KIND_LABELS[action.kind]


class _ActionRow(NamedTuple):
    action: RecruitingAction
    company: str | None
    title: str | None
    contact: str | None
    priority: Priority | None
    strategic: Priority | None


class _ActionProvider:
    name: str
    group: HomeGroup
    newest_first = False

    def _filter(self, context: ProviderContext) -> ColumnElement[bool]:
        raise NotImplementedError

    def _candidate(self, context: ProviderContext, row: _ActionRow) -> Candidate:
        raise NotImplementedError

    def collect(self, context: ProviderContext) -> ProviderResult:
        window = context.window
        where = and_(
            RecruitingAction.user_id == context.user_id,
            _available(window.now),
            RecruitingAction.due_at.is_not(None),
            self._filter(context),
        )
        total: int = context.session.execute(
            _joined(select(func.count(RecruitingAction.id))).where(where)
        ).scalar_one()
        rows = context.session.execute(
            _joined(
                select(
                    RecruitingAction,
                    Company.name,
                    Opportunity.title,
                    Contact.full_name,
                    Opportunity.priority,
                    Company.strategic_priority,
                )
            )
            .where(where)
            .order_by(
                case((RecruitingAction.due_at < window.today_end, 0), else_=1),
                RecruitingAction.due_at.asc(),
                priority_order(func.coalesce(Opportunity.priority, Priority.NORMAL.value)),
                priority_order(func.coalesce(Company.strategic_priority, Priority.NORMAL.value)),
                RecruitingAction.id,
            )
            .limit(GROUP_LIMIT)
        ).all()
        return ProviderResult([self._candidate(context, _ActionRow(*row)) for row in rows], total)


class ActionsDueProvider(_ActionProvider):
    name = "actions_due"
    group = HomeGroup.NOW

    def _filter(self, context: ProviderContext) -> ColumnElement[bool]:
        window = context.window
        return or_(
            and_(
                RecruitingAction.kind.not_in(RELATIONSHIP_KINDS),
                RecruitingAction.due_at < window.today_end,
            ),
            and_(
                RecruitingAction.kind.in_(SCHEDULED_KINDS),
                RecruitingAction.due_at >= window.today_end,
                RecruitingAction.due_at < window.soon_end,
            ),
        )

    def _candidate(self, context: ProviderContext, row: _ActionRow) -> Candidate:
        action, company, title, contact, priority, strategic = row
        due_at = cast(datetime, action.due_at)
        scheduled = action.kind in SCHEDULED_KINDS
        soon = due_at >= context.window.today_end
        return Candidate(
            AttentionItem(
                kind=AttentionKind.INTERVIEW_UPCOMING if scheduled else AttentionKind.ACTION_DUE,
                urgency=Urgency.SOON if soon else Urgency.NOW,
                title=one_line(action.title),
                subtitle=_subtitle(action, company, title, contact),
                entity_ref=EntityRef(type=EntityType.ACTION, id=str(action.id)),
                entity_version=action.state_version,
                primary_action=PrimaryAction.COMPLETE,
                at=due_at,
            ),
            priority or Priority.NORMAL,
            strategic or Priority.NORMAL,
        )


class FollowUpsDueProvider(_ActionProvider):
    name = "follow_ups_due"
    group = HomeGroup.RELATIONSHIPS

    def _filter(self, context: ProviderContext) -> ColumnElement[bool]:
        return and_(
            RecruitingAction.kind.in_(RELATIONSHIP_KINDS),
            RecruitingAction.due_at < context.window.today_end,
        )

    def _candidate(self, context: ProviderContext, row: _ActionRow) -> Candidate:
        action, company, title, contact, priority, strategic = row
        due_at = cast(datetime, action.due_at)
        return Candidate(
            AttentionItem(
                kind=AttentionKind.FOLLOW_UP_DUE,
                urgency=Urgency.NOW,
                title=one_line(action.title),
                subtitle=_subtitle(action, company, title, contact),
                entity_ref=EntityRef(type=EntityType.ACTION, id=str(action.id)),
                entity_version=action.state_version,
                primary_action=PrimaryAction.COMPLETE,
                at=due_at,
            ),
            priority or Priority.NORMAL,
            strategic or Priority.NORMAL,
        )
