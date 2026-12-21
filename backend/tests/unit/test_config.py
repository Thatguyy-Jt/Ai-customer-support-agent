import pytest

from app.config import ConfigurationError, Settings, load_settings

URL = "postgresql+asyncpg://user:s3cretpw@localhost/db"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in ("APP_ENV", "LOG_LEVEL", "DATABASE_URL", "DB_CONNECT_TIMEOUT_SECONDS"):
        monkeypatch.delenv(name, raising=False)


def test_reads_environment_and_hides_the_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    settings = load_settings()
    assert settings.database_url.get_secret_value() == URL
    assert "s3cretpw" not in repr(settings)


def test_missing_database_url_is_named() -> None:
    with pytest.raises(ConfigurationError, match="DATABASE_URL"):
        load_settings()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DATABASE_URL", "postgresql://user:s3cretpw@localhost/db"),
        ("DATABASE_URL", "s3cretpw"),
        ("DATABASE_URL", "postgresql+asyncpg://user:s3cretpw@localhost:s3cretpw/db"),
        ("LOG_LEVEL", "s3cretpw"),
        ("APP_ENV", "s3cretpw"),
        ("DB_CONNECT_TIMEOUT_SECONDS", "0"),
    ],
)
def test_invalid_value_is_named_but_not_shown(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError, match=name) as caught:
        load_settings()
    assert "s3cretpw" not in str(caught.value)
    assert caught.value.__context__ is None
