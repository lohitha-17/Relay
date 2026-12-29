import pytest
from pydantic import ValidationError

from backend.app.config import Settings


def test_database_url_is_required_outside_the_local_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_database_url_is_loaded_from_environment(monkeypatch: pytest.MonkeyPatch):
    database_url = "postgresql+psycopg://localhost/relay"
    monkeypatch.setenv("DATABASE_URL", database_url)

    settings = Settings(_env_file=None)

    assert settings.database_url == database_url
