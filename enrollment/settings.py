import os
from secrets import token_urlsafe
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .database import configured_database

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
ON_RENDER = os.environ.get("RENDER", "").strip().lower() == "true"
# If both variables exist, an explicit false must always win.
_debug_flags = [os.environ[key] for key in ("DJANGO_DEBUG", "DEBUG") if key in os.environ]
DEBUG = (all(flag.strip().lower() in {"true", "1", "yes", "on"} for flag in _debug_flags)
         if _debug_flags else not ON_RENDER)
if not DEBUG and not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY when DEBUG is disabled.")
if not SECRET_KEY:
    SECRET_KEY = token_urlsafe(64)

def _entries(name):
    for key in (name, "DJANGO_" + name):
        for entry in os.environ.get(key, "").split(","):
            if entry.strip():
                yield entry.strip()


def _endpoint(value):
    try:
        parsed = urlsplit(value if "://" in value else "https://" + value)
        host = (parsed.hostname or "").rstrip(".")
        port = parsed.port
    except ValueError:
        raise ImproperlyConfigured("Invalid host or CSRF origin in environment.") from None
    if (not host or host.startswith(".") or "*" in host or any(c.isspace() for c in host)
            or parsed.scheme not in {"http", "https"} or parsed.username is not None
            or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
        raise ImproperlyConfigured("Use exact hostnames or HTTP(S) origins without wildcards or paths.")
    if ":" in host:
        host = f"[{host}]"
    origin = f"{parsed.scheme}://{host}"
    if port is not None and port != (443 if parsed.scheme == "https" else 80):
        origin += f":{port}"
    return host, origin


ALLOWED_HOSTS = list(dict.fromkeys(_endpoint(item)[0] for item in _entries("ALLOWED_HOSTS")))
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys(
    _endpoint(item)[1] for item in _entries("CSRF_TRUSTED_ORIGINS")
))
_render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_host:
    _host, _ = _endpoint(_render_host)
    if _host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_host)
    if f"https://{_host}" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(f"https://{_host}")
if not ALLOWED_HOSTS and not ON_RENDER:
    ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "portal",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "enrollment.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "portal.context_processors.portal_context",
            ],
        },
    },
]
WSGI_APPLICATION = "enrollment.wsgi.application"
ASGI_APPLICATION = "enrollment.asgi.application"

DATABASES = {"default": configured_database(BASE_DIR, os.environ)}

AUTH_USER_MODEL = "portal.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True

# Five-point demo scale. Administrators enter the final grade independently.
GRADE_PASS_MARK = 3
