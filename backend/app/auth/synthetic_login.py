import re
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.auth.cookies import set_session_cookies
from app.auth.deps import get_auth_service
from app.auth.oidc import VerifiedIdentity
from app.auth.service import AuthService, SignInError
from app.auth.tokens import csrf_token
from app.config import AuthSettings, get_auth_settings
from app.core.errors import ApiError, ErrorResponse
from app.core.logging import get_logger

log = get_logger(__name__)

SYNTHETIC_EMAIL = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}@example\.test$")
SUBJECT_PREFIX = "synthetic-login:"

router = APIRouter(
    prefix="/api/v1",
    tags=["test-support"],
    responses={422: {"model": ErrorResponse}},
)

Service = Annotated[AuthService, Depends(get_auth_service)]
Settings = Annotated[AuthSettings, Depends(get_auth_settings)]


class SyntheticLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=80)
    name: str | None = Field(default=None, max_length=80)

    @field_validator("email")
    @classmethod
    def _synthetic_only(cls, value: str) -> str:
        if not SYNTHETIC_EMAIL.fullmatch(value):
            raise ValueError("only synthetic example.test identities are accepted")
        return value


@router.post("/auth/test-login", status_code=204)
def synthetic_login(
    body: SyntheticLogin, request: Request, service: Service, settings: Settings
) -> Response:
    identity = VerifiedIdentity(
        subject=f"{SUBJECT_PREFIX}{body.email}", email=body.email, name=body.name
    )
    try:
        issued = service.sign_in(identity, user_agent=request.headers.get("user-agent"))
    except SignInError as exc:
        raise ApiError(409, exc.code) from exc
    response = Response(status_code=204)
    set_session_cookies(
        response,
        settings,
        token=issued.token,
        csrf=csrf_token(settings.session_secret, issued.session_id),
    )
    log.info("synthetic_login_issued")
    return response
