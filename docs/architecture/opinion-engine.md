# Opinion Engine (Phase 5)

Status: **proposed** (#85). Each section names the issue that implements it
and becomes "implemented" when that issue lands. This document is the single
source of truth for Phase 5 behaviour. Decisions are recorded in
[ADR-0016](../adr/0016-perspectives-are-rebuildable-generations.md),
[ADR-0017](../adr/0017-pulse-is-a-live-count.md) and
[ADR-0018](../adr/0018-counterpoint-is-a-derived-relation.md). Wire examples
live in [`docs/contracts/opinion-engine`](../contracts/opinion-engine/README.md).

Phase 5 turns the Phase 4 discussion into its structured layer. **The Pulse**
shows how participants are positioned on a Story. **Perspectives** group
published Opinions by the reasoning they share within one position.
**Counterpoints** link Perspectives across positions, so disagreement stays
one tap away. Recurring arguments inside a Perspective are deferred to a later
phase.

## Approved product decisions

| Decision | Rule |
| --- | --- |
| D-1 Scope | Pulse, Perspectives and counterpoints. No `PerspectiveArgument` in this phase. |
| D-2 Text | No generated prose. A Perspective shows 2–4 system key terms, marked as a system label, and quoted representative Opinions. |
| D-3 Partition | Perspectives are formed within (Story, position). |
| D-4 Thresholds | Counts are always shown; percentages appear from 10 participants; a Perspective needs at least 3 eligible Opinions; unassigned Opinions stay reachable. |
| D-5 Identity | Every refresh regenerates groups; a group keeps a previous Perspective's public ID when Jaccard ≥ 0.5 on members; otherwise the old ID answers `perspective_changed`. |
| D-6 Represents me | No role in Perspectives: no Perspective marks, and marks never choose representatives. |
| D-7 Language | English only, with the pinned local model already used by the Story Engine. |

## Ownership

| Module | Phase 5 responsibility |
| --- | --- |
| `semantic` (new infrastructure package, #86) | Embedding model identity, provider port, local and deterministic adapters, vector validation. No tables, no Django, no domain rules. |
| News | Unchanged behaviour; imports the embedding port from `semantic`. Still grants the Story participation check. |
| Opinions | Opinion embeddings, discussion state, generations, lineages, Perspectives, memberships, relations, the Pulse read, tasks and operator commands. |
| Accounts | Erasure keeps calling Opinion Core, which now also purges derived rows. |
| Reading | Unchanged: no Pulse or Perspective data in Feed or Story DTOs. |
| Mobile | Pulse and Perspective screens and counterpoint navigation. |

The engine never writes an `opinions_opinion` row, and News never reads
Opinion Engine tables.

## Glossary

| Term | Meaning |
| --- | --- |
| Eligible Opinion | `PUBLISHED`, on an `ACTIVE` Story. `REMOVED` and `DELETED` Opinions and all replies are excluded. |
| Eligible membership | A membership whose Opinion is `PUBLISHED` and whose `opinion_revision` equals the Opinion's current revision. Every public count and list uses eligible memberships only. |
| Partition | The eligible Opinions of one Story with one position value. |
| Discussion generation | One coherent computation of a Story's Perspectives from one input signature. Only one is current. |
| Input signature | SHA-256 over the sorted `(opinion_id, revision, position)` triples of eligible Opinions, plus `model_key`, `clustering_key` and `labeler_key`. |
| Perspective | A group of at least 3 eligible Opinions of one partition, in one generation, carrying a lineage. |
| Lineage | The public, stable identity of a Perspective across generations. |
| Unassigned Opinion | An eligible Opinion in no visible Perspective. It stays reachable through the Phase 4 list. |
| Counterpoint | A derived relation from one Perspective to a Perspective under a different position that addresses the same point. |

## Pulse (#87)

Status: **implemented** (#87): `GET /api/stories/{story_id}/pulse`,
`opinions/application/pulse.py`, rounding in `opinions/domain/pulse.py`.
Until #98 the response has no `perspectives` member and no
`viewer.perspective_id`, so mobile does not consume it yet.

The Pulse is a **live count**. Each request counts the Story's `ACTIVE`
Positions grouped by value, inside a short `REPEATABLE READ, READ ONLY`
transaction, using the index `(story, state, value)` on `opinions_position`
(`opinions_position_pulse_idx`, migration `0003_position_pulse_index`). The
count is `COUNT(*)`, so it reads nothing outside the index and runs as an
index-only scan.
There is no aggregate table, counter, cache or snapshot; `PulseSnapshot`
belongs to Phase 7. `SUSPENDED` (moderation) and `WITHDRAWN` Positions do not
count. Replies, marks and memberships never change it.

Percentages use the largest-remainder method over integers. Floors are taken
first; the remaining points go to the largest remainders, ties in SUPPORT,
OPPOSE, PARTIAL, UNDECIDED order. They sum to exactly 100. Below
`OPINIONS_PULSE_MIN_PARTICIPANTS` (10), or at 0 participants, every `percent`
is `null` and `percentages_shown` is false. The participant count is always
returned.

An unknown Story returns 404 `story_not_found` and an archived Story 410
`story_unavailable`. The Pulse never appears on Feed cards and never
influences Feed ordering (ADR-0008).

## Discussion state (#90, #94)

```mermaid
stateDiagram-v2
    [*] --> STALE: first hooked write
    STALE --> CURRENT: generation persisted with an unchanged signature
    STALE --> STALE: signature changed during the refresh
    STALE --> FAILED: provider or refresh failure
    FAILED --> STALE: hooked write, sweep or operator refresh
    CURRENT --> STALE: hooked write
```

`DiscussionState` holds one row per Story: `refresh_state`, `input_signature`,
`refresh_error` (`provider_failed` or `refresh_failed`), `attempts`,
`refreshed_at` and `updated_at`. Readers of a `STALE` or `FAILED` Story get the
last current generation labelled `UPDATING`. A Story with eligible Opinions
but no generation yet is also `UPDATING`, with empty lists.

## Lock order (#90)

Account `FOR KEY SHARE` → Story `FOR SHARE` → Position `FOR UPDATE` →
Opinion → Reply → **DiscussionState `FOR UPDATE`** → derived rows
(embeddings, generations, lineages, memberships, relations) → leaf rows
(marks, reports, audit).

The DiscussionState row is the mutex for every derived write of its Story.
The worker never locks Account, Position, Opinion or Reply rows. Account
erasure touches Stories in ascending ID order.

## Write-path hooks (#90)

| Operation | Effect in the same transaction |
| --- | --- |
| Publish, republish, restore, and an edit that changes body or position | Upsert DiscussionState to `STALE` (unconditionally), then one `on_commit` dispatch per Story |
| Author delete; account erasure | DiscussionState `STALE` **first**, then delete the Opinion's embeddings and memberships, then dispatch |
| Moderation removal | DiscussionState `STALE` and dispatch. The embedding is kept for a possible restore; read-time eligibility hides the Opinion at once |
| Reply create/edit/delete, Represents me, reports, report dismissal, display-name changes, no-op edits | Nothing |

The upsert is unconditional. A conditional "only when not already STALE"
update takes no row lock when the row is already `STALE`, so it could miss a
refresh that is about to commit `CURRENT` with an input that no longer
matches. Purges take the lock before deleting: under READ COMMITTED, the
DELETE that runs after the lock is granted sees rows a concurrent refresh
committed while this transaction waited.

## Erasure of derived data (#90)

No derived row outlives erased text. Author deletion and account erasure
delete the Opinion's `OpinionEmbedding` and `OpinionPerspective` rows in the
transaction that purges its body. Embeddings are never recreated for an
Opinion that is no longer `PUBLISHED` or `REMOVED` with the same revision
(refresh step 3). `opinion_integrity` (#97) verifies both properties.

## Refresh task (#94)

`opinions.refresh_discussion(story_id)`:

1. Skip unless the Story is `ACTIVE` and the state is `STALE` or `FAILED`.
2. Snapshot in `REPEATABLE READ READ ONLY`: eligible Opinions
   `(id, revision, position, body)`, their embeddings for the configured
   `model_key`, and the current generation's memberships for lineage. Compute
   signature S.
3. Embed missing or outdated revisions in batches of at most 32, outside any
   transaction. Persist each batch in a short transaction holding
   DiscussionState `FOR UPDATE`, re-reading each Opinion's state and revision
   and skipping any that changed.
4. Pure domain work: topic correction, grouping per partition, lineage
   mapping, labels, representatives, counterpoints.
5. Persist in one transaction holding DiscussionState `FOR UPDATE`. Recompute
   the signature of the committed eligible set. If it differs from S, leave
   `STALE` and re-dispatch. Otherwise insert the generation and its rows, flip
   `is_current`, retire unclaimed lineages, delete generations beyond
   `OPINIONS_GENERATIONS_RETAINED`, and set `CURRENT` with S.

Dispatch is coalesced with `countdown = OPINIONS_DISCUSSION_REFRESH_DELAY_SECONDS`.
A `CURRENT` state with an equal signature makes the task a no-op, so
duplicate tasks are harmless under `ACKS_LATE`. Beat entry
`opinions-discussion-reconcile` runs every 5 minutes and dispatches `STALE`
states idle for 2 minutes and `FAILED` states idle for 30 minutes, bounded
per run.

## Failure and retry (#94)

| Failure | Result |
| --- | --- |
| Provider missing, weights absent or provider error | `FAILED`, `refresh_error = provider_failed`, `attempts + 1`; previous generation remains current |
| Any other exception | `FAILED`, `refresh_error = refresh_failed`, `attempts + 1` |
| Signature changed before persisting | Stays `STALE`, re-dispatched |
| Worker lost mid-refresh | Nothing partial is visible; the sweep re-dispatches |

## Grouping (#91, #92)

Grouping is a pure, deterministic domain function (`opinions/domain/grouping.py`).
Its input is the Story's `(opinion_id, position, vector)` tuples, the previous
generation's lineages and members, and parameters. Inputs are ordered by
Opinion ID, and every tie has an explicit rule, so any input order gives the
same output.

1. **Topic correction.** Every Opinion of a Story shares its topic, which
   compresses raw similarities. Three corrections are evaluated on the
   synthetic corpus (#91):
   - `none`;
   - `story-direction`: subtract each vector's projection on the normalized
     mean of all of the Story's eligible vectors across positions, then
     renormalize;
   - `partition-centre`.

   Partition-mean centring makes centred vectors sum to zero, so in a small
   partition it pushes near-identical Opinions apart. Every candidate must
   pass the **small-group gate**: three near-paraphrases in a partition of
   three to five Opinions form one group.
2. **Clustering.** Within each partition, average-linkage agglomerative
   clustering on cosine distance with a calibrated `max_distance`. Only the
   `OPINIONS_PARTITION_MAX_OPINIONS` most recent eligible Opinions of a
   partition are grouped; older ones are unassigned and counted.
3. **Minimum size.** Groups smaller than `OPINIONS_PERSPECTIVE_MIN_MEMBERS` (3)
   dissolve; their Opinions are unassigned.
4. **Similarity.** Each member's cosine similarity to its group centroid,
   after correction, is recorded.

The algorithm, correction, threshold, minimum size and bound form
`clustering_key` (for example `opinion-group-v1;linkage=average;correction=…;max_distance=…;min_members=3;bound=1000`).
Calibration prefers precision to recall, so a split is preferred to a merge,
as in Story matcher v3. Figures are synthetic, never production accuracy.

## Generations and lineage (#88, #92, #94)

Lineage mapping considers candidate pairs (new group, previous Perspective of
the same position) with Jaccard ≥ `OPINIONS_PERSPECTIVE_LINEAGE_MIN_JACCARD`
(0.5). Pairs are assigned greedily by Jaccard descending, then previous
lineage ID ascending, then the new group's smallest Opinion ID. Unmatched
groups get a new lineage. Unclaimed previous lineages get `retired_at` and
answer `perspective_changed` from then on. A lineage ID is never reused.
Rebuilding from nothing (all derived rows deleted) reproduces the same groups
under new lineage IDs.

The current generation plus `OPINIONS_GENERATIONS_RETAINED` (2) superseded
generations are kept per Story; older ones are deleted with their rows in the
persist transaction.

## Labels and representatives (#95)

Labels are system key terms, not prose. Tokens are lowercase NFC letters and
digits, with an English stop list kept in the repository; unigrams and
bigrams are considered. Each Perspective's terms are scored by class-based
TF-IDF against all eligible Opinions of the Story across positions.

A term qualifies only if:
- it appears in **at least 2 member Opinions**;
- it has at least 3 letters;
- it isn't purely numeric.

The top 2–4 qualifying terms are kept, ties broken alphabetically. With fewer
than 2 qualifying terms the label is empty. `labeler_key = keyterms:ctfidf@1`,
behind a `PerspectiveLabeler` port.

Representatives are the top 3 members by similarity, ties by Opinion ID,
stored as `representative_rank` 1–3. Marks, replies and recency are never
inputs (ADR-0015).

## Counterpoints (#96)

| From | To (preference order) |
| --- | --- |
| SUPPORT | OPPOSE, then PARTIAL |
| OPPOSE | SUPPORT, then PARTIAL |
| PARTIAL | SUPPORT or OPPOSE |
| UNDECIDED | Neither gives nor receives counterpoints |

For each Perspective, the target is the allowed Perspective whose centroid is
most similar, using the chosen topic correction applied at Story level, at or
above `OPINIONS_COUNTERPOINT_MIN_SIMILARITY`. Ties go to the lower lineage ID.
A Perspective has at most one outgoing counterpoint and no forced pair when
nothing qualifies. The relation claims only "a view on the same point from
people who hold another position", never that it refutes or is correct
(ADR-0018).

## Database (#88)

Status: **implemented** (#88). Migration `opinions/0002_opinion_engine` is
reversible, additive and has no backfill; it uses no raw SQL. The Pulse index
ships separately with #87.

| Table | Integrity enforced in PostgreSQL |
| --- | --- |
| `opinions_opinionembedding` | Opinion FK (cascade); `opinion_revision > 0`; nonempty `model_key`; `dimension` 1–2000 and `vector_dims(vector) = dimension`; unique `(opinion, model_key)`. |
| `opinions_discussionstate` | Story one-to-one primary key (protected); valid `refresh_state`; `input_signature` empty or 64 lowercase hex; `refresh_error` ≤ 512; `attempts ≥ 0`. |
| `opinions_discussiongeneration` | Story FK (protected); 64-hex signature; nonempty `model_key`, `clustering_key`, `labeler_key`; partial unique `(story) WHERE is_current`. |
| `opinions_perspectivelineage` | Public bigint ID; Story FK (protected); valid `position`; nullable `retired_at`. |
| `opinions_perspective` | Generation FK (cascade); lineage FK (protected); valid `position`; `label_terms` JSON array of at most 4; `member_count ≥ 3`; unique `(generation, lineage)`. |
| `opinions_opinionperspective` | Perspective, generation and Opinion FKs (cascade); `opinion_revision > 0`; `similarity` −1…1; `representative_rank` null or 1–3; unique `(generation, opinion)`; partial unique `(perspective, representative_rank)`; indexes `(opinion)` and `(perspective, similarity DESC, opinion)`. |
| `opinions_perspectiverelation` | Generation, source and target FKs (cascade); `kind = COUNTERPOINT`; `similarity` −1…1; source ≠ target; unique `(source, kind)`; index `(target)`. |

The services enforce the rules PostgreSQL cannot express across rows:
- a Perspective's position equals its lineage's;
- a lineage's Story equals its generation's;
- a membership's generation equals its Perspective's.

`Perspective.member_count` records the size at build time for operator
explanation; it is never served.

Constraint names (all prefixed `opinions_`, each proven by a violating insert
in `tests/opinions/test_engine_schema.py`):

| Table | Constraints and indexes |
| --- | --- |
| `opinionembedding` | `embedding_revision_positive`, `embedding_model_key_nonempty`, `embedding_dimension_range`, `embedding_vector_matches_dimension`, `embedding_opinion_model_uniq` |
| `discussionstate` | `discussion_refresh_state_valid`, `discussion_signature_format`, `discussion_error_length`, `discussion_attempts_nonnegative` |
| `discussiongeneration` | `generation_signature_format`, `generation_model_key_nonempty`, `generation_clustering_key_nonempty`, `generation_labeler_key_nonempty`, `generation_one_current` |
| `perspectivelineage` | `lineage_position_valid` |
| `perspective` | `perspective_position_valid`, `perspective_label_terms_shape` (a `CASE` so `jsonb_array_length` never sees a non-array), `perspective_member_count_min`, `perspective_generation_lineage_uniq` |
| `opinionperspective` | `membership_revision_positive`, `membership_similarity_range`, `membership_rank_range`, `membership_generation_opinion_uniq`, `membership_perspective_rank_uniq`; indexes `opinions_member_opinion_idx`, `opinions_member_rank_idx` |
| `perspectiverelation` | `relation_kind_valid`, `relation_similarity_range`, `relation_distinct_ends`, `relation_source_kind_uniq`; index `opinions_relation_target_idx` |

Foreign keys have no index of their own. Each one either leads a listed
constraint or index, or is never searched. The exception is
`perspectiverelation.generation`: deleting a generation finds its relations
without an index. #94, which prunes generations, measures that cascade before
any index is added.

The three cross-row rules above are model guards (`clean()`, called from
`save()`) on `Perspective` and `OpinionPerspective`. Bulk writes bypass them,
so the services that write these rows (#92, #94) must keep them.

## Settings (#88)

Status: **implemented** (#88), as constants in `config/common.py`.

| Setting | Default | Meaning |
| --- | --- | --- |
| `OPINIONS_PULSE_MIN_PARTICIPANTS` | 10 | Percentages are shown from this many participants |
| `OPINIONS_PERSPECTIVE_MIN_MEMBERS` | 3 | Minimum eligible members of a visible Perspective |
| `OPINIONS_PERSPECTIVE_LINEAGE_MIN_JACCARD` | 0.5 | Overlap that keeps a lineage |
| `OPINIONS_PARTITION_MAX_OPINIONS` | 1000 | Most recent eligible Opinions grouped per partition |
| `OPINIONS_GENERATIONS_RETAINED` | 2 | Superseded generations kept per Story |
| `OPINIONS_DISCUSSION_REFRESH_DELAY_SECONDS` | 20 | Coalescing countdown for refresh dispatch |
| `OPINIONS_PULSE_MAX_PERSPECTIVES_PER_POSITION` | 5 | Perspectives listed per position in the Pulse |
| `OPINIONS_COUNTERPOINT_MIN_SIMILARITY` | `None` until #96 calibrates it | Minimum centroid similarity for a counterpoint; no counterpoint is linked while it is `None` |

Changing a grouping or labelling parameter changes `clustering_key` or
`labeler_key`. The signature then differs, and every discussion rebuilds
without a migration.

## API and DTOs (#87, #98)

All routes require authentication and return `private, no-store`. IDs are
decimal strings; timestamps are UTC ISO-8601; cursors are opaque and signed.
Public data is identical for every viewer; request-specific data lives under
`viewer`. Embedded Opinions use the Phase 4 Opinion DTO unchanged.

| Method and path | Query | Success | Exceptional outcomes |
| --- | --- | --- | --- |
| GET /api/stories/{story_id}/pulse | — | 200 Pulse | 404 `story_not_found`, 410 `story_unavailable` |
| GET /api/perspectives/{perspective_id} | — | 200 Perspective | 404 `perspective_not_found` (unknown lineage), 404 `perspective_changed` (retired, absent from the current generation, or under 3 eligible members), 410 `story_unavailable` |
| GET /api/perspectives/{perspective_id}/opinions | limit?, cursor? | 200 Opinion page | 400 `invalid_cursor`, 404 as above, 409 `generation_changed`, 410 |

The Phase 4 routes are unchanged. `GET /api/stories/{id}/opinions?position=X`
is the complete list behind "See all Opinions".

### Pulse DTO

| Field | Meaning |
| --- | --- |
| `story_id` | Decimal string |
| `participant_count` | Count of `ACTIVE` Positions |
| `percentages_shown` | `participant_count ≥ OPINIONS_PULSE_MIN_PARTICIPANTS` |
| `distribution[]` | Always four `{position, count, percent}` entries in SUPPORT, OPPOSE, PARTIAL, UNDECIDED order; `percent` is an integer or `null` |
| `perspectives.state` | `CURRENT`, or `UPDATING` while the discussion is `STALE`/`FAILED` or has eligible Opinions and no generation |
| `perspectives.generated_at` | Current generation time, or `null` |
| `perspectives.by_position[]` | Four `{position, items, more_count, unassigned_count}` entries in the same order |
| `viewer.position` | The viewer's own `ACTIVE` or `SUSPENDED` value, or `null` |
| `viewer.perspective_id` | The visible Perspective holding the viewer's eligible Opinion, or `null` |

A `PerspectiveSummary` has:
- `id` (the lineage ID);
- `position`;
- `label_terms` (0–4 strings);
- `label_kind` (`SYSTEM_KEY_TERMS`);
- `member_count` (live eligible count);
- `representative` (the top-ranked eligible representative, or `null`);
- `has_counterpoint`.

Items are ordered by live member count descending, then lineage ID: a size
order, never representation or recency. At most
`OPINIONS_PULSE_MAX_PERSPECTIVES_PER_POSITION` are listed, and `more_count`
counts the rest. `unassigned_count` counts the position's eligible Opinions in
no visible Perspective. When `more_count` is 0, listed member counts plus
`unassigned_count` equal the position's count.

### Perspective DTO

| Field | Meaning |
| --- | --- |
| `id`, `story_id`, `position`, `label_terms`, `label_kind`, `member_count` | As in the summary |
| `representatives` | Up to 3 eligible Opinion DTOs in stored rank order |
| `counterpoint` | A summary without `representative`, or `null` |
| `counterpoint_of` | Up to 3 summaries of Perspectives whose counterpoint is this one |
| `state`, `generated_at` | As in the Pulse |
| `viewer.is_member` | Whether the viewer's eligible Opinion is a member |

### Member pages

Eligible members only, ordered by `similarity` descending, then Opinion ID
(ordering identifier `perspective_similarity_desc_v1`). This is semantic
centrality, never a mark-based order. The cursor binds the lineage, the
generation ID, the page size and the last `(similarity, id)`. A cursor for a
superseded generation returns 409 `generation_changed`.

### Errors

| Status | Code | When |
| --- | --- | --- |
| 404 | `perspective_not_found` | The lineage never existed |
| 404 | `perspective_changed` | The lineage is retired, absent from the current generation, or below 3 eligible members |
| 409 | `generation_changed` | A member cursor belongs to a superseded generation |
| 410 | `story_unavailable` | The Story is archived |

Other errors follow the Phase 4 envelope (`not_authenticated`,
`invalid_cursor`, `story_not_found`, `server_error`).

## Query budgets (#87, #98)

The Pulse read is a constant number of statements, independent of
participants, Perspectives and members. The Perspective read is constant for
1 vs 5 related Perspectives, and member pages are constant for 1 vs 50
members. The measured counts and their ceilings (measured + 2) are recorded
here when the issues land.

| Read | Measured | Ceiling | Statements |
| --- | --- | --- | --- |
| Pulse (#87), 1 or 1,000 participants | 7 | 9 | authentication, `BEGIN`, `SET TRANSACTION`, Story availability, grouped count, viewer Position, `COMMIT` | Counts come from indexed joins; nothing is cached.
A counter table needs a measured budget breach and a new ADR, as in Phase 4.

## Logging and privacy

Logger `pulso.opinions.engine`. Allowed fields: `operation`, `outcome`,
`duration_ms`, bounded counts, `model_key`, `clustering_key`, `attempt`,
`trigger`. Forbidden: user, Story, Opinion, Perspective or lineage IDs,
bodies, label terms, display names.

The Pulse read logs one record per request: `operation=pulse_read`,
`outcome` (`ok`, `story_not_found`, `story_unavailable`, or another error
code such as `not_authenticated`) and `duration_ms`.

Further guarantees:
- **Labels never single out one person:** a label term must appear in at
  least 2 member Opinions, so it never surfaces one person's distinctive
  wording.
- **Removed content disappears at read time.** A refresh is dispatched to
  rebuild labels.
- **The viewer block is private:** it exposes only the viewer's own Position
  and membership.
- **Nothing leaves the deployment:** embeddings are computed locally.
- **Brigading is out of scope (ADR-0007).** Coordinated participation is not
  detected; the participant count is always visible.

## Evaluation (#91)

A repository-owned synthetic English corpus covers:
- paraphrase groups of 3–8;
- one small group of exactly 3 in a partition of 3–5;
- singletons;
- same-vocabulary hard negatives within one position;
- multi-argument Opinions;
- near-duplicates;
- off-topic Opinions;
- labelled counterpoint pairs.

The corpus lives in
[`backend/tests/opinions/corpus/`](../../backend/tests/opinions/corpus/README.md):
4 fictional Stories and 180 Opinions in 38 labelled argument groups, 30
singletons and 7 counterpoint groups. `load_corpus` builds it through the
Phase 4 `publish_opinion` service, so every Opinion is `PUBLISHED` with an
`ACTIVE` Position. `tests/opinions/opinion_metrics.py` defines pairwise
precision and recall within partitions, singleton retention, small-group
recovery, minority retention (groups of 3–4) and counterpoint precision, with
unit tests on hand-built partitions. Figures are synthetic.

Recorded vectors of the pinned model are replayed offline, as for the Story
corpus (`python -m tests.opinions.recorded_embeddings` regenerates them;
`--check` verifies them bit-for-bit against local weights). CI gates cover:
- pairwise precision and recall;
- singleton retention;
- small-group recovery;
- minority retention;
- label sanity;
- counterpoint precision;
- determinism;
- rebuild equality;
- lineage stability under insertion.

## Operator runbook (#97)

Every command is read-only or dry-run by default:

| Command | Purpose |
| --- | --- |
| `opinion_discussion --story ID` | Explain a Story's discussion |
| `opinion_discussion_refresh --story ID / --stale / --failed [--apply] [--sync]` | Refresh one Story or a set of Stories |
| `opinion_discussion_reprocess --story ID [--apply]` | Delete embeddings for the configured model and mark `STALE` |

`opinion_integrity` gains checks for:
- derived rows of `DELETED` Opinions;
- multiple current generations;
- position mismatches;
- invalid relations;
- signature drift (informational).

Content appears only with `--show-content`.

## Mobile (#89, #93, #99)

Status: **API boundary implemented** (#89): strict decoders, typed read
errors, account-prefixed `pulse`/`perspective`/`perspectiveMembers` keys, Pulse
invalidation after own writes, and a member-page reset on
`generation_changed` (see `mobile/README.md`, "Opinion Engine API boundary").
The screens are implemented: the Pulse (#93) and Perspective details with
counterpoint navigation (#99).

The Story detail keeps facts first. Its Discussion entrance opens
`/stories/{storyId}/pulse`; Perspectives open `/perspectives/{perspectiveId}`.
The UX contract is in the
[Phase 5 interaction boundary](../ux/README.md#phase-5-interaction-boundary).
Queries are account-prefixed and cleared on session change. Own publish, edit
and delete invalidate the Story's Pulse. There is no background polling.

## Handoff

| Consumer | Guarantee |
| --- | --- |
| Recommendation (Phase 6) | Only "user participated in Story" through an Opinion-owned read interface. Never the position value or Perspective membership (ADR-0008). |
| Pulse Evolution (Phase 7) | The live Pulse read can back `PulseSnapshot` without a schema change here; `PositionEvent` is complete. |
| Recurring arguments (later) | Generations and memberships can host a second level keyed by Perspective. |
| Generated labels (later) | A new `PerspectiveLabeler` and a new `labeler_key`; rows and DTOs stay. |

## Issue map

| Issue | Implements |
| --- | --- |
| #85 | This document, contracts, ADR-0016 to ADR-0018, UX boundary |
| #86 | Ownership: the `semantic` package |
| #87 | Pulse; Pulse DTO distribution and viewer position |
| #88 | Database; Settings |
| #89 | Mobile API boundary |
| #90 | Lock order; Write-path hooks; Erasure of derived data |
| #91 | Evaluation corpus |
| #92 | Grouping; lineage mapping |
| #93 | Pulse screen |
| #94 | Discussion state; Refresh task; Failure and retry |
| #95 | Labels and representatives |
| #96 | Counterpoints |
| #97 | Operator runbook; integrity |
| #98 | API and DTOs (Perspectives); query budgets |
| #99 | Perspective and counterpoint screens |
| #100 | Acceptance |
