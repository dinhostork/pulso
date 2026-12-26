"""Shared settings. Local development must explicitly opt into DEBUG."""

from django.core.exceptions import ImproperlyConfigured

from .common import *  # noqa: F403
from .environment import boolean, choice, port, positive_int, required

SECRET_KEY = required("SECRET_KEY")
DEBUG = boolean("DEBUG")
NEWS_FETCH_ALLOW_PRIVATE_NETWORKS = boolean("NEWS_FETCH_ALLOW_PRIVATE_NETWORKS")
ALLOWED_HOSTS = [host.strip() for host in required("ALLOWED_HOSTS").split(",")]
if any(not host for host in ALLOWED_HOSTS) or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("ALLOWED_HOSTS must list explicit nonempty hosts")
if not DEBUG and (
    len(SECRET_KEY) < 50
    or len(set(SECRET_KEY)) < 5
    or SECRET_KEY.startswith(("local-only-", "django-insecure-"))
):
    raise ImproperlyConfigured("SECRET_KEY must be a strong non-example key when DEBUG=false")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": required("POSTGRES_DB"),
        "USER": required("POSTGRES_USER"),
        "PASSWORD": required("POSTGRES_PASSWORD"),
        "HOST": required("POSTGRES_HOST"),
        "PORT": port("POSTGRES_PORT"),
        "OPTIONS": {"connect_timeout": 5},
    }
}
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

REDIS_HOST = required("REDIS_HOST")
REDIS_PORT = port("REDIS_PORT")
# Redis is a broker/result cache, not authoritative persistence (ADR-0005).
# Broker and result backend share logical DB 0; there is only one process
# group using it outside of tests, so separate DB indices add no isolation
# value here (see settings_test.py for the isolated test DB index).
CELERY_BROKER_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}/0"
CELERY_RESULT_BACKEND = f"redis://{REDIS_HOST}:{REDIS_PORT}/0"

# Disabled by default: the diagnostic schedule is an infrastructure probe, not
# a product job. Enabling it verifies Celery Beat locally with the harmless
# diagnostic task; see the worker infrastructure section of README.md.
CELERY_DIAGNOSTIC_BEAT_ENABLED = boolean("CELERY_DIAGNOSTIC_BEAT_ENABLED")
# News ingestion schedules (issue #19). Enabled by default: a deployment that
# runs Beat is expected to poll its configured endpoints. The two flags are
# independent; neither one enables or disables the other's entries.
NEWS_INGESTION_ENABLED = boolean("NEWS_INGESTION_ENABLED", default=True)
NEWS_POLL_DISPATCH_INTERVAL_SECONDS = positive_int(
    "NEWS_POLL_DISPATCH_INTERVAL_SECONDS", default=300
)
# Story processing (#29): off by default, like a development stack that has
# not opted into semantic work. When on, committed Articles are dispatched to
# the Story tasks and Beat runs the reconciliation sweep.
NEWS_STORY_PROCESSING_ENABLED = boolean("NEWS_STORY_PROCESSING_ENABLED")
# Opinion Engine (#90, #94): off by default. When on, hooked participation
# writes dispatch `opinions.refresh_discussion` after commit and Beat runs the
# reconciliation sweep.
OPINIONS_DISCUSSION_REFRESH_ENABLED = boolean("OPINIONS_DISCUSSION_REFRESH_ENABLED")
RECOMMENDATION_RANKER = choice(
    "RECOMMENDATION_RANKER",
    ("model", "rule"),
    default=RECOMMENDATION_RANKER,  # noqa: F405
)

# Retention is a promise of the personalization notice, so no flag gates it. An
# entry nobody consumed expires instead of piling up behind an absent worker.
CELERY_BEAT_SCHEDULE = {
    f"reading-prune-{name}": {
        "task": f"reading.prune_{task}",
        "schedule": float(READING_PRUNE_INTERVAL_SECONDS),  # noqa: F405
        "options": {"expires": READING_PRUNE_INTERVAL_SECONDS},  # noqa: F405
    }
    for name, task in (("impressions", "feed_impressions"), ("events", "reading_events"))
} | {
    f"recommendation-{name}": {
        "task": f"recommendation.{task}",
        "schedule": float(RECOMMENDATION_MAINTENANCE_INTERVAL_SECONDS),  # noqa: F405
        "options": {"expires": RECOMMENDATION_MAINTENANCE_INTERVAL_SECONDS},  # noqa: F405
    }
    for name, task in (("rebuild-profiles", "rebuild_profiles"), ("prune", "prune_expired"))
}
if CELERY_DIAGNOSTIC_BEAT_ENABLED:
    CELERY_BEAT_SCHEDULE["diagnostic-ping"] = {
        "task": "diagnostics.tasks.diagnostic_ping",
        "schedule": 30.0,
    }
if NEWS_INGESTION_ENABLED:
    CELERY_BEAT_SCHEDULE["news-poll-due-endpoints"] = {
        "task": "news.tasks.poll_due_endpoints",
        "schedule": float(NEWS_POLL_DISPATCH_INTERVAL_SECONDS),
    }
    CELERY_BEAT_SCHEDULE["news-reconcile-pending"] = {
        "task": "news.tasks.reconcile_pending_raw_articles",
        "schedule": 3600.0,
    }
    CELERY_BEAT_SCHEDULE["news-prune-runs"] = {
        "task": "news.tasks.prune_ingestion_runs",
        "schedule": 604800.0,
    }
if NEWS_STORY_PROCESSING_ENABLED:
    CELERY_BEAT_SCHEDULE["news-story-reconcile"] = {
        "task": "news.tasks.reconcile_article_stories",
        "schedule": float(NEWS_STORY_RECONCILE_INTERVAL_SECONDS),  # noqa: F405
    }
if OPINIONS_DISCUSSION_REFRESH_ENABLED:
    CELERY_BEAT_SCHEDULE["opinions-discussion-reconcile"] = {
        "task": "opinions.reconcile_discussions",
        "schedule": float(OPINIONS_DISCUSSION_RECONCILE_INTERVAL_SECONDS),  # noqa: F405
    }
