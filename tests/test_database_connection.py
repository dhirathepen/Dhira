import pytest

from app.extensions import get_postgres_pool


def test_postgres_pool_requires_host_and_password(app):
    app.config.update(DB_HOST="", DB_PASSWORD="")

    with app.app_context(), pytest.raises(RuntimeError, match="DB_HOST and DB_PASSWORD"):
        get_postgres_pool()
