import os
from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def required_env(name):
    value = os.getenv(name)
    if not value:
        raise ImproperlyConfigured(f"Set {name} in backend/.env or the environment.")
    return value


SECRET_KEY = required_env("SECRET_KEY")
DEBUG = os.getenv("DEBUG", "false").lower() == "true"
LOCAL_DATABASE_HOSTS = {"localhost", "127.0.0.1", "::1"}
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
CSRF_TRUSTED_ORIGINS = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
]
ENABLE_LAB = DEBUG and os.getenv("ENABLE_LAB", "false").lower() == "true"

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "rest_framework",
    "drf_spectacular",
    "apps.accounts",
    "apps.resources",
    "apps.bookings",
    "apps.audit",
    "apps.notifications",
    "apps.lab",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

database_url = required_env("DATABASE_URL")
database_location = urlsplit(database_url)
if (
    database_location.scheme not in {"postgres", "postgresql"}
    or database_location.hostname not in LOCAL_DATABASE_HOSTS
    or not database_location.path.strip("/")
    or database_location.query
):
    raise ImproperlyConfigured("DATABASE_URL must identify a local PostgreSQL database.")

DATABASES = {"default": dj_database_url.parse(database_url)}
test_database = os.getenv("TEST_DATABASE_NAME", "bookengine_test")
if test_database == DATABASES["default"]["NAME"]:
    raise ImproperlyConfigured("The development and test databases must be different.")
DATABASES["default"]["TEST"] = {"NAME": test_database}

CSRF_FAILURE_VIEW = "config.api.csrf_failure"
AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ["name", "email"]},
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "EXCEPTION_HANDLER": "config.api.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {"login": "12/min", "anonymous_hold": "30/min"},
    "NUM_PROXIES": 0,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Douala"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

DEFAULT_FROM_EMAIL = "BookEngine <notifications@bookengine.invalid>"
EMAIL_TIMEOUT = 20
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.filebased.EmailBackend")
email_file_path = Path(os.getenv("EMAIL_FILE_PATH", "local-emails"))
EMAIL_FILE_PATH = BASE_DIR / email_file_path

SPECTACULAR_SETTINGS = {
    "TITLE": "BookEngine API",
    "DESCRIPTION": "Local booking API using Django sessions and CSRF-protected mutations.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "ResourceType": "apps.resources.models.Resource.Type",
        "AuditEventType": "apps.audit.models.AuditEvent.Type",
    },
}
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "")
