"""Dedicated desktop settings. This process never reads the server .env file."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

REPOSITORY = Path(__file__).resolve().parents[2]
SECRET_KEY = os.environ["FORESIGHT_DESKTOP_SECRET"]
DESKTOP_LAUNCH_TOKEN = os.environ["FORESIGHT_DESKTOP_LAUNCH_TOKEN"]
DESKTOP_MODEL_PORT = int(os.environ["FORESIGHT_DESKTOP_MODEL_PORT"])
DESKTOP_MODEL_NAME = "qwen3-4b-q4-k-m"
DESKTOP_EMBEDDING_PATH = Path(os.environ["FORESIGHT_DESKTOP_EMBEDDING_PATH"])
if len(SECRET_KEY) < 32 or len(DESKTOP_LAUNCH_TOKEN) < 32 or not 1 <= DESKTOP_MODEL_PORT <= 65535:
    raise ImproperlyConfigured("Invalid desktop launch configuration.")

DEBUG = False
ALLOWED_HOSTS = ["127.0.0.1"]
ROOT_URLCONF = "foreSightAI.desktop.urls"
INSTALLED_APPS = ["django.contrib.contenttypes", "django.contrib.sessions", "foreSightAI.desktop"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "foreSightAI.desktop.views.DesktopBoundary",
]
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}]
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "HOST": "127.0.0.1",
    "PORT": int(os.environ["FORESIGHT_DESKTOP_DB_PORT"]),
    "NAME": "foresight_desktop",
    "USER": "foresight_desktop",
    "PASSWORD": os.environ["FORESIGHT_DESKTOP_DB_PASSWORD"],
}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
DATA_UPLOAD_MAX_MEMORY_SIZE = 130 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
FILE_UPLOAD_TEMP_DIR = os.environ.get("FORESIGHT_DESKTOP_UPLOAD_TEMP")
SESSION_COOKIE_NAME = "foresight_desktop_session"
SESSION_COOKIE_SAMESITE = "Strict"
CSRF_COOKIE_NAME = "foresight_desktop_csrf"
CSRF_COOKIE_SAMESITE = "Strict"
CSRF_USE_SESSIONS = True
