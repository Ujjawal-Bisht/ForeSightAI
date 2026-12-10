"""Confirm the configured SQLAlchemy database can answer a PostgreSQL query."""

import pytest
from sqlalchemy import text

from foresightai.database.connection import engine


@pytest.mark.integration
def test_database_connection():
    with engine.connect() as connection:
        assert engine.dialect.name == "postgresql"
        assert connection.scalar(text("SELECT 1")) == 1
