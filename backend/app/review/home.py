from sqlalchemy import func, select

from app.db.models import ReviewItem, ReviewSource, ReviewStatus
from app.home.contract import (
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

SOURCE_LABELS = {
    ReviewSource.EXTRACTION: "From resume extraction",
    ReviewSource.CHAT: "From chat",
    ReviewSource.GMAIL: "From Gmail",
}


def _title(count: int) -> str:
    return f"{count} proposal to review" if count == 1 else f"{count} proposals to review"


class PendingReviewProvider:
    name = "pending_review"
    group = HomeGroup.REVIEW
    newest_first = False

    def collect(self, context: ProviderContext) -> ProviderResult:
        rows = context.session.execute(
            select(ReviewItem.source, func.count(ReviewItem.id), func.min(ReviewItem.created_at))
            .where(ReviewItem.user_id == context.user_id, ReviewItem.status == ReviewStatus.PENDING)
            .group_by(ReviewItem.source)
        ).all()
        candidates = [
            Candidate(
                AttentionItem(
                    kind=AttentionKind.REVIEW_PENDING,
                    urgency=Urgency.SOON,
                    title=_title(count),
                    subtitle=SOURCE_LABELS[source],
                    entity_ref=EntityRef(type=EntityType.REVIEW_SOURCE, id=source.value),
                    primary_action=PrimaryAction.OPEN,
                    at=oldest,
                )
            )
            for source, count, oldest in rows
        ]
        return ProviderResult(
            candidates, len(candidates), {source.value: count for source, count, _ in rows}
        )
