import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from psycopg.conninfo import conninfo_to_dict

BASE_DIR = Path(__file__).resolve().parent.parent
ON_RAILWAY = bool(os.getenv("RAILWAY_ENVIRONMENT_ID") or os.getenv("RAILWAY_PUBLIC_DOMAIN"))
ON_VERCEL = os.getenv("VERCEL") == "1"
DEBUG = not (ON_RAILWAY or ON_VERCEL) and os.getenv("DJANGO_DEBUG") == "1"
# On Vercel a crash at import shows only FUNCTION_INVOCATION_FAILED, so collect
# configuration problems instead and let config.middleware explain them on every page.
CONFIG_ERRORS = []
if ON_VERCEL and not os.getenv("CI"):
    CONFIG_ERRORS += [f"{name} is not set" for name in ("DJANGO_SECRET_KEY", "DATABASE_URL")
                      if not os.getenv(name)]
if os.getenv("DJANGO_SECRET_KEY"):
    SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
elif ON_VERCEL:
    # Build step, or a runtime that refuses every request until the key is set.
    SECRET_KEY = "vercel-unconfigured-" + os.urandom(16).hex()
else:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY.")
ALLOWED_HOSTS = [host.strip() for host in os.getenv("DJANGO_HOSTS", "").split(",") if host.strip()]
if ON_RAILWAY:
    ALLOWED_HOSTS.append("healthcheck.railway.app")
    if os.getenv("RAILWAY_PUBLIC_DOMAIN"):
        ALLOWED_HOSTS.append(os.environ["RAILWAY_PUBLIC_DOMAIN"])
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 3600
if ON_VERCEL:
    # Vercel sets these per deployment: preview URL, production domain, branch URL.
    ALLOWED_HOSTS += [os.environ[v] for v in (
        "VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL"
    ) if os.getenv(v)]
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 3600
if not (ON_RAILWAY or ON_VERCEL) and not ALLOWED_HOSTS:
    ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

CSRF_TRUSTED_ORIGINS = [
    origin.strip() for origin in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
INSTALLED_APPS = [
    "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
    "django.contrib.staticfiles", "accounts", "projects",
]
MIDDLEWARE = [
    "config.middleware.config_errors",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


def postgres_config():
    url = os.getenv("DATABASE_URL")
    if url and not url.startswith(("postgres://", "postgresql://")):
        raise ImproperlyConfigured("DATABASE_URL must point to PostgreSQL.")
    options = conninfo_to_dict(url) if url else {}
    database = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": options.pop("dbname", os.getenv("PGDATABASE", "copilot")),
        "USER": options.pop("user", os.getenv("PGUSER", "copilot")),
        "PASSWORD": options.pop("password", os.getenv("PGPASSWORD", "")),
        "HOST": options.pop("host", os.getenv("PGHOST", "127.0.0.1")),
        "PORT": options.pop("port", os.getenv("PGPORT", "5432")),
        "CONN_MAX_AGE": 0,
    }
    if ON_RAILWAY and not url and not all(os.getenv(v) for v in (
        "PGHOST", "PGDATABASE", "PGUSER", "PGPASSWORD"
    )):
        raise ImproperlyConfigured("Link the Railway PostgreSQL service using DATABASE_URL or PG variables.")
    options.setdefault("connect_timeout", 8)
    if os.getenv("PGSSLMODE"):
        options.setdefault("sslmode", os.environ["PGSSLMODE"])
    elif database["HOST"].endswith((".supabase.com", ".supabase.co")):
        # Supabase accepts only encrypted connections from outside its network.
        options.setdefault("sslmode", "require")
    if str(database["PORT"]) == "6543":
        # Supabase's transaction pooler cannot hold server-side cursors.
        database["DISABLE_SERVER_SIDE_CURSORS"] = True
    database["OPTIONS"] = options
    return database


try:
    DATABASES = {"default": postgres_config()}
except ImproperlyConfigured as exc:
    if not ON_VERCEL:
        raise
    CONFIG_ERRORS.append(str(exc))
    DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": "unconfigured"}}
AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + name, "OPTIONS": options}
    for name, options in [
        ("UserAttributeSimilarityValidator", {}),
        ("MinimumLengthValidator", {"min_length": 12}),
        ("CommonPasswordValidator", {}),
        ("NumericPasswordValidator", {}),
    ]
]
SESSION_COOKIE_AGE = 7 * 86400
ADMIN_DASHBOARD_PASSWORD = os.getenv("ADMIN_DASHBOARD_PASSWORD", "")
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = not DEBUG
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
CSRF_FAILURE_VIEW = "accounts.views.csrf_error"
STATIC_URL = "/static/"
# Angular emits the complete static tree during the Docker build.
# On Vercel, collectstatic copies the Angular build into STATIC_ROOT and the CDN serves it.
STATICFILES_DIRS = [BASE_DIR / "frontend/dist"] if DEBUG or ON_VERCEL else []
STATIC_ROOT = BASE_DIR / ("build/static" if DEBUG or ON_VERCEL else "frontend/dist")
WHITENOISE_MAX_AGE = 0  # Bundle names are stable. Revalidate on each release.
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "accounts": {"handlers": ["console"], "level": "INFO", "propagate": False},
        # Without this, server errors are only mailed to ADMINS and never reach the host's logs.
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        "config": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "projects": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
