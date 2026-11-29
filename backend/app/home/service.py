import uuid
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.db.clock import database_now
from app.home.contract import HomeResponse, ProviderContext, Window
from app.home.registry import HomeRegistry

Clock = Callable[[Session], datetime]


class HomeService:
    def __init__(
        self, session: Session, registry: HomeRegistry, clock: Clock = database_now
    ) -> None:
        self.session = session
        self.registry = registry
        self.clock = clock

    def build(self, *, user_id: uuid.UUID, tz: ZoneInfo) -> HomeResponse:
        now = self.clock(self.session)
        context = ProviderContext(self.session, user_id, Window.at(now, tz))
        return HomeResponse(generated_at=now, tz=tz.key, groups=self.registry.collect(context))
