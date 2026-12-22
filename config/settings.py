import logging
import os
import subprocess
import sys
from pathlib import Path

import environs
import structlog
from corsheaders.defaults import default_headers
from django.core.exceptions import ImproperlyConfigured
from pythonjsonlogger import jsonlogger

from config.email_routing import catch_all_conflicts_with_production, is_production

env = environs.Env()

READ_DOT_ENV_FILE = env.bool("DJANGO_READ_DOT_ENV_FILE", default=False)
if READ_DOT_ENV_FILE:
    env.read_env()
    print("The .env file has been loaded. See config/settings.py for more information")

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env.bool("DJANGO_DEBUG", default=False)
DEBUG_TOOLBAR = env.bool("DEBUG_TOOLBAR", default=False)

if DEBUG:
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    lh = logging.StreamHandler(sys.stderr)
    root.addHandler(lh)

    env.log_level("LOG_LEVEL", default="DEBUG")

# Whether or not we're in local development mode
LOCAL_DEVELOPMENT = env.bool("LOCAL_DEVELOPMENT", default=False)
CI = env.bool("CI", default=False)

if CI or LOCAL_DEVELOPMENT:
    # This is the default value for the development environment.
    # This enables the tests to run.
    SITE_ID = 1

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
BASE_DIR = Path(__file__).parent.parent
APPS_DIR = BASE_DIR.joinpath("config")


# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env("SECRET_KEY")


host_list = env.list("ALLOWED_HOSTS", default="localhost")
ALLOWED_HOSTS = [el.strip() for el in host_list]

# Add 'web' for Docker container-to-container communication (Storybook -> Django)
if "web" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append("web")


INSTALLED_APPS = [
    "django_admin_env_notice",  # Third-party
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.humanize",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "django.contrib.postgres",
]

# Third-party apps
INSTALLED_APPS += [
    "waffle",
    "anymail",
    "rest_framework",
    "corsheaders",
    "django_extensions",
    "health_check",
    "health_check.db",
    "health_check.contrib.celery",
    "imagekit",
    "import_export",
    "django_countries",
    # Allows authentication for Mailman
    "oauth2_provider",
    # Allauth dependencies:
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.github",
    "allauth.socialaccount.providers.google",
    "mptt",
    "haystack",
    "widget_tweaks",
]

# Wagtail Apps
INSTALLED_APPS += [
    "wagtail.contrib.forms",
    "wagtail.contrib.redirects",
    "wagtail.contrib.settings",
    "wagtail.embeds",
    "wagtail.sites",
    "wagtail.users",
    "wagtail.snippets",
    "wagtail.documents",
    "wagtail.images",
    "wagtail.search",
    "wagtail.admin",
    "wagtail.contrib.routable_page",
    "wagtail.contrib.table_block",
    "wagtail",
    "wagtailmarkdown",
    "modelcluster",
    "taggit",
]

# Pattern Library (for Storybook) — on by default in every environment.
# Access is already fully gated by PatternLibraryStaffMiddleware (staff-only
# outside DEBUG), so this flag is just a kill switch, not an access control -
# set ENABLE_PATTERN_LIBRARY=false to disable Storybook's live rendering.
ENABLE_PATTERN_LIBRARY = env.bool("ENABLE_PATTERN_LIBRARY", default=True)

try:
    if ENABLE_PATTERN_LIBRARY:
        import pattern_library  # noqa: F401

        INSTALLED_APPS += ["pattern_library"]
except ImportError:
    ENABLE_PATTERN_LIBRARY = False

# Pre-built Storybook static bundle (output of `yarn build-storybook`).
# Served at /storybook/ by StorybookView, staff-only.
STORYBOOK_ROOT = BASE_DIR / "var" / "storybook"

# Our Apps
INSTALLED_APPS += [
    "ak",
    "users",
    "badges",
    "versions",
    "libraries",
    "mailing_list",
    "marketing",
    "news",
    "reports",
    "core",
    "feedback",
    "slack",
    "testimonials",
    "patches",
    "pages",
    "asciidoctor_sandbox",
    "release_tools",
    "donations",
    "printful",
]

