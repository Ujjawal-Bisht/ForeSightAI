
"""
Database connection management for ForeSightAI.
"""

import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing from the environment.")

engine: Engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    hide_parameters=True,
)


def test_database_connection() -> bool:
    """Verify connectivity to the configured PostgreSQL database."""

    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT current_database(), version()")
            )
            database_name, database_version = result.fetchone()

            print("Database connection successful.")
            print("Database:", database_name)
            print("Version:", database_version.split(",")[0])


    except Exception as error:
        print("Database connection failed:", type(error).__name__)
        raise


__all__ = ["engine", "test_database_connection"]
