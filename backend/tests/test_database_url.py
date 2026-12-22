from config import Settings
from database import build_database_url

BASE = dict(db_user="u", db_password="p@ss", db_host="db.example", db_name="civicpulse", jwt_secret_key="x" * 32)


def test_ssl_mode_is_added_only_when_set():
    assert "sslmode" not in build_database_url(Settings(**BASE)).query
    url = build_database_url(Settings(**BASE, db_sslmode="require"))
    assert url.query == {"sslmode": "require"}
    assert url.host == "db.example" and url.password == "p@ss"