# django-pattern-library settings (used by storybook-django)
PATTERN_LIBRARY = {
    "SECTIONS": (
        ("v3/includes", ["v3/includes"]),
        ("v3/examples", ["v3/examples"]),
        ("includes", ["includes"]),
    ),
    "TEMPLATE_SUFFIX": ".html",
    "PATTERN_BASE_TEMPLATE_NAME": "patterns/base.html",
    "BASE_TEMPLATE_NAMES": ["patterns/base.html"],
}

AUTH_USER_MODEL = "users.User"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
# See https://docs.djangoproject.com/en/4.2/ref/settings/#csrf-trusted-origins
csrf_trusted_origins = env.list(
    "CSRF_TRUSTED_ORIGINS", default=["http://0.0.0.0", "http://localhost"]
)
CSRF_TRUSTED_ORIGINS = [el.strip() for el in csrf_trusted_origins]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "tracer.middleware.RequestID",
    "django.middleware.security.SecurityMiddleware",
    # Adds an ETag from the final response body and answers conditional GETs
    #  with 304, so browsers and Fastly can revalidate instead of refetching.
    "django.middleware.http.ConditionalGetMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.middleware.PatternLibraryStaffMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "oauth2_provider.middleware.OAuth2TokenMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
    "waffle.middleware.WaffleMiddleware",
]

# django-waffle settings
WAFFLE_CREATE_MISSING_FLAGS = True
WAFFLE_FLAG_DEFAULT = False

if DEBUG:
    # These are necessary to turn on Whitenoise which will serve our static
    # files while doing local development
    MIDDLEWARE.append("whitenoise.middleware.WhiteNoiseMiddleware")
    WHITENOISE_USE_FINDERS = True
    WHITENOISE_AUTOREFRESH = True

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            str(BASE_DIR.joinpath("templates")),
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                # Django Admin Env Notice
                "django_admin_env_notice.context_processors.from_settings",
                # Django stuff
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.current_version",
                "core.context_processors.selected_version",
                "core.context_processors.active_nav_item",
                "core.context_processors.header_context",
                "core.context_processors.footer_context",
                "core.context_processors.debug",
                "core.context_processors.css_bundle",
            ],
        },
    }
]

WSGI_APPLICATION = "config.wsgi.application"


# Database
# https://docs.djangoproject.com/en/1.10/ref/settings/#databases

try:
    DATABASES = {
        "default": env.dj_db_url("DATABASE_URL"),
        "hyperkitty": env.dj_db_url("HYPERKITTY_DATABASE_URL"),
    }
except (ImproperlyConfigured, environs.EnvError):
    DATABASES = {
        "default": {
            "ENGINE": "django_db_geventpool.backends.postgresql_psycopg2",
            "HOST": env("PGHOST"),
            "NAME": env("PGDATABASE"),
            "PASSWORD": env("PGPASSWORD"),
            "PORT": env.int("PGPORT", default=5432),
            "USER": env("PGUSER"),
            "CONN_MAX_AGE": 0,
            "OPTIONS": {"MAX_CONNS": env.int("MAX_CONNECTIONS", default=20)},
        },
        "hyperkitty": {
            "ENGINE": "django_db_geventpool.backends.postgresql_psycopg2",
            "HOST": env("PGHOST"),
            "NAME": env("HYPERKITTY_DATABASE_NAME", default=""),
            "PASSWORD": env("PGPASSWORD"),
            "PORT": env.int("PGPORT", default=5432),
            "USER": env("PGUSER"),
            "CONN_MAX_AGE": 0,
            # Web requests only read this database from the ListPosting admin.
            "OPTIONS": {"MAX_CONNS": 3},
        },
    }

