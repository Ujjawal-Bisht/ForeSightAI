"""Isolated configuration for desktop integration tests only."""

import os
from tempfile import gettempdir

os.environ.setdefault("FORESIGHT_DESKTOP_SECRET", "test-only-secret-" * 4)
os.environ.setdefault("FORESIGHT_DESKTOP_LAUNCH_TOKEN", "test-only-token-" * 4)
os.environ.setdefault("FORESIGHT_DESKTOP_MODEL_PORT", "19001")
os.environ.setdefault("FORESIGHT_DESKTOP_EMBEDDING_PATH", gettempdir())
os.environ.setdefault("FORESIGHT_DESKTOP_DB_PORT", "19002")
os.environ.setdefault("FORESIGHT_DESKTOP_DB_PASSWORD", "not-used")

from .desktop_settings import *  # noqa: E402,F403

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
