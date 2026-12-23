# Opinion Core (Phase 4)

Status: implemented; see the [Phase 4 acceptance record](../acceptance/phase-4-opinion-core.md) for verification and device limitations. This phase adds
participant-authored discussion. It does not publish the Pulse distribution,
Perspective groupings, ranking, sharing, profile pages or recommendation.

## Ownership and public authorship

| Module | Responsibility |
| --- | --- |
| Accounts (#55, #64) | Owns identity, nullable non-unique display name and coordinated account deletion. |
| News (#56) | Owns story lifecycle and grants a transactional participation check. |
| Opinions (#56, #58–#61, #63–#64) | Owns positions, opinion/reply lifecycle, representation, reports and moderation. |
| Reading | Remains unchanged: no position or opinion data in factual DTOs. |
| Mobile (#57, #62, #65–#68) | Maintains account-scoped viewer cache and explicit discussion actions. |

An active position requires a published Opinion (D-1 = A). Authors choose a
public display name (D-2 = A), not necessarily unique. Never expose login
identifiers or account IDs in discussion DTOs. Public author data is a display
name; `null` is permitted after operator reset and is rendered as “Pulso
member”. Before an initial publish or reply, prompt for a name if absent.
The authenticated user's private `/me` retains `username` and adds
`display_name`. Issue #55 implements this Accounts contract via private GET
and PATCH endpoints; the discussion APIs use only the public display name.

## Lifecycle and database rules

- A Position is unique per user and Story. Its value is SUPPORT, OPPOSE,
  PARTIAL or UNDECIDED. Its state is ACTIVE, SUSPENDED or WITHDRAWN.
- An Opinion holds the position it was written under, content, author,
  creation/update times, revision and client request ID. A partial unique
  constraint permits at most one PUBLISHED or REMOVED Opinion per author and
  Story. A client request ID is unique per author in the Opinion table.
- Creating or republishing sets the current Position ACTIVE. Editing changes
  argument and position together, increments revision, and does not change
  creation order. Append a private PositionEvent only for real lifecycle/value
  changes. Author deletion purges body and position, withdraws the active
  Position and is terminal. An Opinion can be republished via a new row.
- Replies are flat, oldest first, editable/deletable by their authors, with
  their own retry IDs and revisions. Only PUBLISHED replies appear in lists.
  Replies never record a position. A DELETED Opinion appears in discussion
  lists only as a tombstone anchoring published replies. Removed content never
  discloses its text; retained published replies remain readable.
- Representation is unique per viewer and Opinion, scoped to the revision
  represented. An edit makes old marks stale without deleting them; the count
  is the number of mark rows, and the viewer sees an outdated flag. Viewers renew a stale mark by removing and adding it again; a repeated PUT is a no-op. Viewers cannot mark their own
  Opinion. Marks are neither votes nor a ranking signal.
- Indexes: discussion by Story and creation/ID, optional position filter;
  replies by Opinion and creation/ID; reports by state and creation; use
  uniqueness for replay and viewer-state lookups. Prefer constraints for
  allowed states, legal lengths and logical erasure over application-only rules.

### Database and index plan (#56 implemented)

The reversible, additive `opinions/0001_initial` migration depends on the
swappable user and News' `0012_story_feed_order_index`; it does not backfill
or modify Accounts, News or Reading rows. Reversing it drops the Opinions
tables and their data, so do that only before release.

| Table | Integrity enforced in PostgreSQL |
| --- | --- |
| `opinions_position` | Unique account/Story; valid value and state. Account cascades; Story is protected. |
| `opinions_positionevent` | Valid event kind and nullable old/new values; cascades with its Position. |
| `opinions_opinion` | Valid state, nullable valid position, positive revision and unique author/request. A live row requires author, position and a 1–500 character body. A deleted row has no position or body and releases its partial unique author/Story slot. Story is protected; account deletion can null only erased authorship. |
| `opinions_reply` | Same content, author, revision and request guarantees, without a position or author/Story slot. Parent Opinion is protected. |
| `opinions_representation` | Unique Opinion/account and positive represented revision; cascades with either parent. |
| `opinions_contentreport` | Exactly one protected Opinion or Reply target, unique reporter/target, positive target revision, closed-set reason/state/resolution, resolution only if resolved, and snapshot at most 500 characters and empty once resolved. Reporter can be nulled. |
| `opinions_moderationaction` | Exactly one Opinion, Reply or account target; valid action, bounded note and nonblank actor label. Content targets are protected, target-account deletion cascades and actor deletion nulls only the actor relation. |

Discussion reads have an index on `(story, created_at DESC, id DESC)`, a
published-only filter index on `(story, position, created_at DESC, id DESC)`,
and a published-only reply index on `(opinion, created_at, id)`. The report
queue has `(state, created_at)`. Beyond primary and unique keys, the schema
does not add standalone FK indexes or indexes for future features.

News exposes `lock_story_for_participation` and `story_participation_state` in
`news.application.story_read`; both require a caller-owned transaction. The
write path acquires PostgreSQL `FOR SHARE` on the Story before checking active
status and membership. The read path obtains status and membership in one
query and does not lock. Neither path exposes HTTP. The coupling between a
published Opinion and an active Position is enforced by the participation service
(#58), not by these tables.

### Cross-entity effects

| Action | Position | Opinion/reply | Representation |
| --- | --- | --- | --- |
| Publish Opinion | ACTIVE, append DECLARED | PUBLISHED revision 1 | None |
| Edit Opinion | ACTIVE, append CHANGED only if value changed | Increment revision | Old marks become stale |
| Remove Opinion | SUSPENDED, append SUSPENDED | REMOVED, text hidden | Hidden; retain marks for audit/restore |
| Restore Opinion | ACTIVE, append REINSTATED | PUBLISHED | Retained marks reappear |
| Delete Opinion | WITHDRAWN, append WITHDRAWN | DELETED, clear body and position | No public count |
| Remove/delete Reply | No change | Hide or erase reply | No change |
| Delete account | Erase positions, history and own marks | Erase authored content; preserve others' replies | Own marks removed |

### Lock order and concurrency

Use a short transaction. Acquire Story FOR SHARE before participation changes
that require an available Story. Acquire Position FOR UPDATE before Opinion,
then Reply, then leaf state (mark, report, audit). Phase 5 (#90) inserts
DiscussionState `FOR UPDATE` between Reply and leaf state. Hooked writes lock
the Opinion `FOR NO KEY UPDATE` (see
[Opinion Engine — Lock order](opinion-engine.md#lock-order-90)). Do not query public identity
from a login field. Creation of account-owned Opinion Core records takes an Account
FOR KEY SHARE before any Story/participation locks. Account deletion takes
FOR UPDATE on the Account before locking its Positions, Opinions and Replies.
Use module-owned operations rather than deleting rows behind their owner’s
back. A concurrent initial position insert resolves the uniqueness race in a savepoint before acquiring the existing row. Use
`expected_revision` for edits; transport retries reuse the same request ID.
A retry for the same operation returns the authoritative current state rather
than creating a second row. Same key with a different target or a conflicting
first-revision payload is a conflict.

### Availability and visibility

| State | Public discussion | Private viewer |
| --- | --- | --- |
| PUBLISHED Opinion | Body, position, display name, reply and active-mark counts | Own controls and mark state |
| REMOVED Opinion | Tombstone only where needed for published replies; no body/position/author | Owner can see original body and moderation reason in private participation and can withdraw |
| DELETED Opinion | Tombstone only where needed for published replies; no body/position/author | No active Opinion |
| PUBLISHED Reply | Body, display name, revision and timestamps | Own edit/delete controls |
| REMOVED or DELETED Reply | Excluded from lists | No public body |
| Archived Story | Discussion operations return 410 | Own participation remains readable and deletable |

## Text rules

Normalize display names with NFC, reject controls (C0, DEL, C1), bidi overrides
U+202A–U+202E, isolates U+2066–U+2069 and lone surrogates, trim and collapse
whitespace, require 2–40 code points and at least one Unicode letter or digit.
Reject casefolded `pulso`, `pulso team`, `moderator`, `moderation`, `admin`,
`administrator`, `deleted`, `deleted account` and `removed`. ZWJ and LRM are
allowed. Reject line breaks before collapsing whitespace.

For Opinion and Reply bodies, normalize CRLF/CR to LF, NFC and trim. Accept
1–500 code points and at most 20 LF characters. Keep the same rejected control
and bidi ranges, allowing LF as the line separator. Reject lone surrogates
even when provided as a JSON escape. Length counts characters, not JS UTF-16
units. Regression cases: decomposed accents compose; emoji ZWJ sequences count
by code point; CRLF becomes one newline; whitespace-only fails; 501 code
points and 21 line breaks fail.

## API and DTOs

All routes require auth and return `private, no-store`. IDs are decimal strings
in response DTOs and strict positive decimal path segments within bigint.
Dates are UTC ISO-8601, cursors are opaque and filter scoped. Writes accept
bounded JSON only; reject unknown fields, NaN and Infinity. Empty-body
DELETE and mark writes are exceptions. Entries sort by creation timestamp and
ID, never by representation. Public data is identical for every viewer;
request-specific actions, eligibility and representation state live under
`viewer`. See the [contract examples](../contracts/opinion-core/README.md).

| Method and path | Body / query | Success | Exceptional outcomes |
| --- | --- | --- | --- |
| GET /api/auth/me | — | 200 account | — |
| PATCH /api/auth/me | display_name | 200 account, same value idempotent | 429 after 10/hour |
| GET /api/stories/{story_id}/opinions | position?, limit?, cursor? | 200 Opinion page, newest first | 400 invalid cursor, 404 unknown Story, 410 archived |
| POST /api/stories/{story_id}/opinions | client_request_id, position, body | 201 Opinion; 200 replay | 403 participation forbidden, 404 unknown Story, 409 display_name_required, opinion_exists or replay conflict, 410 archived |
| GET /api/stories/{story_id}/participation | — | 200 private participation | 404 unknown Story; archived returns story_available=false |
| GET /api/opinions/{id} | — | 200 Opinion or permitted tombstone | 404 unavailable Opinion, 410 archived Story |
| PATCH /api/opinions/{id} | position, body, expected_revision | 200 Opinion | 403 non-owner, 404 absent, 409 stale revision or closed Opinion, 410 archived |
| DELETE /api/opinions/{id} | empty | 204, repeat safe for owner | 403 non-owner, 404 absent; owner deletion allowed when archived |
| GET /api/opinions/{id}/replies | limit?, cursor? | 200 Reply page, oldest first | 400 invalid cursor, 404 absent, 410 archived |
| POST /api/opinions/{id}/replies | client_request_id, body | 201 Reply; 200 replay | 404 absent, 409 display_name_required, opinion_not_open or replay conflict, 410 archived |
| PATCH /api/replies/{id} | body, expected_revision | 200 Reply | 403 non-owner, 404 absent, 409 stale revision or closed Reply, 410 archived |
| DELETE /api/replies/{id} | empty | 204, repeat safe for owner | 403 non-owner, 404 absent |
| PUT /api/opinions/{id}/represents-me | `{}` | 200 current mark / count | 404 absent, 409 closed or own Opinion, 410 archived |
| DELETE /api/opinions/{id}/represents-me | empty | 200 cleared mark / count | 404 absent; allowed for archived Stories |
| PUT /api/opinions/{id}/report; PUT /api/replies/{id}/report | reason | 200 acknowledgement with the reporter’s stored reason, one report per viewer/target | 404 absent, 409 own_content or content_not_open, 410 archived, 429 after 30/hour |

Common errors: 400 `validation_error` with per-field errors, 401
`not_authenticated`, 403 `forbidden`, 404 resource-specific `*_not_found`,
410 `story_unavailable`, 413 `request_too_large`, 429 `rate_limited` with
Retry-After, and generic 500 `server_error`. Cursor failures use
`invalid_cursor`; reused IDs with conflicting input use
`idempotency_conflict`; stale revisions use `revision_conflict`; non-open
targets use target-specific codes (e.g. `opinion_not_open`). Check expected
revision against the stored value, not a client timestamp.

### Participation DTO and limits

Private participation returns `story_id`, `story_available`, `can_publish`,
`blocked_reason` (null, story_unavailable, display_name_required,
opinion_exists, opinion_removed), `position` (null unless ACTIVE/SUSPENDED)
and the viewer's live or most recent `opinion`. For a removed Opinion only
its author receives the stored body and `moderation {reason, removed_at}`
from the latest removal. A byte cap of 16 KiB applies to JSON writes before
decoding; profile writes are limited to 10/hour, reports to 30/hour and
representation writes to 300/hour per account.

### Participation endpoints (#58 implemented)

The publish, edit, delete, single-Opinion read and private participation
routes listed above use PostgreSQL transactions. A first publish creates
one active Position and one `DECLARED` event. Repeating its request ID reads
the current Opinion without a new event; competing edits serialize on the
Position and reject stale revisions. An owner can still delete an Opinion
when its Story is archived. Deletion purges its content, removes its marks
and resolves open reports for the Opinion without touching replies.

The public single-Opinion projection only returns a tombstone when published
replies need it. The author's participation read is the only response that
includes the stored removed text and its latest moderation reason. The shared
projection always returns a display name rather than a login or account ID.

The authenticated single-Opinion GET measures five SQL statements and the
author's active-participation GET measures six in the integration test
(including the account lookup and savepoint statements). Counts and viewer
flags use subqueries, so the number of replies or marks does not grow the
number of SQL statements. Opinion writes use one advisory per-process rate
scope at 30/hour; reads do not consume that budget.

### Discussion lists (#59 implemented)

Opinion and reply pages are built inside short, module-owned PostgreSQL
`REPEATABLE READ, READ ONLY` transactions. A signed keyset cursor binds the
scope, Story or Opinion ID, filter, page size, and first-page upper watermark.
Opinions sort by creation and ID descending; replies sort by creation and ID
ascending. A new page does not reorder the discussion by viewer activity.

The shared view contains the same rows and counts for all readers. Author
display names come from a join; login fields are not serialized. The server
batches counts and the authenticated viewer's marks/reports. A removed or
deleted Opinion appears only as a tombstone if it has published replies, and
position-filtered pages exclude tombstones. Published replies can be read
under a tombstoned parent. A stale mark is still a mark for the public count,
per ADR-0015; its age is exposed only to its owner.

Measured on PostgreSQL in the integration suite (including JWT account lookup
and transaction statements): **10 statements** for 1 or 50 Opinions, and **9**
for 1 or 50 Replies on a first page. The ceilings are 12 and 11, respectively.
The count is unchanged when an Opinion grows from 0 to 1,000 published replies
and marks. Empty pages avoid decoration queries.

On the analyzed 1,000-Opinion test dataset, PostgreSQL selected the existing
`opinions_story_time_idx` for the unfiltered list and
`opinions_story_pos_time_idx` for the position filter. Plans for selective
grouped counts used index-only scans on `opinions_reply_published_idx` and
`opinions_representation_opinion_user_uniq` after vacuuming the fixture.
These are measured plans, not guarantees for all production distributions.
If an Opinion exceeds 10,000 marks or load testing shows that the list p95
exceeds its budget, evaluate a counter table with reconciliation in a new ADR.

### Reply writes (#60 implemented)

A signed-in account with a public display name can post a plain-text Reply to
a published Opinion. Replies are one level deep: a Reply points to an
Opinion, not another Reply. The Opinion's own author can also reply, as can
readers who have not taken a Position. Reply writes never change Positions,
Perspective inputs or Pulse counts, and they do not notify the Opinion author.

Creation takes Story then Opinion shared locks and deduplicates by the
author's request UUID. Editing takes the same shared locks then locks the
Reply and compares revisions, except that identical normalized text is a
no-op. A published Reply remains editable under a tombstoned Opinion but
not on an archived Story. Deleting it remains possible on archived Stories:
the Reply keeps its identity, clears its text and resolves open reports with
their snapshots removed. Only published Replies contribute to counts. Reply DTOs include the request
UUID in `viewer.client_request_id` only for their author. This lets the mobile
client distinguish a lost send response from another reply with identical
wording without exposing any account identifiers or keys to other viewers.
The write throttle is 60 requests/hour per account across these routes.

### Represents me writes (#61 implemented)

A mark records the revision of another account's published Opinion. It is
not a vote and does not affect Positions, counts of Pulse participants, or
ordering. Only the person who marked an Opinion can see their own viewer state;
the count exposes no identities.

PUT requires an empty JSON object. A repeat preserves the original revision
and creation time; after a material edit, remove and add the mark again to
represent the new revision. A PUT checks Story and Opinion under shared locks
and recovers only the existing Opinion/account unique constraint. DELETE
removes only the current viewer's mark, even when the Story is archived or the
Opinion was removed. The response count is calculated inside the same
transaction. Both writes share an advisory rate limit of 300 per account/hour.

## Reporting, moderation and erasure

An authenticated viewer may report a published Opinion or Reply, except their
own. Reasons: SPAM, HARASSMENT, HATE, VIOLENCE, SEXUAL_CONTENT,
PRIVATE_INFORMATION, OTHER. Report identity and reason are private. Save a
snapshot of the reported revision only while the report is open. Resolve
reports on action, dismissal or deletion and clear their snapshots. Repeated
submissions must not reopen resolved reports. Operator commands default to
dry run, identify the operator, and write append-only ModerationAction rows
on removal/restoration/dismissal/name reset. Restoration never restores
author-deleted material. See #63 and #64.

### Account deletion (#64 implemented)

`account_delete --user USERNAME` previews affected counts without writes.
`--apply` uses the Accounts service to lock the account, ask Opinion Core
to apply its normal terminal erasure transitions to published and removed
content, and delete the account through the declared foreign-key policies.
The single transaction is bounded by the participation and dependent rows
of one account; operators should process accounts one at a time.

Only Opinions with another author's published reply remain visible as
tombstones. The user's positions, events, marks, bookmarks and impressions
are removed. Open reports on erased content resolve as `CONTENT_DELETED`
and lose their snapshots. Reports filed by the account retain no reporter
reference. Display-name reset audits targeting the account cascade; audits
where it acted retain the recorded actor label. Raw ORM deletion is not
supported and fails the live-author constraint for authored content.

Resetting a display name is not account deletion. Store no content in audit notes by default; limit operator
access and test cross-account visibility at HTTP boundaries.

### Minimum moderation (#63 implemented)

Only the reporting account receives its acknowledgement and sees its own
reported flag. Retaining a report does not affect participation. A repeat
while OPEN can change its reason but keeps the original revision and
text snapshot; a resolved report is never reopened, and its snapshot is
cleared. An Opinion removal suspends only its author's Position; restoring
reinstates the same value and retains marks. Reply moderation does not affect
positions. Moderation actions are append-only records with a staff actor,
and commands preview by default. Operator text inspection is explicit and
never included in ordinary logs.

## Mobile data and cache

Issue #57 implements the native-fetch API boundary, strict discussion
decoders and account-prefixed TanStack Query keys. Both query and mutation
state are cleared on a session change; drafts are not stored in that cache.
Writes run in resource-scoped mutations without automatic retries or an
offline queue. An explicit retry of the same ambiguous creation reuses its
request ID. Render facts before the
discussion, marker text as “Represents me” rather than “vote”, and explicit
closed/empty/error/signed-out states. Do not display hypothetical Pulse
percentages or inferred groups in Phase 4. The server resolves ownership and
eligibility; hiding controls on mobile is not authorization.

## Quality and rollout

Unit-test text, transitions, timestamps and DTO decoding. Assert database
constraints, ownership and conflict behavior under retries/concurrent edits.
Use bounded pages and batched viewer-state queries; compare small and max
page query counts. Run two-account HTTP/device acceptance, including offline
write recovery, moderation, deletion, archived stories and access separation.
Run a physical device and document any platform exceptions (#68).

Threat review: account isolation on each lookup; no username enumeration or
private-state bleed; bounded input, request throttling and report dedup against
flooding; normalize text and strip spoofing controls; revision checks and
unique replay keys against races; operator permissions, audit and reversible
removal against operator error. Logs may contain operation, outcome, duration
and bounded counts. Never log bodies, display names, user/Story/Opinion/report
IDs, reporter-linked reasons or tokens. Profiles and public participation
statistics remain future work.

| Issue | Implementation boundary |
| --- | --- |
| #55 | Public authorship, text rules and private profile endpoint |
| #56 | Module ownership, constraints and Story participation interface |
| #57 | Mobile API, fixtures, cache and client pre-validation |
| #58 | Opinion publication, positions and revisions |
| #59 | Shared discussion reads and private viewer decoration |
| #60 | Flat replies |
| #61 | Revision-scoped representation |
| #62 | Discussion list and filters |
| #63 | Moderation and reports |
| #64 | Coordinated account erasure |
| #65 | Composer and author lifecycle UI |
| #66 | Opinion thread and replies UI |
| #67 | Representation and report UI |
| #68 | Cross-layer and native acceptance |