# Password validation
# Only used in production
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 9},
    },
    {"NAME": "users.validators.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sessions

# Give each project their own session cookie name to avoid local development
# login conflicts
SESSION_COOKIE_NAME = "config-sessionid"

# Increase default cookie age from 2 to 12 weeks
SESSION_COOKIE_AGE = 60 * 60 * 24 * 7 * 12

# Not "Strict": the social auth providers redirect back cross-site, and that
# request must still carry the session cookie for the callback to resolve.
SESSION_COOKIE_SAMESITE = "Lax"

# Internationalization
# https://docs.djangoproject.com/en/1.10/topics/i18n/

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/1.10/howto/static-files/

# The relative URL of where we serve our static files from
STATIC_URL = "/static/"

# Additional directories from where we should collect static files from
STATICFILES_DIRS = [
    BASE_DIR.joinpath("static"),
]

# Directory where collectstatic puts static files
STATIC_ROOT = str(BASE_DIR.joinpath("static_deploy"))

# Serve v3 pages the one stylesheet built by `yarn build:css` rather than the
# files it combines. Off by default in development, where the bind-mounted
# checkout only has the bundle if someone has run the build.
USE_CSS_BUNDLE = env.bool("USE_CSS_BUNDLE", default=not DEBUG)

# Directory where uploaded media is saved.
MEDIA_ROOT = os.path.join(BASE_DIR, "media")
# Public URL at the browser
MEDIA_URL = "/media/"

# Logging setup
# Configure struct log
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.stdlib.render_to_log_kwargs,
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

# Configure Python logging
root = logging.getLogger()
root.setLevel(logging.INFO)


handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(
    jsonlogger.JsonFormatter(
        "%(name)s %(levelname)s %(filename)s:%(lineno)d %(message)s"
    )
)

if LOCAL_DEVELOPMENT:
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s [%(levelname)s] %(filename)s:%(lineno)d - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )

root.addHandler(handler)

# Configure Redis
REDIS_HOST = env("REDIS_HOST", default="redis")

# Configure Celery
CELERY_BROKER_URL = f"redis://{REDIS_HOST}:6379"
CELERY_RESULT_BACKEND = f"redis://{REDIS_HOST}:6379"
CELERY_ACCEPT_CONTENT = ["application/json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "UTC"
CELERY_BROKER_TRANSPORT_OPTIONS = {
    "max_connections": env.int("MAX_CELERY_CONNECTIONS", default=60)
}
CELERY_RESULT_BACKEND_THREAD_SAFE = True
CELERY_RESULT_EXTENDED = True
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_ALWAYS_EAGER = env("CELERY_TASK_ALWAYS_EAGER", False)
# Reduce large amount of logging in redis. Usually 1 day.
CELERY_TASK_RESULT_EXPIRES = 3600
CELERY_WORKER_SEND_TASK_EVENTS = True
CELERY_TASK_SEND_SENT_EVENT = True

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"redis://{REDIS_HOST}:6379",
    },
    "static_content": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"redis://{REDIS_HOST}:6379/2",
        "TIMEOUT": env(
            "STATIC_CACHE_TIMEOUT", default="60"
        ),  # Cache timeout in seconds: 1 minute
    },
}

ENABLE_DB_CACHE = env.bool("ENABLE_DB_CACHE", default=False)

# Per-user profile contribution data cache. Invalidated on library imports via
# recompute_displayed_profile_roles; this TTL is only a safety net, sized to the
# daily recompute cadence (24 hours).
CONTRIBUTOR_DATA_CACHE_TIMEOUT = env.int(
    "CONTRIBUTOR_DATA_CACHE_TIMEOUT", default=60 * 60 * 24
)

# How long a user's "I have seen the newest post" acknowledgement is kept. Only
# a reclaim window for users who never come back; an expiry shows the nav dot
# once more, it never hides a genuinely new post.
POST_NOTIFICATION_SEEN_TIMEOUT = env.int(
    "POST_NOTIFICATION_SEEN_TIMEOUT", default=60 * 60 * 24 * 180
)

# Default interval by which to clear the static content cache
# New method: "never" clear, just overwrite, so that the id
# field doesn't expand without bounds.
CLEAR_STATIC_CONTENT_CACHE_DAYS = 7000

# Hyperkitty
HYPERKITTY_DATABASE_NAME = env("HYPERKITTY_DATABASE_NAME", default="")
if HYPERKITTY_DATABASE_NAME:
    HYPERKITTY_DATABASE_URL = "postgresql://{}:{}@{}:{}/{}".format(
        DATABASES["default"]["USER"],
        DATABASES["default"]["PASSWORD"],
        DATABASES["default"]["HOST"],
        DATABASES["default"]["PORT"],
        HYPERKITTY_DATABASE_NAME,
    )
