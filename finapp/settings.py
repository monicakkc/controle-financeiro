import os
import sys
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


def env_int(name, default=0):
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


TESTING = "test" in sys.argv


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    raise RuntimeError("Configure DJANGO_SECRET_KEY no arquivo .env antes de iniciar.")

DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = [host.strip() for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if host.strip()]
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if origin.strip()]
SECURE_COOKIES = env_bool("DJANGO_SECURE_COOKIES", False)

# O admin fica desativado por padrão. Quando habilitado, serve apenas para
# consulta (somente superusuário e modelos financeiros em modo somente leitura).
ENABLE_ADMIN = env_bool("ENABLE_ADMIN", False)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "dashboard.middleware.LoginRateLimitMiddleware",
]

ROOT_URLCONF = "finapp.urls"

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
                "dashboard.context_processors.pending_badge",
            ],
        },
    },
]

WSGI_APPLICATION = "finapp.wsgi.application"

def _database_from_url(url):
    """Monta DATABASES a partir de DATABASE_URL (postgres://, postgresql://, sqlite://).

    Sem DATABASE_URL, o comportamento atual (MySQL da VM) é mantido intacto.
    """
    from urllib.parse import parse_qs, unquote, urlparse

    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    name = unquote(parsed.path.lstrip("/"))
    if scheme in {"postgres", "postgresql"}:
        sslmode = parse_qs(parsed.query).get("sslmode", [None])[0] or "require"
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": name,
            "USER": unquote(parsed.username or ""),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": parsed.hostname or "",
            "PORT": str(parsed.port or 5432),
            "OPTIONS": {"sslmode": sslmode},
            "CONN_MAX_AGE": 0,
        }
    if scheme == "sqlite":
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": name or ":memory:",
        }
    raise RuntimeError(f"DATABASE_URL não suportado: {parsed.scheme!r} (use postgres:// ou sqlite://).")


if os.environ.get("DATABASE_URL"):
    DATABASES = {"default": _database_from_url(os.environ["DATABASE_URL"])}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("MYSQL_DATABASE", "financas"),
            "USER": os.environ.get("MYSQL_USER", "financas_app"),
            "PASSWORD": os.environ.get("MYSQL_PASSWORD", ""),
            "HOST": os.environ.get("MYSQL_HOST", "db"),
            "PORT": os.environ.get("MYSQL_PORT", "3306"),
            "OPTIONS": {"charset": "utf8mb4"},
            "CONN_MAX_AGE": 60,
        }
    }

# Cadastro público de usuários (na demo pública do Vercel, desligar e usar o
# usuário de demonstração; na VM doméstica continua ligado por padrão).
ALLOW_REGISTRATION = env_bool("ALLOW_REGISTRATION", True)
# Modo demonstração: exibe no login o aviso e as credenciais fictícias.
DEMO_MODE = env_bool("DEMO_MODE", False)

# O limitador de login precisa de um contador compartilhado entre os workers.
# Em produção usa a tabela de cache no MySQL, criada por "manage.py
# createcachetable" antes das migrações. Nos testes, memória local.
if TESTING:
    CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "finapp_cache",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Email transacional (recuperação de senha). Sem SMTP configurado, o padrão é o
# backend de console: a mensagem (com o link de redefinição) vai para o log do
# container web — simulação adequada ao ambiente local de testes. Para envio
# real, defina EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend e as
# demais variáveis no .env (ver .env.example).
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "true").lower() in ("1", "true", "yes")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "nao-responder@localhost")

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Nos testes não há collectstatic: usar armazenamento simples para {% static %}.
if TESTING:
    STORAGES["staticfiles"] = {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("DJANGO_FORCE_HTTPS", False)

# Durante os testes (manage.py test) o test client usa http://testserver.
# Desativar o redirect global para HTTPS evita 301 inesperados nos testes.
if TESTING:
    SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = SECURE_COOKIES
CSRF_COOKIE_SECURE = SECURE_COOKIES
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_HSTS_SECONDS = env_int("DJANGO_HSTS_SECONDS", 31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS", True)
SECURE_HSTS_PRELOAD = env_bool("DJANGO_HSTS_PRELOAD", True)

LOGIN_RATE_LIMIT_ENABLED = env_bool("LOGIN_RATE_LIMIT_ENABLED", True)
LOGIN_RATE_LIMIT_MAX_ATTEMPTS = env_int("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 5)
LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS = env_int("LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS", 20)
LOGIN_RATE_LIMIT_WINDOW_SECONDS = env_int("LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300)

# Quantos proxies confiáveis existem antes do Django. Com 1, o IP do cliente
# é a última entrada de X-Forwarded-For (o Caddy sobrescreve esse cabeçalho).
TRUSTED_PROXY_COUNT = env_int("TRUSTED_PROXY_COUNT", 1)

SECURITY_LOG_LEVEL = os.environ.get("FINAPP_SECURITY_LOG_LEVEL", "INFO").upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "security": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "security": {"class": "logging.StreamHandler", "formatter": "security"},
    },
    "loggers": {
        "finapp.security": {
            "handlers": ["security"],
            "level": SECURITY_LOG_LEVEL,
            "propagate": False,
        },
    },
}
