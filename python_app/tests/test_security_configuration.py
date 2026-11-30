import pytest
import sys
from unittest.mock import Mock

from app.core import database
from app.core.config import Settings, settings


def test_database_requires_verified_application_identity(monkeypatch):
    monkeypatch.setattr(settings, "db_enabled", True)
    monkeypatch.setattr(settings, "db_application_identity_verified", False)

    with pytest.raises(database.DatabaseNotEnabled, match="application identity"):
        database._get_connection()


def test_database_gate_allows_no_connection_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "db_enabled", False)
    monkeypatch.setattr(settings, "db_application_identity_verified", True)

    with pytest.raises(database.DatabaseNotEnabled, match="db_enabled=false"):
        database._get_connection()


def test_database_connection_is_reached_only_after_both_gates(monkeypatch):
    fake_connection = Mock()
    fake_driver = Mock(connect=Mock(return_value=fake_connection))
    monkeypatch.setitem(sys.modules, "pyodbc", fake_driver)
    monkeypatch.setattr(settings, "db_enabled", True)
    monkeypatch.setattr(settings, "db_application_identity_verified", True)

    assert database._get_connection() is fake_connection
    fake_driver.connect.assert_called_once()


def test_insecure_secret_is_rejected_outside_development():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            _env_file=None,
            environment="production",
            secret_key="dev-secret-key-change-this",
        )


def test_secret_alias_supports_documented_identity_gate():
    configured = Settings(
        _env_file=None,
        environment="development",
        CITYWATCH_DB_APPLICATION_IDENTITY_VERIFIED="true",
    )

    assert configured.db_application_identity_verified is True