else:
    HYPERKITTY_DATABASE_URL = ""

MAILMAN_CORE_DATABASE = env("MAILMAN_CORE_DATABASE", default="unknown")

# Mailman API credentials
MAILMAN_REST_API_URL = env("MAILMAN_REST_API_URL", default="http://localhost:8001")
MAILMAN_REST_API_VERSION = env("MAILMAN_REST_API_VERSION", default="3.1")
MAILMAN_REST_API_USER = env("MAILMAN_REST_API_USER", default="restadmin")
MAILMAN_REST_API_PASS = env("MAILMAN_REST_API_PASS", default="restpass")

# External Postorius (Mailman) instance where users manage their own mailing
# list subscriptions.
POSTORIUS_URL = env("POSTORIUS_URL", default="https://lists.boost.org/mailman3/lists/")

# Fastly API credentials
FASTLY_SERVICE = env("FASTLY_SERVICE", default="empty")
FASTLY_SERVICE2 = env("FASTLY_SERVICE2", default="empty")
FASTLY_API_TOKEN = env("FASTLY_API_TOKEN", default="empty")

HAYSTACK_CONNECTIONS = {
    "default": {
        "ENGINE": "haystack.backends.simple_backend.SimpleEngine",
    },
}

# Postgres' stock `english` config makes "Perez" and "Pérez" different lexemes.
# The unaccenting configs are created in core/migrations 0011 and 0012.
# Undeclared, the backend passes config=None and Postgres silently falls back
# to `default_text_search_config`. Wagtail vendors modelsearch under its own
# app config, which is why the setting is not MODELSEARCH_BACKENDS.
WAGTAILSEARCH_BACKENDS = {
    "default": {
        "BACKEND": "core.search_backends",
        "SEARCH_CONFIG": "english_unaccent",
        "AUTOCOMPLETE_SEARCH_CONFIG": "simple_unaccent",
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

AUTHENTICATION_BACKENDS = (
    "allauth.account.auth_backends.AuthenticationBackend",
    "oauth2_provider.backends.OAuth2Backend",
)

# GitHub settings

GITHUB_TOKEN = env("GITHUB_TOKEN", default=None)

# Org scope for the profile GitHub activity card. The node ID is pinned so
# boost_activity() never spends a REST call resolving it. Use the modern global
# ID form. REST node_id and GraphQL organization.id both still return the
# deprecated token form.
BOOST_GITHUB_ORG = "boostorg"
BOOST_GITHUB_ORG_NODE_ID = env("BOOST_GITHUB_ORG_NODE_ID", default="O_kgDOADBg4Q")
# contributionsCollection is capped at one year by GitHub.
BOOST_ACTIVITY_WINDOW_DAYS = 365
JDOODLE_API_CLIENT_ID = env("JDOODLE_API_CLIENT_ID", "")
JDOODLE_API_CLIENT_SECRET = env("JDOODLE_API_CLIENT_SECRET", "")

# Monday.com CRM integration
MONDAY_API_TOKEN = env("MONDAY_API_TOKEN", default="")
MONDAY_CONTACTS_BOARD_ID = env("MONDAY_CONTACTS_BOARD_ID", default="")
MONDAY_LEADS_BOARD_ID = env("MONDAY_LEADS_BOARD_ID", default="")

# Django Allauth settings

ACCOUNT_EMAIL_VERIFICATION = "mandatory"
ACCOUNT_CONFIRM_EMAIL_ON_GET = True
LOGIN_REDIRECT_URL = "home"
ACCOUNT_LOGOUT_ON_GET = True
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_ADAPTER = "users.account_adapters.AccountAdapter"
SOCIALACCOUNT_QUERY_EMAIL = True
SOCIALACCOUNT_LOGIN_ON_GET = True
ACCOUNT_UNIQUE_EMAIL = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True
if not DEBUG:
    ALLAUTH_TRUSTED_CLIENT_IP_HEADER = "X-Real-IP"

# Allow us to override some of allauth's forms
ACCOUNT_FORMS = {
    "reset_password_from_key": "users.forms.CustomResetPasswordFromKeyForm",
}

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "SCOPE": [
            "profile",
            "email",
        ],
        "AUTH_PARAMS": {
            "access_type": "online",
            "prompt": "select_account",
        },
        "OAUTH_PKCE_ENABLED": True,
    },
    "github": {},
}
if LOCAL_DEVELOPMENT:
    github_oauth_client_id = env("GITHUB_OAUTH_CLIENT_ID", default=None)
    github_oauth_secret = env("GITHUB_OAUTH_CLIENT_SECRET", default=None)
    if not github_oauth_client_id or not github_oauth_secret:
        logging.warning("Github OAuth credentials not set")
    else:
        SOCIALACCOUNT_PROVIDERS["github"] = {
            "APPS": [
                {
                    "client_id": github_oauth_client_id,
                    "secret": github_oauth_secret,
                }
            ]
        }
    google_oauth_client_id = env("GOOGLE_OAUTH_CLIENT_ID", default=None)
    google_oauth_secret = env("GOOGLE_OAUTH_CLIENT_SECRET", default=None)
    if not google_oauth_client_id or not google_oauth_secret:
        logging.warning("Google OAuth credentials not set")
    else:
        SOCIALACCOUNT_PROVIDERS["google"]["APPS"] = [
            {
                "client_id": google_oauth_client_id,
                "secret": google_oauth_secret,
            },
        ]


