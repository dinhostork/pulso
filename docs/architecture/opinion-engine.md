# Opinion Engine (Phase 5)

Status: **implemented** (#85–#100; see the
[acceptance record](../acceptance/phase-5-opinion-engine.md)). Each section
names the issue that implemented it. This document is the single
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

Status: **implemented** (#87, Perspectives in #98):
`GET /api/stories/{story_id}/pulse`, `opinions/application/pulse.py`, rounding
in `opinions/domain/pulse.py`. The Perspectives of the response come from
`opinions/application/perspective_read.py`, read in the same transaction.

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

Status: **implemented** (#90 marks, #94 refreshes).

```mermaid
stateDiagram-v2
    [*] --> STALE: first hooked write
    STALE --> CURRENT: generation persisted with an unchanged signature
    STALE --> STALE: signature changed during the refresh
    STALE --> FAILED: provider or refresh failure
    FAILED --> CURRENT: a later refresh succeeds
    FAILED --> STALE: hooked write
    CURRENT --> STALE: hooked write
    CURRENT --> CURRENT: rebuilt with new generation keys
```

`DiscussionState` holds one row per Story: `refresh_state`, `input_signature`,
`refresh_error` (`provider_failed` or `refresh_failed`), `attempts`,
`refreshed_at` and `updated_at`. `attempts` counts consecutive failures and
returns to 0 on success. Readers of a `STALE` or `FAILED` Story get the
last current generation labelled `UPDATING`. A Story with eligible Opinions
but no generation yet is also `UPDATING`, with empty lists.

## Lock order (#90)

Status: **implemented** (#90).

Account `FOR KEY SHARE` → Story `FOR SHARE` → Position `FOR UPDATE` →
Opinion → Reply → **DiscussionState `FOR UPDATE`** → derived rows
(embeddings, generations, lineages, memberships, relations) → leaf rows
(marks, reports, audit).

The DiscussionState row is the mutex for every derived write of its Story.
The worker never locks Account, Position, Opinion or Reply rows. Account
erasure touches Stories in ascending ID order.

Write paths that go on to take DiscussionState lock the Opinion
`FOR NO KEY UPDATE`, not `FOR UPDATE`: author edit and delete, moderation
remove and restore, and account erasure. A refresh holding DiscussionState
inserts embeddings and memberships whose foreign-key checks take
`FOR KEY SHARE` on the Opinion. `FOR UPDATE` conflicts with that lock, so a
writer holding the Opinion and waiting for DiscussionState would deadlock
with the refresh. `FOR NO KEY UPDATE` still excludes every other writer of the
Opinion. `test_discussion_concurrency.py` reproduces the deadlock if the mode
is reverted.

## Write-path hooks (#90)

Status: **implemented** (#90) in `opinions/application/discussion_state.py`
(`mark_discussion_stale`, `purge_derived`), called from `participation.py`,
`moderation.py` and `erasure.py`.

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

The dispatch is one `transaction.on_commit` callback per Story per
transaction. A second mark finds the Story's callback already registered and
adds none. Django drops the callbacks of a rolled-back savepoint, so a mark
undone that way does not suppress a later one. The callback queues
`opinions.refresh_discussion(story_id)` with
`countdown = OPINIONS_DISCUSSION_REFRESH_DELAY_SECONDS`. A broker failure is
caught and logged as `outcome=dispatch_failed`, and the committed write stands.
The row stays `STALE` for the sweep (#94). The dispatch is gated by
`OPINIONS_DISCUSSION_REFRESH_ENABLED` (environment, default `false`, fixed
`false` in test settings), as `NEWS_STORY_PROCESSING_ENABLED` gates Story
dispatch. The mark itself always happens.

The upsert is an `INSERT … ON CONFLICT (story_id) DO UPDATE` and requires a
caller-owned transaction.

**Hook cost:** one upsert per hooked write. A purge adds two `DELETE`s. An
erasure adds one upsert and two `DELETE`s per affected Story. No Phase 4
write path had an asserted query budget, so no budget changed. The Phase 4
read budgets are unaffected.

## Erasure of derived data (#90)

Status: **implemented** (#90); evidence in `test_derived_purge.py` and
`test_discussion_concurrency.py`.

No derived row outlives erased text. Author deletion and account erasure
delete the Opinion's `OpinionEmbedding` and `OpinionPerspective` rows in the
transaction that purges its body. Embeddings are never recreated for an
Opinion that is no longer `PUBLISHED` or `REMOVED` with the same revision
(refresh step 3). `opinion_integrity` (#97) verifies both properties.

## Refresh task (#94)

Status: **implemented** (#94) in `opinions/application/discussion_refresh.py`
and `discussion_reconcile.py`, with Celery adapters in `opinions/tasks.py`.

`opinions.refresh_discussion(story_id)`:

1. Skip unless the Story is available for participation (`ACTIVE`, with
   members). A Story with no state row gets a `STALE` one.
2. Snapshot in `REPEATABLE READ READ ONLY`: eligible Opinions
   `(id, revision, position, body)`, their embeddings for the configured
   `model_key`, and the current generation's memberships for lineage. Compute
   signature S. Stop with `noop` if the state is `CURRENT` and the current
   generation has signature S. A `CURRENT` state built with other keys is
   rebuilt.
3. Embed missing or outdated revisions in batches of at most 32, outside any
   transaction. Persist each batch in a short transaction holding
   DiscussionState `FOR UPDATE`, re-reading each Opinion's state and revision
   and skipping any that changed. The input is the stored body, unchanged.
4. Pure domain work on the vectors as stored: topic correction, grouping per
   partition, lineage mapping, labels, representatives, counterpoints. A
   previous Perspective whose every membership was purged can match nothing;
   it is left out of the mapping and its lineage retires.
5. Persist in one transaction holding DiscussionState `FOR UPDATE`. Recompute
   the signature of the committed eligible set. If another run already covers
   that set, stop with `noop`. If it differs from S, the current generation is
   no longer the one read in step 2, or an eligible Opinion's vector is gone
   (a reprocess, #97), leave `STALE` and re-dispatch.
   Otherwise insert the generation and its rows, flip `is_current`, retire
   unclaimed lineages, delete generations beyond
   `OPINIONS_GENERATIONS_RETAINED`, clear the labels of the superseded ones
   kept, and set `CURRENT` with S.

The generation is compared as well as the signature because removing and then
restoring an Opinion returns to an earlier signature. A slow refresh could
otherwise replace a newer generation using lineages it read before it existed.

Dispatch is coalesced with `countdown = OPINIONS_DISCUSSION_REFRESH_DELAY_SECONDS`.
A `CURRENT` state with an equal signature makes the task a no-op, so
duplicate tasks are harmless under `ACKS_LATE`. The task has its own time
limits (180 s soft, 210 s hard), because the first refresh of a large
discussion embeds every Opinion; stored batches survive a timeout.

### Reconciliation sweep

Beat entry `opinions-discussion-reconcile` (task
`opinions.reconcile_discussions`) runs every 5 minutes while
`OPINIONS_DISCUSSION_REFRESH_ENABLED` is on. For `ACTIVE` Stories it
dispatches at most `OPINIONS_DISCUSSION_RECONCILE_BATCH` refreshes per run, in
this order:

1. `STALE` states idle for 2 minutes and `FAILED` states idle for 30 minutes,
   longest idle first;
2. Stories with a `PUBLISHED` Opinion and no state row, discussed before the
   write hooks (#90) existed;
3. `CURRENT` states whose generation was built with another `model_key`,
   `clustering_key` or `labeler_key`. This is what rebuilds every discussion
   after a parameter changes.

The sweep writes nothing. Its tasks expire after one interval, so they do not
pile up while no worker is consuming.

### Cost

A refresh of 1,000 Opinions in one partition with 384-dimensional vectors
already stored took under 2 s locally; the test ceiling is 10 s.

Pruning one generation took 17 ms with 5,000 Stories of 4 generations and
200,000 relations (synthetic rows, local PostgreSQL). About 9 ms of it is the
sequential scan for `perspectiverelation.generation`, the only cascade without
an index. No index is added now; measure again if relations reach the millions.

## Failure and retry (#94)

Status: **implemented** (#94). Celery never retries a refresh; the sweep does.

| Failure | Result |
| --- | --- |
| Provider missing, weights absent or provider error | `FAILED`, `refresh_error = provider_failed`, `attempts + 1`; previous generation remains current |
| Any other exception | `FAILED`, `refresh_error = refresh_failed`, `attempts + 1` |
| Signature changed before persisting | Stays `STALE`, re-dispatched |
| Failure after the input changed or another run covered it | Not recorded: the newer write or run decides the state |
| Worker lost mid-refresh | Nothing partial is visible; the sweep re-dispatches |

## Grouping (#91, #92)

Status: **implemented** (#92) as a pure, deterministic domain function,
`opinions.domain.grouping.group_opinions`, with no Django, database or logging.
Persistence and tasks are #94.

Its input is one Story's eligible Opinions as `OpinionVector(opinion_id,
position, vector, recency)`, the previous generation's
`PreviousPerspective(lineage_id, position, member_ids)` and
`GroupingParameters`. `recency` orders Opinions for the partition bound (the
caller passes `created_at`). Inputs are sorted by Opinion ID, and every tie has
an explicit rule, so any input order gives the same output (property-tested
with shuffled inputs).

1. **Topic correction.** Every Opinion of a Story shares its topic, which
   compresses raw similarities. Vectors are first scaled to unit length. Three
   corrections are implemented and evaluated on the synthetic corpus (#91):
   - `none`;
   - `story-direction`: subtract each vector's projection on the normalized
     mean of all of the Story's eligible vectors across positions, then
     renormalize;
   - `partition-centre`: subtract the mean of the partition's clustered
     vectors, then renormalize.

   A vector left with no direction (for example the only Opinion of a
   partition under `partition-centre`) is at cosine distance 1 from every
   other and never groups. Every candidate must pass the **small-group
   gate**: three near-paraphrases in a partition of three to five Opinions
   form one group.
2. **Clustering.** Within each partition, average-linkage agglomerative
   clustering on cosine distance; merges stop at `max_distance`. It runs as a
   nearest-neighbour chain over the full distance matrix, O(n²) in time and
   memory. A cluster is named by its smallest Opinion ID. Among equally near
   neighbours the chain prefers its previous element, then the smallest
   cluster. Average linkage is reducible, so a reciprocal nearest pair farther
   than `max_distance` can never merge within it, and both ends are closed.
   Only the `OPINIONS_PARTITION_MAX_OPINIONS` most recent eligible Opinions of a
   partition are clustered, by `(recency, opinion_id)` descending; older ones
   are unassigned and counted as `beyond_bound`.
3. **Minimum size.** Groups smaller than `OPINIONS_PERSPECTIVE_MIN_MEMBERS` (3)
   dissolve; their Opinions are unassigned.
4. **Similarity.** Each member's cosine similarity to its group centroid,
   after correction, in float64. It is never rounded in the domain; the
   writer rounds when it persists.

The output lists groups per position in `PositionValue` order, then by
smallest Opinion ID, members by Opinion ID; the lineage each group keeps
(`None` for a new one); the previous lineages to retire; and per position the
grouped, unassigned and `beyond_bound` counts. Invalid input raises a typed
`GroupingError`: `InvalidVectorError` (empty, zero or non-finite),
`DimensionMismatchError`, `DuplicateOpinionError`, `InvalidLineageError` (a
repeated or empty lineage, or an Opinion in two lineages) and
`InvalidParametersError`.

The algorithm, correction, threshold, minimum size and bound form
`clustering_key`, today
`opinion-group-v1;linkage=average;correction=none;max_distance=0.24;min_members=3;bound=1000`.
The lineage minimum is not part of it, because it never changes which groups
form. The distance matrix uses NumPy (a new backend dependency, #92): a
1,000-Opinion partition of 384-dimensional vectors took 3.7 s in plain Python
(`math.sumprod`) and 0.09 s with NumPy; the test ceiling is 2 s.

### Quality history

Calibration prefers precision to recall, so a split is preferred to a merge,
as in Story matcher v3: the chosen value is the largest `max_distance` with no
false merge (precision 1.000) that passes the small-group gate.
`uv run --locked python -m tests.opinions.grouping_calibration` reproduces
every figure below from the recorded vectors of
`fastembed:BAAI/bge-small-en-v1.5@52398278842e`, with no database or network.
**All figures are synthetic** (4 Stories, 180 Opinions, 38 labelled groups, 241
expected pairs) and are not a statement about production accuracy.

| Correction | Largest value with precision 1.000 and the gate | Precision | Recall | Singleton retention | Small-group recovery | Minority retention | Farthest same-group pair | Nearest hard negative | Nearest other-group pair |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `none` (chosen) | 0.2450 (interval 0.2354–0.2470) | 1.000 | 0.166 | 1.000 | 1.000 | 0.214 | 0.563 | 0.271 | 0.224 |
| `story-direction` | 0.5900 | 1.000 | 0.075 | 1.000 | 1.000 | 0.143 | 1.136 | 0.610 | 0.571 |
| `partition-centre` | none: the gate fails wherever precision is 1.000 (small-group recovery at most 0.667, recall at most 0.228) | | | | | | 1.737 | 0.893 | 0.744 |

Distances are cosine distances after each correction, so they are comparable
within a row, not across rows. The hard-negative margin (nearest hard negative
minus farthest same-group pair) is negative for every correction: −0.292,
−0.526 and −0.844. No single threshold separates paraphrases from
same-vocabulary arguments on this corpus, which is why precision comes first.

**Chosen defaults** (`OPINIONS_GROUPING_CORRECTION = "none"`,
`OPINIONS_GROUPING_MAX_DISTANCE = 0.24`). Every value from 0.2354 (the last true
merge that adds recall) to 0.2470 (the first false merge) scores the same; 0.24
is the two-decimal value in that interval, 0.0047 above the one and 0.0071
below the other. `story-direction` also keeps precision at 1.000 but recovers
less than half the pairs; `partition-centre` confirms the suspicion in the
milestone plan and fails the small-group gate.

CI gates (`tests/opinions/test_grouping_quality.py`) at the defaults:

| Gate | Measured | Floor |
| --- | --- | --- |
| Pairwise precision | 1.000 | 1.000 |
| Pairwise recall | 0.166 | 0.15 |
| Singleton retention | 1.000 | 1.000 |
| Small-group recovery (each small group is exactly one group) | 1.000 | 1.000 |
| Minority retention (groups of 3–4) | 0.214 | 0.20 |
| Cross-partition pairs | 0 | 0 |

The same file checks that rebuilding from nothing reproduces the groups, and
that adding any one corpus Opinion to its Story keeps every lineage.

Known limitations: recall is low. At the defaults only 40 of 241 expected
pairs group, and 22 of 28 minority groups stay unassigned, so most Opinions
remain reachable only through the Phase 4 list. Paraphrases that change most
of their wording sit farther apart than some different arguments sharing a
word. Raising recall needs a better signal (a larger model, or the recurring
arguments of a later phase), not a looser threshold.

## Generations and lineage (#88, #92, #94)

Status: **implemented**: lineage mapping (#92) in `group_opinions`, writing
lineages and retirements (#94) in the refresh. The mapping considers candidate pairs (new group, previous Perspective of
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

Status: **implemented** (#95) as pure functions in
`opinions/domain/labels.py` and `opinions/domain/representatives.py`, called
by the refresh between grouping and the persist transaction.

Labels are system key terms, not prose. Tokens are lowercase NFC letters and
digits, with an English stop list kept in the repository. Unigrams and bigrams
are considered; a bigram joins two neighbouring words and never crosses
punctuation, a line break or a stop word. A hyphen joins a compound
("car-free" gives `car free`), and an apostrophe suffix is dropped
("council's" gives `council`).

A term qualifies only if:
- it appears in **at least 2 member Opinions**;
- it has at least 3 letters, so it is never purely numeric;
- it has at most 40 characters.

Qualifying terms are ranked by class-based TF-IDF, with each Perspective as a
class: `members using the term × ln(1 + A / Opinions of the Story using it)`,
where `A` is the number of terms in all eligible Opinions of the Story, across
positions, divided by its Perspectives. An Opinion counts a term once, so
repeating a word does not push it into a label. Ties are alphabetical.

Terms that repeat another one are then dropped. A word gives way to a bigram
that holds it and is shared by as many members, so `wind farm` replaces `wind`
and `farm`. Of any other pair where one term contains the other, the better
ranked one stays. The top 4 of what remains are the label; with fewer than 2
the label is empty.

The labeler is behind the `PerspectiveLabeler` port, with
`labeler_key = keyterms:ctfidf@1`. The key covers the rules and the stop list:
a change to either needs a new version, which rebuilds every discussion.

Representatives are the top 3 members by similarity as stored, ties by Opinion
ID, saved as `representative_rank` 1–3. Marks, replies and recency are never
inputs (ADR-0015).

**Erased text.** A label changes at the refresh that follows an erasure, not
in the erasing transaction. Until then it may show a word the erased Opinion
shared with at least one other member. Superseded generations lose their
labels in the persist transaction, so no older label keeps such a word.

**Limitations.** Tokenization and the stop list are English only (D-7). There
is no stemming: `car` and `cars` are different terms, so a group whose members
use different words can get an empty label.

Labels of the 11 Perspectives the engine forms on the synthetic corpus
(`test_labels_quality.py` requires an expected term in each):

| Corpus group | Label |
| --- | --- |
| `fares-sup-traffic` | cars, cut, number, streets |
| `fares-opp-budget` | council, fare, cost |
| `fares-par-targeted` | students, people, free, fares |
| `fares-und-figures` | figures, full, cost, decide |
| `school-sup-teachers` | teachers, day |
| `school-opp-learning` | behind, cutting, fall, struggling pupils |
| `wind-sup-climate` | wind farm, power, fossil fuel, replace fossil |
| `wind-sup-bills` | bills, energy, power |
| `wind-und-report` | environmental report, mind, read |
| `oldtown-par-hours` | evenings, weekends, car free, cars |
| `oldtown-und-rarely` | view, old town |

Of the 38 groups labelled by hand, 33 get a label. The other 5 share fewer
than two terms.

## Counterpoints (#96)

Status: **implemented** (#96) as a pure function in
`opinions/domain/counterpoints.py`, called by the refresh outside every lock.

| From | To (preference order) |
| --- | --- |
| SUPPORT | OPPOSE, then PARTIAL |
| OPPOSE | SUPPORT, then PARTIAL |
| PARTIAL | SUPPORT or OPPOSE |
| UNDECIDED | Neither gives nor receives counterpoints |

A Perspective's **best target** is the allowed Perspective whose centroid is
most similar, after the topic correction used for grouping, at or above
`OPINIONS_COUNTERPOINT_MIN_SIMILARITY` (0.84). PARTIAL is considered only when
nothing under the opposite position reaches that minimum. Ties go to the lower
lineage ID, and new lineages come after kept ones.

Two Perspectives are linked only by **mutual choice**: each is the other's best
target. Links therefore come in pairs, one `PerspectiveRelation` in each
direction, with at most one outgoing per Perspective. When nothing qualifies
there is no counterpoint and no forced pair. The relation claims only "a view
on the same point from people who hold another position", never that it refutes
or is correct (ADR-0018).

The rule and its minimum are part of the stored `clustering_key`
(`…;counterpoint=mutual-centroid@1;min_similarity=0.84`), so changing either
rebuilds every discussion. `similarity` is stored for operator explanation and
never served.

### Counterpoint calibration

`uv run --locked python -m tests.opinions.counterpoint_calibration` reproduces
these figures offline. **All are synthetic**, from few examples: the 38 groups
labelled by hand have 101 pairs that may be linked, 19 of them on the same
point, and 20 groups with at least one true counterpoint. Recall is over those
20.

| Rule | Minimum | Links | Correct | Precision | Recall |
| --- | --- | --- | --- | --- | --- |
| One-sided (each takes its best target) | 0.8646 | 5 | 5 | 1.000 | 0.250 |
| One-sided | 0.8643 | 6 | 5 | 0.833 | 0.250 |
| One-sided | 0.84 | 9 | 7 | 0.778 | 0.350 |
| **Mutual (chosen)** | **0.84** | **6** | **6** | **1.000** | **0.300** |
| Mutual | 0.8604 | 6 | 4 | 0.667 | 0.200 |
| Mutual | 0.8154 | 8 | 6 | 0.750 | 0.300 |

Similarity alone barely separates the two cases: the third most similar true
pair scores 0.8646 and the closest false pair 0.8643. Mutual choice gives the
same six links for any minimum above 0.8154 and up to 0.8517. The minimum must
also exceed 0.8313, the closest false pair among the groups the engine forms;
0.84 is a two-decimal value between 0.8313 and 0.8517. The `story-direction`
correction reaches precision 1.000 with 4 links at most.

CI gates (`tests/opinions/test_counterpoints_quality.py`), on the labelled
groups: precision 1.000 (floor 1.000) and recall 0.300 (floor 0.25).

**Limitations.**
- The six links are three pairs, and the minimum was chosen on the corpus it is
  measured on.
- Precision does not rise steadily with the minimum. A higher one can remove a
  Perspective's opposite target and leave it with a wrong PARTIAL one, as at
  0.8604.
- **The 11 Perspectives the engine forms on the corpus get no counterpoint.**
  Their only true pair scores 0.8000, below the false one at 0.8313. Readers
  should expect most Perspectives to have none.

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
without an index. #94 measured that cascade (see [Cost](#cost)) and added none.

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
| `OPINIONS_GROUPING_CORRECTION` | `"none"` | Topic correction before clustering (#92, calibrated) |
| `OPINIONS_GROUPING_MAX_DISTANCE` | 0.24 | Largest average-linkage cosine distance merged (#92, calibrated) |
| `OPINIONS_GENERATIONS_RETAINED` | 2 | Superseded generations kept per Story |
| `OPINIONS_DISCUSSION_REFRESH_DELAY_SECONDS` | 20 | Coalescing countdown for refresh dispatch |
| `OPINIONS_PULSE_MAX_PERSPECTIVES_PER_POSITION` | 5 | Perspectives listed per position in the Pulse |
| `OPINIONS_COUNTERPOINT_MIN_SIMILARITY` | 0.84 | Minimum centroid similarity for a counterpoint, which also needs mutual choice (#96, calibrated) |
| `OPINIONS_DISCUSSION_REFRESH_ENABLED` (#90, #94) | `false` | Environment option in `config/settings.py`; fixed `false` in test settings. Gates only the after-commit refresh dispatch and the sweep's Beat entry |
| `OPINIONS_EMBEDDING_PROVIDER` (#94) | `"local"` | A `semantic.providers` name; `deterministic` in test settings |
| `OPINIONS_EMBEDDING_MAX_BATCH` (#94) | 32 | Texts per provider call, and vectors per write transaction |
| `OPINIONS_DISCUSSION_RECONCILE_INTERVAL_SECONDS` (#94) | 300 | Sweep interval and expiry of its tasks |
| `OPINIONS_DISCUSSION_RECONCILE_STALE_SECONDS` (#94) | 120 | Idle time before a `STALE` state is swept |
| `OPINIONS_DISCUSSION_RECONCILE_FAILED_SECONDS` (#94) | 1800 | Idle time before a `FAILED` state is swept |
| `OPINIONS_DISCUSSION_RECONCILE_BATCH` (#94) | 200 | Refreshes dispatched per sweep |

Changing a grouping, counterpoint or labelling parameter changes `clustering_key` or
`labeler_key`. The signature then differs, and the sweep rebuilds every
discussion without a migration.

## API and DTOs (#87, #98)

Status: **implemented** in `opinions/application/pulse.py`,
`opinions/application/perspective_read.py` and `opinions/engine_views.py`.
Tests rebuild the discussion of the
[contract examples](../contracts/opinion-engine/README.md) and compare the
whole responses with them, for both viewers.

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

### Read-time eligibility

Every count, list and link is computed per request from **eligible
memberships**, inside one short `REPEATABLE READ, READ ONLY` transaction.
Nothing is cached. A removal, deletion or edit therefore shows at once, before
any refresh:

- the member leaves `member_count`, representatives and member pages;
- its Opinion counts in `unassigned_count` if it is still published;
- a Perspective left with fewer than `OPINIONS_PERSPECTIVE_MIN_MEMBERS`
  eligible members is not **visible**: it leaves the Pulse, answers
  `perspective_changed`, and is nobody's counterpoint;
- representatives that are no longer eligible are left out, not replaced. The
  next refresh ranks again, so until then there can be fewer than 3, or none.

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
| `viewer.perspective_id` | The visible Perspective holding the viewer's eligible Opinion, listed or not, or `null` |

A `PerspectiveSummary` has:
- `id` (the lineage ID);
- `position`;
- `label_terms` (0–4 strings);
- `label_kind` (`SYSTEM_KEY_TERMS`);
- `member_count` (live eligible count);
- `representative` (the top-ranked eligible representative, or `null`);
- `has_counterpoint`: whether its counterpoint is visible.

Items are ordered by live member count descending, then lineage ID: a size
order, never representation or recency. At most
`OPINIONS_PULSE_MAX_PERSPECTIVES_PER_POSITION` are listed, and `more_count`
counts the rest. `unassigned_count` counts the position's eligible Opinions in
no visible Perspective, so members of an unlisted Perspective are not in it. When `more_count` is 0, listed member counts plus
`unassigned_count` equal the position's count.

### Perspective DTO

| Field | Meaning |
| --- | --- |
| `id`, `story_id`, `position`, `label_terms`, `label_kind`, `member_count` | As in the summary |
| `representatives` | Up to 3 eligible Opinion DTOs in stored rank order |
| `counterpoint` | A summary without `representative`, or `null` when there is none or it is not visible |
| `counterpoint_of` | Up to 3 summaries of **other** Perspectives whose counterpoint is this one, largest first. The one in `counterpoint` is left out, so it is always empty under the mutual rule of #96; it stays for a later rule |
| `state`, `generated_at` | As in the Pulse |
| `viewer.is_member` | Whether the viewer's eligible Opinion is a member |

### Member pages

Eligible members only, ordered by `similarity` descending, then Opinion ID
(ordering identifier `perspective_similarity_desc_v1`). This is semantic
centrality, never a mark-based order. The cursor binds the lineage, the
generation ID, the page size and the last `(similarity, id)`. A cursor for a
superseded generation returns 409 `generation_changed`; a malformed, expired
or mismatched one returns 400 `invalid_cursor`.

### Errors

| Status | Code | When |
| --- | --- | --- |
| 404 | `perspective_not_found` | The lineage never existed |
| 404 | `perspective_changed` | The lineage is retired, absent from the current generation, or below 3 eligible members |
| 409 | `generation_changed` | A member cursor belongs to a superseded generation |
| 410 | `story_unavailable` | The Story is archived; this outranks `perspective_changed` |

Other errors follow the Phase 4 envelope (`not_authenticated`,
`invalid_cursor`, `story_not_found`, `server_error`).

## Query budgets (#87, #98)

The Pulse read is a constant number of statements, independent of
participants, Perspectives and members. The Perspective read is constant for
1 vs 5 related Perspectives, and member pages are constant for 1 vs 50
members. The counts below are asserted by tests, with a ceiling of measured + 2.

| Read | Measured | Ceiling | Statements |
| --- | --- | --- | --- |
| Pulse without a generation, 1 or 1,000 participants | 10 | 12 | authentication, `BEGIN`, `SET TRANSACTION`, Story availability, grouped Positions, viewer Position, refresh state, current generation, eligible Opinions, `COMMIT` |
| Pulse with 1 or 5 Perspectives per position | 18 | 20 | the same, plus visible Perspectives, counterpoints, representatives, their reply and mark counts, the viewer's marks and reports, viewer membership |
| Perspective, 1 or 4 related | 16 | 18 | authentication, `BEGIN`, `SET TRANSACTION`, lineage, Story availability, refresh state, current generation, visible Perspectives, counterpoints, representatives and their four decorations, viewer membership, `COMMIT` |
| Member page of 1 or 50 | 13 | 15 | authentication, `BEGIN`, `SET TRANSACTION`, lineage, Story availability, current generation, the visible Perspective, members and their four decorations, `COMMIT` |

In a prototype with 20,000 Opinions in one Story and 4,000 grouped (the most a
generation can hold at the defaults), each new query took 0.5 to 5 ms on local
PostgreSQL. The slowest is the live member count over the whole generation.

Counts come from indexed joins; nothing is cached.
A counter table needs a measured budget breach and a new ADR, as in Phase 4.

## Logging and privacy

Logger `pulso.opinions.engine`. Allowed fields: `operation`, `outcome`,
`duration_ms`, bounded counts, `model_key`, `clustering_key`, `attempt`,
`trigger`. Forbidden: user, Story, Opinion, Perspective or lineage IDs,
bodies, label terms, display names.

Each read logs one record per request: `operation` (`pulse_read`,
`perspective_read` or `perspective_members_read`), `outcome` (`ok` or the error
code, such as `story_unavailable`, `perspective_changed` or
`generation_changed`) and `duration_ms`.

Write-path hooks (#90) log after commit:
- `operation=discussion_mark`, with `outcome=marked` and `count=1`, or with
  `outcome=purged` and `count` set to the number of derived rows deleted;
- `operation=discussion_dispatch` with `outcome=dispatch_failed` and
  `exception_class` when the broker refuses the refresh.

The refresh and its sweep (#94) log one record per run:
- `operation=discussion_refresh`, with `outcome` one of `current`, `noop`,
  `superseded`, `skipped`, `provider_failed` or `refresh_failed`;
  `duration_ms`; `trigger` (`write`, `superseded`, `sweep` or `operator`); `attempt`; the
  counts `eligible_count`, `embedded_count`, `group_count`,
  `unassigned_count`, `unlabelled_count` (Perspectives with an empty label)
  and `relation_count`; `model_key` and `clustering_key`. Failures add
  `exception_class` and `error_kind`, never the exception text;
- `operation=discussion_reconcile`, with `dispatched` and `limit`.

Operator commands (#97) log one record per run, with `outcome` and `count`:
- `discussion_explain`: `ok`; `count` is the number of Perspectives;
- `discussion_operator_refresh`: `dry_run`, `dispatched`, `dispatch_failed` or
  `ran`; `count` is the number of discussions;
- `discussion_reprocess`: `dry_run` or `reprocessed`; `count` is the number of
  embeddings;
- `discussion_integrity`: `ok` or `failed`; `count` is the sum of the errors.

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

Status: **implemented** (#97). The commands parse arguments and print; the
rules live in `opinions/application/discussion_inspection.py`,
`discussion_operations.py`, `discussion_reconcile.py` and `integrity.py`.

Every command is read-only or dry-run by default:

| Command | Purpose |
| --- | --- |
| `opinion_discussion --story ID [--show-content [--members N]]` | Explain a Story's discussion |
| `opinion_discussion_refresh --story ID / --stale / --failed [--limit N] [--sync] [--apply --actor USERNAME]` | Refresh one Story or a set of Stories |
| `opinion_discussion_reprocess --story ID [--apply --actor USERNAME]` | Delete embeddings for the configured model and mark `STALE` |
| `opinion_integrity` | Audit participation and derived rows; exits non-zero on errors |

- **Explaining** reads recorded rows in one `READ ONLY` snapshot and never
  groups. Counts are live, as in the Pulse: `unassigned` means in no visible
  Perspective. `matches_opinions` compares the generation's signature with the
  Opinions eligible now; `configured_keys` compares its keys with the settings.
  The lineages retired by the last generation are exact, because a refresh
  stamps both with the same instant.
- **`--stale`** selects what the sweep would, without its idle delays: `STALE`
  states, discussions never marked, and `CURRENT` ones built with other keys.
  `--failed` selects `FAILED` states. Archived Stories are never selected.
- **`--apply`** queues a refresh even while
  `OPINIONS_DISCUSSION_REFRESH_ENABLED` is off, since the setting gates only
  automatic dispatch. `--sync` refreshes in the command's own process and
  exits non-zero if any refresh fails. `attempts` returns to 0 when a refresh
  succeeds; another failure keeps counting.
- **Reprocessing during a refresh** is safe. The signature does not change, so
  the refresh also checks, under the state lock, that every eligible Opinion
  still has its vector. If not, it ends as `superseded`.
- **`--actor`** must name an active staff account, as in the moderation
  commands. It is printed, not stored: these commands change derived rows only,
  `ModerationAction` has no Story target, and engine logs never identify an
  account.

`opinion_integrity` errors for derived rows:

| Count | Meaning |
| --- | --- |
| `membership_of_deleted_opinion` | A membership outlived its `DELETED` Opinion |
| `embedding_of_erased_opinion` | An embedding outlived a `DELETED` Opinion or an erased author |
| `story_with_several_current_generations` | More than one current generation |
| `perspective_position_mismatch` | A Perspective's position differs from its lineage's |
| `relation_between_invalid_positions` | A relation within one position, or involving `UNDECIDED` |

`current_with_signature_drift` is informational. It uses the keys recorded on
the generation, so a changed setting is not drift, and a write committed during
the audit may be counted.

Content (label terms, member Opinion IDs and bodies) appears only with
`--show-content`, on stdout, and never with an author.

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
| Recommendation (Phase 6) | Only "user participated in Story", through `opinions.application.ranking_signals` (#132). Never the position value or Perspective membership (ADR-0008). |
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
