"""Settings that shape connections: the database URL and allowed browser origins."""

from config import Settings
from database import build_database_url

BASE = dict(db_user="u", db_password="p@ss", db_host="db.example", db_name="civicpulse", jwt_secret_key="x" * 32)


def test_ssl_mode_is_added_only_when_set():
    assert "sslmode" not in build_database_url(Settings(**BASE)).query
    url = build_database_url(Settings(**BASE, db_sslmode="require"))
    assert url.query == {"sslmode": "require"}
    assert url.host == "db.example" and url.password == "p@ss"


def test_cors_origins_ignore_trailing_slashes_and_spaces():
    settings = Settings(**BASE, cors_origins=" https://civicpulse.example/ ,http://localhost:5173//,, ")
    assert settings.cors_origins == ["https://civicpulse.example", "http://localhost:5173"]
    assert Settings(**BASE, cors_origins=["https://a.example/"]).cors_origins == ["https://a.example"]


def test_cors_origins_from_the_environment_ignore_a_trailing_slash(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://civicpulse.example/")
    assert Settings(**BASE).cors_origins == ["https://civicpulse.example"]