ACCOUNT_DEFAULT_HTTP_PROTOCOL = "http"
if not LOCAL_DEVELOPMENT:
    ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"
    SECURE_PROXY_SSL_HEADER = (
        "HTTP_X_FORWARDED_PROTO",
        ACCOUNT_DEFAULT_HTTP_PROTOCOL,
    )
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# Admin banner configuration
ENV_NAME = env("ENVIRONMENT_NAME", default="Unknown Environment")
IMAGE_TAG = env("IMAGE_TAG", default="Unknown Version")

if LOCAL_DEVELOPMENT:
    try:
        output = subprocess.check_output(
            ["git", "describe", "--tags"], universal_newlines=True
        )
        IMAGE_TAG = str(output.strip())
    except Exception:
        print("WARNING: Unable to run git, unable to determine local image tag")
        IMAGE_TAG = "UNKNOWN-VERSION"

ENVIRONMENT_NAME = f"{ENV_NAME} - {IMAGE_TAG}"

ENVIRONMENT_COLOR = "#718096"  # Gray for unknown

if ENV_NAME == "Development Environment":
    ENVIRONMENT_COLOR = "#38A169"  # Green
elif ENV_NAME == "Production Environment":
    ENVIRONMENT_COLOR = "#E53E3E"

# S3 Compatiable Storage Settings
if not LOCAL_DEVELOPMENT:
    AWS_ACCESS_KEY_ID = env("AWS_ACCESS_KEY_ID", default="changeme")
    AWS_SECRET_ACCESS_KEY = env("AWS_SECRET_ACCESS_KEY", default="changeme")
    MEDIA_BUCKET_NAME = env("MEDIA_BUCKET_NAME", default="changeme")
    AWS_STORAGE_BUCKET_NAME = MEDIA_BUCKET_NAME
    AWS_S3_OBJECT_PARAMETERS = {"CacheControl": "max-age=86400"}
    AWS_S3_USE_THREADS = False  # boto3 threads deadlock under gevent
    AWS_DEFAULT_ACL = None
    AWS_S3_ENDPOINT_URL = env(
        "AWS_S3_ENDPOINT_URL", default="https://sfo2.digitaloceanspaces.com"
    )
    AWS_S3_REGION_NAME = env("AWS_S3_REGION_NAME", default="sfo2")
    STORAGES = {
        "default": {"BACKEND": "core.storages.MediaStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
    MEDIA_URL = f"{AWS_S3_ENDPOINT_URL}/{MEDIA_BUCKET_NAME}/"

# Staticly rendered content from S3 such as Antora docs, etc
STATIC_CONTENT_AWS_ACCESS_KEY_ID = env(
    "STATIC_CONTENT_AWS_ACCESS_KEY_ID", default="changeme"
)
STATIC_CONTENT_AWS_SECRET_ACCESS_KEY = env(
    "STATIC_CONTENT_AWS_SECRET_ACCESS_KEY", default="changeme"
)
STATIC_CONTENT_BUCKET_NAME = env("STATIC_CONTENT_BUCKET_NAME", default="changeme")

STATIC_CONTENT_REGION = env("STATIC_CONTENT_REGION", default="us-east-2")

STATIC_CONTENT_AWS_S3_ENDPOINT_URL = env(
    "STATIC_CONTENT_AWS_S3_ENDPOINT_URL",
    default="https://s3.dualstack.us-east-2.amazonaws.com",
)

# LinkPreview API Key
# LINK_PREVIEW_API_KEY = env(
#     "LINK_PREVIEW_API_KEY", default="changeme"
# )

# JSON configuration of how we map static content in the S3 buckets to URL paths
STATIC_CONTENT_MAPPING = env(
    "STATIC_CONTENT_MAPPING", default="stage_static_config.json"
)

# Markdown content
BASE_CONTENT = env("BOOST_CONTENT_DIRECTORY", "/website")

# News: list of users who are allowed to post without requiring moderation.
# This complements the 'moderator' Group that also have posting privileges.
NEWS_MODERATION_ALLOWLIST = [
    # Add either a user's email address or a User instance PK. Mixing emails
    # with PKs is safe since users.User's PKs are integers.
]

# EMAIL SETTINGS
# Production sends through Mailgun (Anymail). Local development and any
# environment with CATCH_ALL_EMAIL enabled send to the maildev SMTP container
# instead. See docs/email.md. Every setting below is overridable via env
# so you can route test sends through your own email service provider -- either
# an SMTP provider (set EMAIL_HOST/EMAIL_PORT/EMAIL_HOST_USER/
# EMAIL_HOST_PASSWORD/EMAIL_USE_TLS) or an Anymail API backend (set
# EMAIL_BACKEND plus that backend's credentials in ANYMAIL).
EMAIL_HOST = env("EMAIL_HOST", default="maildev")
EMAIL_PORT = env.int("EMAIL_PORT", default=1025)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
# Use a "from" on a domain your provider has verified (some providers only
# accept senders on a domain you own).
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="boost@cppalliance.org")
SERVER_EMAIL = "errors@cppalliance.org"

# Route every outbound message to a catch-all SMTP sink (the maildev container)
# instead of a real email service provider, so QA can exercise flows that email
# real users without those users receiving anything. Enabled per environment in
# the Helm values files; never valid in production.
CATCH_ALL_EMAIL = env.bool("CATCH_ALL_EMAIL", default=False)
DEPLOYMENT_ENVIRONMENT = env("X_DEPLOYMENT_ENV", default="")

IS_PRODUCTION = is_production(DEPLOYMENT_ENVIRONMENT, ENV_NAME)

if catch_all_conflicts_with_production(
    CATCH_ALL_EMAIL, DEPLOYMENT_ENVIRONMENT, ENV_NAME
):
    raise ImproperlyConfigured("CATCH_ALL_EMAIL must not be enabled in production")

if LOCAL_DEVELOPMENT or CATCH_ALL_EMAIL:
    EMAIL_BACKEND = env(
        "EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend"
    )
    # smtplib blocks forever without this. A sink that accepts the connection but
    # never sends a banner would otherwise stall the request thread or Celery
    # worker that is sending, instead of raising.
    EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=10)
    # Credentials for an Anymail backend, as a JSON env var, e.g.
    # ANYMAIL='{"<PROVIDER>_API_TOKEN": "..."}'. Empty/ignored for plain SMTP.
    ANYMAIL = env.json("ANYMAIL", default={})
