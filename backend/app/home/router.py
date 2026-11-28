from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.auth.deps import current_auth, get_db_session, verify_csrf
from app.auth.service import AuthContext
from app.core.errors import ApiError, ErrorResponse
from app.home.contract import HomeResponse
from app.home.registry import HomeRegistry
from app.home.service import Clock, HomeService

DEFAULT_TIMEZONE = "UTC"
TIMEZONE_MAX_CHARS = 64

router = APIRouter(
    prefix="/api/v1",
    tags=["home"],
    dependencies=[Depends(verify_csrf)],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)

Auth = Annotated[AuthContext, Depends(current_auth)]
DbSession = Annotated[Session, Depends(get_db_session)]


def parse_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ApiError(422, "invalid_timezone") from exc


def home_service(request: Request, session: DbSession) -> HomeService:
    registry: HomeRegistry = request.app.state.home_registry
    clock: Clock = request.app.state.home_clock
    return HomeService(session, registry, clock)


@router.get("/home", response_model=HomeResponse, responses={422: {"model": ErrorResponse}})
def get_home(
    auth: Auth,
    service: Annotated[HomeService, Depends(home_service)],
    tz: Annotated[str, Query(max_length=TIMEZONE_MAX_CHARS)] = DEFAULT_TIMEZONE,
) -> HomeResponse:
    return service.build(user_id=auth.user_id, tz=parse_timezone(tz))
