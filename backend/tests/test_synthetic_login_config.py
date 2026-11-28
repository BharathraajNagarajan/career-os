from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.config import AuthSettings, Environment, Settings

REPO = Path(__file__).resolve().parents[2]
DATABASE_URL = SecretStr("postgresql://career:secret-value@db:5432/career")
SESSION_SECRET = SecretStr("test-session-secret-" + "x" * 24)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ENVIRONMENT", "AUTH_TEST_IDP_ENABLED", "DATABASE_URL", "SESSION_SECRET"):
        monkeypatch.delenv(name, raising=False)


def test_the_synthetic_login_is_off_by_default() -> None:
    assert Settings(database_url=DATABASE_URL).auth_test_idp_enabled is False
    assert AuthSettings(session_secret=SESSION_SECRET).auth_test_idp_enabled is False


@pytest.mark.parametrize("environment", [Environment.LOCAL, Environment.TEST])
def test_the_synthetic_login_can_be_enabled_outside_production(environment: Environment) -> None:
    settings = Settings(
        database_url=DATABASE_URL, environment=environment, auth_test_idp_enabled=True
    )

    assert settings.auth_test_idp_enabled is True


def test_settings_refuse_to_start_with_the_synthetic_login_in_production() -> None:
    with pytest.raises(ValidationError, match="AUTH_TEST_IDP_ENABLED"):
        Settings(
            database_url=DATABASE_URL,
            environment=Environment.PRODUCTION,
            auth_test_idp_enabled=True,
        )
    with pytest.raises(ValidationError, match="AUTH_TEST_IDP_ENABLED"):
        AuthSettings(
            session_secret=SESSION_SECRET,
            environment=Environment.PRODUCTION,
            auth_test_idp_enabled=True,
        )


def test_the_environment_variable_is_refused_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL.get_secret_value())
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("AUTH_TEST_IDP_ENABLED", "true")

    with pytest.raises(ValidationError, match="AUTH_TEST_IDP_ENABLED"):
        Settings()


def test_only_the_e2e_compose_override_turns_the_synthetic_login_on() -> None:
    default_compose = (REPO / "infra" / "docker-compose.yml").read_text(encoding="utf-8")
    e2e_compose = (REPO / "infra" / "docker-compose.e2e.yml").read_text(encoding="utf-8")
    example = (REPO / ".env.example").read_text(encoding="utf-8")

    assert "AUTH_TEST_IDP" not in default_compose
    assert 'AUTH_TEST_IDP_ENABLED: "true"' in e2e_compose
    assert "LLM_PROVIDER: fake" in e2e_compose
    assert "AUTH_TEST_IDP_ENABLED=false" in example