else:
    EMAIL_BACKEND = "anymail.backends.mailgun.EmailBackend"
    ANYMAIL = {
        "MAILGUN_API_KEY": env("MAILGUN_API_KEY", default="changeme"),
        "MAILGUN_SENDER_DOMAIN": env(
            "MAILGUN_SENDER_DOMAIN", default="boost.revsys.dev"
        ),
    }

CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOW_CREDENTIALS = True
SESSION_COOKIE_HTTPONLY = True

CORS_ALLOW_METHODS = (
    "DELETE",
    "GET",
    "OPTIONS",
    "PATCH",
    "POST",
    "PUT",
)

CORS_ALLOW_HEADERS = (
    *default_headers,
    "hx-request",
    "hx-target",
    "hx-current-url",
    "credentials",
)

# Legacy Artifactory settings
# Please note that these settings are not used in the current version of the site,
# but are kept here for reference.
ARTIFACTORY_URL = env(
    "ARTIFACTORY_URL", default="https://boostorg.jfrog.io/artifactory/api/storage/main/"
)
MIN_ARTIFACTORY_RELEASE = "boost-1.63.0"

# archives.boost.io settings
# This is the URL where the archives.boost.io site is hosted.
ARCHIVES_URL = env("ARCHIVES_URL", default="https://archives.boost.io/")
MIN_ARCHIVES_RELEASE = "boost-1.63.0"

