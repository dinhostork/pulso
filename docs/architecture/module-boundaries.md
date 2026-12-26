# Backend module boundaries

Pulso has one backend codebase and one primary PostgreSQL database. Domain
modules express logical ownership inside that modular monolith; they are not
independent deployable services. This maps
[ADR-0001](../adr/0001-modular-monolith-with-workers.md) into the initial code layout.

## Current packages

| Path | Responsibility |
| --- | --- |
| `backend/config/` | Shared application wiring (`common`), separate development/test settings, URL composition and ASGI/WSGI entry points |
| `backend/api/` | Product HTTP route registry (`/api/auth/`, Reading and News product routes) and the shared private HTTP envelope in `api/http.py`; no domain rules |
| `backend/health/` | Unauthenticated liveness/readiness endpoints and bounded dependency probes (issue #5); not part of the product API |
| `backend/accounts/` | Account identity, Django model integration, initial migration and JWT login/logout/refresh/current-user endpoints (issue #6, ADR-0009) |
| `backend/database/` | Shared PostgreSQL extension migration; no product models |
| `backend/semantic/` | Shared semantic infrastructure (#86): embedding model identity, provider port and errors, the local (fastembed) and deterministic adapters, the provider factory and vector validation. No models, no migrations, no domain rules, no settings and no logging; it imports neither Django nor any product module, and News and Opinions depend on it. `tests/test_import_boundaries.py` enforces this and that Opinions never imports `news.application`/`news.adapters` beyond the declared read interfaces. |
| `backend/diagnostics/` | Temporary Celery/Redis infrastructure diagnostic (issue #4); no product models or domain rules |
| `backend/news/` | News-owned publication persistence (Source, SourceEndpoint, IngestionRun, RawArticle, Article) and the Story Engine (Story, StoryArticle, ArticleEmbedding, StoryEmbedding, ArticleStoryProcessing, Topic, Entity, StoryTopic, StoryEntity and the StorySynthesis tables); `adapters/` fetch and parse feeds and implement the embedding, extraction and synthesis ports, `application/` runs ingestion, processing, Story matching, refresh and operations, `domain/` holds pure rules, `tasks.py` orchestrates Celery work, `logging.py` supplies context, and management commands provide the operator surface. See the [News Core architecture](news-core.md) and the [Story Engine architecture](story-engine.md). |

The Phase 3 `reading` module (`backend/reading/`) owns private Bookmarks (#42),
FeedImpressions (#43) and ReadingEvents (#128): models, application services,
thin DRF adapters, the hourly retention tasks and the `reading_prune_impressions`
command. `recommendation` serves the intake of ReadingEvents. It also composes the
authenticated feed and Story detail with viewer decoration (#47), while News
serializes the factual fields and adapts the user-independent source list
(`news/serializers.py`, `news/views.py`). The endpoint map is in the
[Mobile Feed architecture](mobile-feed.md#http-adapters-47). See the
[Mobile Feed architecture](mobile-feed.md) and
[ADR-0011](../adr/0011-reading-ownership-and-story-references.md).

Accounts uses Django's `AbstractUser` and a database-generated `BigAutoField`
primary key. Future relationships use `settings.AUTH_USER_MODEL` in model fields
and `get_user_model()` at runtime. Username/password and permissions retain
Django behavior. `accounts/views.py` and `accounts/serializers.py` are thin
DRF adapters around `django.contrib.auth.authenticate()` and
`djangorestframework-simplejwt`, not a separate application-service layer:
there is still no product use case beyond authenticating an existing
account, so no additional indirection was introduced for its own sake. Phase 4
added a public display name with private profile endpoints (#55) and
coordinated account deletion (#64); positions live in Opinions, and there is
still no registration contract.

News's module-local `application/` package is the boundary for its ingestion
use cases: `ingest.py` fetches an endpoint and stores raw revisions, and
`process.py` normalizes one revision and applies the deduplication decision.
The rules those services coordinate stay in `domain/` as pure functions —
`urls.py`, `fingerprints.py`, `identity.py`, `normalization.py` and `dedup.py`
import no Django, no models and no settings. `tasks.py` implements Celery
orchestration, `management/commands/` provides operator commands, and
`logging.py` supplies structured context. The Story Engine follows the same
layering: `story_ports.py` defines the extractor and synthesizer protocols
(the embedding port is in `semantic`); `embeddings.py`, `story_candidates.py`, `story_verification.py`,
`story_matching.py`, `story_processing.py`, `story_refresh.py`,
`story_enrichment.py`, `story_synthesis.py` and `story_inspection.py` coordinate
the use cases; `domain/stories.py`, `story_matching.py`, `event_anchors.py`,
`embeddings.py` and `enrichment.py` hold its pure rules; `adapters/` supplies
the rule-based extractor and the extractive synthesizer, while the embedding
providers come from `semantic`. See the [Story Engine architecture](story-engine.md).
The route registry is the integration point for HTTP adapters; it must not
accumulate domain rules. Phase 3 (#41) added user-independent product read
DTOs and selectors in `news.application.story_read`, plus signed keyset cursor
primitives in `news.application.story_cursors`; News serves the source list
over HTTP (#47), while viewer decoration and feed/detail composition stay in
Reading. The opt-in `news_demo_articles` command (#52) adds fictional
publications for local demos; it writes News Core provenance only and never
runs automatically.

The Expo client in `mobile/` consumes these contracts and owns no durable
product state: the server remains the authority for Stories, Bookmarks and
accepted FeedImpressions (see the
[mobile README](../../mobile/README.md#saved-and-bookmarks)).

## Dependency direction

```text
HTTP / worker adapters → application use cases → domain rules / ports
                                               ↑
                                    infrastructure implements ports
```

HTTP adapters parse requests and translate results. Application services
coordinate use cases and transactions. Domain rules remain independent of DRF,
Celery, Redis and provider SDKs. Infrastructure supplies persistence and external
integrations through ports when the use case needs that separation.

The current Account model is a Django persistence/authentication integration;
it is not a framework-independent domain layer. Future product rules should not
be placed in serializers, views, tasks or settings merely because those files
are convenient. Do not add wrapper repositories around Django without a concrete
boundary to protect. Cross-module writes go through the owner's application
interface rather than another module's internal models.

## Logical ownership

| Module | Owns | Current state |
| --- | --- | --- |
| Accounts | Stable user identity and account authentication foundation | User model plus JWT login/logout/refresh/current-user endpoints ([ADR-0009](../adr/0009-jwt-mobile-authentication.md)); a public, non-unique `display_name` with private profile endpoints (#55, [ADR-0014](../adr/0014-opinion-core-authorship-moderation.md)); coordinated account deletion (#64); no registration |
| News | Source publications, Articles, Stories and source-grounded factual synthesis | News Core: RSS/JSON Feed ingestion, deterministic normalization and deterministic deduplication ([ADR-0010](../adr/0010-article-identity-and-deduplication.md)). Story Engine: versioned Article/Story embeddings, pgvector candidate retrieval, deterministic matcher v3, Article → Story associations, snapshot/compare-and-swap Story refresh, Topics and Entities, extractive source-grounded synthesis, Celery processing, reconciliation, reprocessing and operator commands ([Story Engine architecture](story-engine.md)). Story-side state is derived and never cascades into Article provenance; since Phase 3, Story IDs are user-facing references, so a bookmarked Story is archived (never deleted) when it empties ([ADR-0011](../adr/0011-reading-ownership-and-story-references.md)). User-independent read DTOs, cursors and the source-list endpoint (#41/#47) |
| Opinion | Human Opinions, positions, replies, representation and moderation | Phase 4 implemented in `opinions`. Accounts owns identity and coordinates erasure through Opinion Core. Derived Perspectives and the Pulse belong to the Opinion Engine (Phase 5, implemented in `opinions`; see the [Opinion Engine design](opinion-engine.md)). |
| Reading | Private Bookmark, FeedImpression and ReadingEvent lifecycle; feed composition and viewer decoration through News read interfaces | Implemented in Phase 3: Bookmarks and Saved pages (#42), FeedImpression intake (#43), ReadingEvent rows and automatic retention of both (#128), authenticated feed/detail composition (#47). It never owns shared Story facts or recommendation |
| Recommendation | Discovery ranking, interests and ranking signals | Phase 6 in progress ([Recommendation design](recommendation.md)): the `recommendation` package owns its private tables and the deletion preview counts (#127), and serves the intake of reading events behind the reader's preference (#128), the reader's preferences, dismissals and reset (#131), stored profiles (#138), and the For you order at `/api/feed/for-you` (#139, #140), and the operator commands (#141). `/api/feed` stays shared and non-personalized |
| Moderation | Moderation decisions and eligibility policies, coordinated with content owners | Planned; policies and interfaces remain undecided |
| Notifications | Notification delivery coordination and provider integration | Planned; no package or models |

These ownership boundaries preserve the accepted decisions:

- [ADR-0002](../adr/0002-postgresql-pgvector.md): PostgreSQL is the shared primary
  datastore; pgvector lives alongside relational data and holds the Story
  Engine's Article and Story embeddings. Sharing a database
  does not transfer table ownership. The root Compose stack provides local
  PostgreSQL/pgvector; the `database` infrastructure app enables `vector`
  through a Django migration.
- [ADR-0003](../adr/0003-article-not-equal-story.md): News keeps Articles distinct
  from Stories and preserves source provenance.
- [ADR-0004](../adr/0004-ai-is-not-a-source.md): generated output is derived;
  Articles and human Opinions remain authoritative inputs. Provider integrations
  must not become sources of factual truth.
- [ADR-0006](../adr/0006-opinion-not-equal-perspective.md): Opinion owns the
  distinction between human-authored Opinions and derived Perspectives.
- [ADR-0007](../adr/0007-pulse-counts-unique-users.md): stable account references
  support one active position per user per Story later. Account identity alone
  does not implement positions, unique-person verification or Pulse counting.
- [ADR-0008](../adr/0008-recommend-stories-not-truth.md): Recommendation consumes
  domain data to rank discovery; it cannot rewrite Story facts, source evidence,
  Perspectives or Pulse state.
- [ADR-0010](../adr/0010-article-identity-and-deduplication.md): News owns
  publication identity. A canonical URL is globally unique and belongs to one
  Source; another Source's delivery of it is recorded as a conflict and never
  re-attributes the Article. Exact-content republications stay separate
  Articles linked with `duplicate_of`. Deduplication is not Story clustering,
  and no semantic similarity takes part in it.

## Background execution

Under [ADR-0005](../adr/0005-asynchronous-processing-with-celery.md), the API,
Celery worker and optional Celery Beat scheduler share the same backend
codebase and image (`config/celery.py`, wired from `config/__init__.py`) as
separate Compose services/processes. Task adapters invoke application
services, dispatch after successful database commit where needed, and account
for repeat execution: `CELERY_TASK_ACKS_LATE`/`CELERY_TASK_REJECT_ON_WORKER_LOST`
are both enabled, so persistent task effects must be idempotent. Redis and
task-result metadata are not authoritative domain storage. `diagnostics/` is
the issue #4 diagnostic app proving this infrastructure with a harmless task;
News adds product tasks and Beat schedules; `diagnostics/` itself adds no product
behavior. See the worker infrastructure section of [backend/README.md](../../backend/README.md).

## Test isolation

The opt-in `postgres-test` Compose service is a disposable PostgreSQL/pgvector
instance, separate from the development database and volume. pytest-django
applies the same migrations in `test_pulso` and destroys it after each default
session. This verifies persistence without creating additional domain modules.
