import os
import sys
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-campus-event-system-fallback-secret-key-2026",
)
ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",")
    if h.strip()
]
if os.getenv("VERCEL") or ".vercel.app" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.extend([".vercel.app", "*"])
ROOT_URLCONF = "campus.urls"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "campus",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
DATABASES = {
    "default": dj_database_url.parse(os.environ["DATABASE_URL"])
    if os.getenv("DATABASE_URL")
    else {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": "/tmp/campus.sqlite3"
        if os.getenv("VERCEL")
        else BASE_DIR / "campus.sqlite3",
        "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 10},
    }
}
# A normal test run is isolated even when the local .env points to Neon.
if sys.argv[1:2] == ["test"]:
    os.environ["GEMINI_API_KEY"] = ""
    # The transport can auto-detect providers. Isolate every credential source.
    for name in ("SMTP_USER", "SMTP_PASS", "RESEND_API_KEY", "BREVO_API_KEY", "EMAIL_API_KEY", "EMAIL_HOST"):
        os.environ.pop(name, None)
    os.environ["EMAIL_PROVIDER"] = "disabled-in-tests"
    os.environ["EMAIL_FROM_ADDRESS"] = "campus@example.test"
    os.environ["APP_BASE_URL"] = "https://campus.example.test"
    if not os.getenv("CAMPUS_TEST_DATABASE_URL"):
        DATABASES = {
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": ":memory:",
                "OPTIONS": {"transaction_mode": "IMMEDIATE"},
            }
        }
    else:
        DATABASES = {
            "default": dj_database_url.parse(os.environ["CAMPUS_TEST_DATABASE_URL"])
        }
if os.getenv("VERCEL") and sys.argv[1:2] != ["test"]:
    if (
        not os.getenv("DATABASE_URL")
        or DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql"
    ):
        raise RuntimeError(
            "Production requires DATABASE_URL (Neon PostgreSQL) in Vercel Environment Variables."
        )
    if not os.getenv("DJANGO_SECRET_KEY"):
        raise RuntimeError(
            "Production requires DJANGO_SECRET_KEY in Vercel Environment Variables."
        )
if os.getenv("EMAIL_HOST"):
    EMAIL_HOST = os.environ["EMAIL_HOST"]
    EMAIL_PORT = int(os.getenv("EMAIL_PORT", "25"))
    EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "").lower() in ("1", "true")
    EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL", "").lower() in ("1", "true")
    EMAIL_TIMEOUT = 10

CSRF_FAILURE_VIEW = "campus.api.csrf_error"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = bool(os.getenv("VERCEL"))
SECURE_PROXY_SSL_HEADER = (
    ("HTTP_X_FORWARDED_PROTO", "https") if os.getenv("VERCEL") else None
)
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
    }
]
TIME_ZONE = "UTC"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"
STATICFILES_DIRS = []
STATIC_ROOT = BASE_DIR / "staticfiles"
INSTALLED_APPS.append("django.contrib.messages")
MIDDLEWARE.append("django.contrib.messages.middleware.MessageMiddleware")
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"
TEMPLATES[0]["OPTIONS"] = {
    "context_processors": [
        "campus.email_content.timezone_context",
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]
}
LOGIN_URL = "/login/"
INSTALLED_APPS.append("rest_framework")
REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "campus.rest.errors",
}
if os.getenv("VERCEL"):
    vercel_hosts = [
        os.environ[k]
        for k in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL")
        if os.getenv(k)
    ]
    ALLOWED_HOSTS += vercel_hosts
    CSRF_TRUSTED_ORIGINS = [
        f"https://{host}"
        for host in ALLOWED_HOSTS
        if host
        and "*" not in host
        and not host.startswith(".")
        and host not in ("localhost", "127.0.0.1", "[::1]")
    ]
    if "https://*.vercel.app" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append("https://*.vercel.app")

WSGI_APPLICATION = "campus.wsgi.application"
MIDDLEWARE.insert(0, "campus.middleware.PrivateAPIResponses")