# The min Boost version is the oldest version of Boost that our import scripts
# will retrieve.
MINIMUM_BOOST_VERSION = "1.16.1"
# The highest Boost version with its docs stored in S3
MAXIMUM_BOOST_DOCS_VERSION = "boost-1.30.2"

# In Progress Release Notes URL
RELEASE_NOTES_IN_PROGRESS_URL = "https://raw.githubusercontent.com/boostorg/website/master/users/history/in_progress.html"
RELEASE_NOTES_IN_PROGRESS_CACHE_KEY = "release-notes-in-progress"

# Boost Google Calendar
BOOST_CALENDAR = "5rorfm42nvmpt77ac0vult9iig@group.calendar.google.com"
CALENDAR_API_KEY = env("CALENDAR_API_KEY", default="changeme")
PLAUSIBLE_STATS_KEY = env("PLAUSIBLE_STATS_KEY", default="changeme")
POSTS_RANKING_GRAVITY = env.float("POSTS_RANKING_GRAVITY", default=2.0)
EVENTS_CACHE_KEY = "homepage_events"
EVENTS_CACHE_TIMEOUT = 300  # 5 min

# Homepage "Boost in numbers" commit chart. The underlying data only changes
# when a new release's commits are imported, so a day-long TTL is safe.
COMMIT_DATA_CACHE_KEY = "homepage_commit_data_by_release"
COMMIT_DATA_CACHE_TIMEOUT = 60 * 60 * 24  # 1 day

# Release contributors don't change until the next release, so cache them for a day.
CONTRIBUTORS_CACHE_KEY = "release_top_contributors"
CONTRIBUTORS_CACHE_TIMEOUT = 60 * 60 * 24  # 1 day

# OAuth settings
OAUTH_APP_NAME = (
    "Boost OAuth Concept"  # Stored in the admin; replicated for convenience
)

# Frame loading
X_FRAME_OPTIONS = "SAMEORIGIN"

SLACK_BOT_TOKEN = env("SLACK_BOT_TOKEN", default="")

ACCOUNT_DELETION_GRACE_PERIOD_DAYS = 10

if DEBUG_TOOLBAR:
    INSTALLED_APPS += ["debug_toolbar"]
    INTERNAL_IPS = ["127.0.0.1", "localhost"]
    DEBUG_TOOLBAR_CONFIG = {
        "SHOW_TOOLBAR_CALLBACK": lambda x: True,
        "ROOT_TAG_EXTRA_ATTRS": "hx-preserve",
    }
    MIDDLEWARE.append("debug_toolbar.middleware.DebugToolbarMiddleware")

BOOST_BRANCHES = ["master", "develop"]
OPENROUTER_URL = "https://openrouter.ai/api/v1"
OPENROUTER_API_KEY = env("OPENROUTER_API_KEY")
SUMMARIZATION_MODEL = env("SUMMARIZATION_MODEL", default="gpt-oss-120b")
WHATS_NEW_MODEL = env("WHATS_NEW_MODEL", default="gpt-oss-120b")

