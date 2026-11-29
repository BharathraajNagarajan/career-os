from app.actions.home import ActionsDueProvider, FollowUpsDueProvider
from app.applications.home import PipelineProvider
from app.home.registry import HomeRegistry
from app.interactions.home import InboundInteractionsProvider
from app.opportunities.home import DecisionsProvider
from app.review.home import PendingReviewProvider


def build_home_registry() -> HomeRegistry:
    registry = HomeRegistry()
    registry.register(ActionsDueProvider())
    registry.register(PipelineProvider())
    registry.register(DecisionsProvider())
    registry.register(PendingReviewProvider())
    registry.register(FollowUpsDueProvider())
    registry.register(InboundInteractionsProvider())
    return registry
