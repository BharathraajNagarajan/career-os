import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.auth.cookies import CSRF_COOKIE, SESSION_COOKIE
from app.config import AuthSettings, Environment, Settings, get_auth_settings
from app.main import create_app
from tests.auth.fake_idp import FakeIdentityProvider
from tests.db.auth_helpers import new_client

pytestmark = pytest.mark.db

LOGIN = "/api/v1/auth/test-login"


@pytest.fixture
def enabled_app(
    db_settings: Settings,
    app_sessions: sessionmaker[Session],
    idp: FakeIdentityProvider,
    auth_settings: AuthSettings,
) -> FastAPI:
    settings = db_settings.model_copy(
        update={"auth_test_idp_enabled": True, "environment": Environment.TEST}
    )
    application = create_app(settings, session_factory=app_sessions, identity_provider=idp)
    application.dependency_overrides[get_auth_settings] = lambda: auth_settings
    return application


def test_the_route_does_not_exist_when_the_setting_is_off(app: FastAPI) -> None:
    client = new_client(app)

    response = client.post(LOGIN, json={"email": "e2e-user@example.test"})

    assert response.status_code == 404
    assert LOGIN not in app.openapi()["paths"]


def test_a_synthetic_identity_gets_a_normal_session(enabled_app: FastAPI) -> None:
    client = new_client(enabled_app)

    response = client.post(LOGIN, json={"email": "e2e-user@example.test", "name": "E2E User"})

    assert response.status_code == 204
    assert client.cookies.get(SESSION_COOKIE)
    assert client.cookies.get(CSRF_COOKIE)
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["primary_email"] == "e2e-user@example.test"
    assert client.get("/api/v1/home").status_code == 200


def test_signing_in_twice_reuses_the_same_account(enabled_app: FastAPI) -> None:
    first = new_client(enabled_app)
    second = new_client(enabled_app)

    first.post(LOGIN, json={"email": "e2e-user@example.test"})
    second.post(LOGIN, json={"email": "e2e-user@example.test"})

    assert first.get("/api/v1/auth/me").json()["id"] == second.get("/api/v1/auth/me").json()["id"]


@pytest.mark.parametrize(
    "email",
    [
        "person@gmail.com",
        "person@example.test.evil.com",
        "Person@example.test",
        "person@sub.example.test",
        "@example.test",
        "person@example.test\n",
        "a" * 70 + "@example.test",
    ],
)
def test_only_synthetic_identities_are_accepted(enabled_app: FastAPI, email: str) -> None:
    client = new_client(enabled_app)

    response = client.post(LOGIN, json={"email": email})

    assert response.status_code == 422
    assert SESSION_COOKIE not in client.cookies
    assert client.get("/api/v1/auth/me").status_code == 401


def test_unknown_fields_are_rejected(enabled_app: FastAPI) -> None:
    client = new_client(enabled_app)

    response = client.post(LOGIN, json={"email": "e2e-user@example.test", "is_admin": True})

    assert response.status_code == 422