ALGOLIA = {
    "app_id": env("ALGOLIA_APP_ID", None),
    "analytics_api_key": env("ALGOLIA_ANALYTICS_API_KEY", None),
    "region": env("ALGOLIA_APP_REGION", "us"),
}

# Min Algolia search_count to enter the homepage LLM candidate set.
# Raise in prod to drop one-off curiosity searches; keep at 1 locally for data.
POPULAR_SEARCH_TERMS_MIN_SEARCH_COUNT = env.int(
    "POPULAR_SEARCH_TERMS_MIN_SEARCH_COUNT", default=1
)

# Required by Wagtail
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10_000
WAGTAIL_SITE_NAME = "Boost.org"
# Notification emails (templates/wagtailadmin/notifications/) build every
# absolute URL from this via Wagtail's `base_url_setting` tag, since they
# fire from signals with no request to take a host from. Stage/production
# set the env var explicitly (see kube/), so this default only ever applies
# locally or in CI - without it, those emails would link to production even
# when sent from a laptop.
WAGTAILADMIN_BASE_URL = env(
    "WAGTAILADMIN_BASE_URL",
    default="http://localhost:8000" if LOCAL_DEVELOPMENT else "https://www.boost.org",
)
WAGTAILADMIN_NOTIFICATION_INCLUDE_SUPERUSERS = False
# Without this, Wagtail's own workflow-submitted/approved/rejected notices
# (templates/wagtailadmin/notifications/, overridden below with the V3 brand)
# only ever send their .txt part.
WAGTAILADMIN_NOTIFICATION_USE_HTML = True
WAGTAILDOCS_EXTENSIONS = [
    "csv",
    "docx",
    "key",
    "odt",
    "pdf",
    "pptx",
    "rtf",
    "txt",
    "xlsx",
    "zip",
]
RICH_TEXT_FEATURES = [
    "h1",
    "h2",
    "h3",
    "bold",
    "italic",
    "link",
    "ol",
    "ul",
    "code",
    "blockquote",
]
WAGTAILMARKDOWN = {
    "autodownload_fontawesome": True,
    # The V3 WYSIWYG editor serialises its Underline mark as a literal <u>,
    # which nh3's default allowlist strips.
    "allowed_tags": ["u"],  # optional. a list of HTML tags. e.g. ['div', 'p', 'a']
    "allowed_styles": [],  # optional. a list of styles
    "allowed_attributes": {},  # optional. a dict with HTML tag as key and a list of attributes as value
    "allowed_settings_mode": "extend",  # optional. Possible values: "extend" or "override". Defaults to "extend".
    # Renders a ```mermaid fence as a diagram instead of a code block; see
    # core.markdown_extensions.
    "extensions": [
        "core.markdown_extensions"
    ],  # optional. a list of python-markdown supported extensions
    "extension_configs": {},  # optional. a dictionary with the extension name as key, and its configuration as value
    "extensions_settings_mode": "extend",  # optional. Possible values: "extend" or "override". Defaults to "extend".
    "tab_length": 4,  # optional. Sets the length of tabs used by python-markdown to render the output. This is the number of spaces used to replace with a tab character. Defaults to 4.
}


# DOWNSCALING PREFERRED VALUES
DOWNSCALED_IMAGE_HEIGHT = 720  # Preferred height to downscale to
DOWNSCALED_IMAGE_WIDTH = 1440  # preferred width to downscale to
DOWNSCALE_IMAGE_THRESHOLD = 1 * 1024 * 1024  # threshold overwhich to downscale

# STRIPE SETTINGS
STRIPE_PRIVATE_KEY = env("STRIPE_PRIVATE_KEY", "")
STRIPE_PUBLIC_KEY = env("STRIPE_PUBLIC_KEY", "")

# PRINTFUL SETTINGS
PRINTFUL_API_TOKEN = env("PRINTFUL_API_TOKEN", "")
# Store that receives orders; needed when the token can see more than one store
PRINTFUL_STORE_ID = env("PRINTFUL_STORE_ID", None)
PRINTFUL_CONFIRM_ORDERS = env.bool("PRINTFUL_CONFIRM_ORDERS", default=False)
