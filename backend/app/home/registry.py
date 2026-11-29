import time

from app.core.logging import get_logger
from app.home.contract import (
    GROUP_LIMIT,
    PRIORITY_RANK,
    URGENCY_RANK,
    AttentionProvider,
    Candidate,
    GroupResponse,
    HomeGroup,
    ProviderContext,
)

log = get_logger(__name__)

PROVIDER_FAILED = "provider_failed"


def rank_key(candidate: Candidate, *, newest_first: bool) -> tuple[int, float, int, int, str]:
    item = candidate.item
    moment = item.at.timestamp()
    return (
        URGENCY_RANK[item.urgency],
        -moment if newest_first else moment,
        PRIORITY_RANK[candidate.priority],
        PRIORITY_RANK[candidate.strategic_priority],
        item.entity_ref.id,
    )


class HomeRegistry:
    def __init__(self) -> None:
        self._providers: list[AttentionProvider] = []

    def register(self, provider: AttentionProvider) -> None:
        if any(existing.name == provider.name for existing in self._providers):
            raise ValueError(f"attention provider {provider.name!r} is already registered")
        self._providers.append(provider)

    @property
    def providers(self) -> tuple[AttentionProvider, ...]:
        return tuple(self._providers)

    def collect(self, context: ProviderContext) -> list[GroupResponse]:
        ranked: dict[HomeGroup, list[tuple[tuple[int, float, int, int, str], Candidate]]] = {
            group: [] for group in HomeGroup
        }
        totals = dict.fromkeys(HomeGroup, 0)
        counts: dict[HomeGroup, dict[str, int]] = {group: {} for group in HomeGroup}
        errors: dict[HomeGroup, str] = {}
        for provider in self._providers:
            started = time.perf_counter()
            try:
                with context.session.begin_nested():
                    result = provider.collect(context)
            except Exception as exc:
                errors[provider.group] = PROVIDER_FAILED
                log.error(
                    "home_provider_failed",
                    provider=provider.name,
                    error_code=PROVIDER_FAILED,
                    error_type=type(exc).__name__,
                )
                continue
            totals[provider.group] += result.total
            for label, count in result.counts.items():
                counts[provider.group][label] = counts[provider.group].get(label, 0) + count
            ranked[provider.group].extend(
                (rank_key(candidate, newest_first=provider.newest_first), candidate)
                for candidate in result.candidates
            )
            log.info(
                "home_provider_collected",
                provider=provider.name,
                total=result.total,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
        return [
            GroupResponse(
                key=group,
                items=[
                    candidate.item
                    for _, candidate in sorted(ranked[group], key=lambda pair: pair[0])[
                        :GROUP_LIMIT
                    ]
                ],
                total=totals[group],
                counts=counts[group],
                error_code=errors.get(group),
            )
            for group in HomeGroup
        ]
