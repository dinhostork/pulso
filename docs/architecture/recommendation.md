# Recommendation (Phase 6)

Status: **implemented**, with its [acceptance
record](../acceptance/phase-6-recommendation.md). #125 defined the contracts,
#127 the module and its schema, #128 the intake of reading events, #131 the
reader's controls, #138 the stored profiles, #139 the ranking model, #140 the
For you endpoint, and #141 the operator commands. Each section names the issue
that implements it. This document is the single source of truth for Phase 6
behaviour. Decisions are recorded in
[ADR-0019](../adr/0019-recommendation-signals-and-privacy.md),
[ADR-0020](../adr/0020-ranking-composition.md) and
[ADR-0021](../adr/0021-ranking-model-and-training-data.md), under the limits of
[ADR-0008](../adr/0008-recommend-stories-not-truth.md). Wire examples live in
[`docs/contracts/recommendation`](../contracts/recommendation/README.md).

Phase 6 adds a second order to the Feed. **For you** chooses and orders Stories
from signals the reader gave. **Latest** is the existing Feed, unchanged and one
tap away. A Story reads the same in both.

## Approved product decisions

| Decision | Rule |
| --- | --- |
| D-1 Signals | Chosen areas, saves, discussions joined, "Not interested" and bounded reading events. On by default, only after the notice was seen. |
| D-2 Default and controls | For you is the default mode; Latest is always available. Pausing keeps data until it expires; reset deletes it. |
| D-3 Profile | Stored on the server, derived, checked at every read. |
| D-4 First use | Eight curated areas, all optional. |
| D-5 Ranking | A trained linear model, with a deterministic rule as baseline and fallback. The target is demonstrated interest. Recency is not part of the model's score (decided with #139). |
| D-6 Mix | Up to 12 affinity, 4 recent and 4 exploration cards in each block of 20; recent ones fill what affinity leaves (#160). |
| D-7 Contract | A new endpoint, with the order frozen in the cursor. |
| D-8 Evaluation | A synthetic corpus with personas, and Deskdrop. |

The phase supports English only, like the current embedding model. Portuguese
is a separate later phase.

## Ownership

| Module | Phase 6 responsibility |
| --- | --- |
| `recommendation` (new, #127) | Preferences, chosen areas, dismissals, profiles, ranking, the For you endpoint and the endpoint that receives reading events. |
| Reading | `ReadingEvent` rows, their validation and their retention; the `FOR_YOU_FEED` surface of `FeedImpression`; read interfaces for saves, reading evidence and exposure. |
| News | Read interfaces for candidates, vectors and cards. Knows nothing about readers. |
| Opinions | One read interface: Stories whose discussion an account joined, with the first declaration time. |
| Accounts | Coordinates erasure and previews the row counts that Recommendation reports. |
| Mobile | Modes, notice, controls, and measuring reading time in ranges. |

```mermaid
flowchart LR
    App["App"] -->|/api/feed/for-you, controls, events| Rec["recommendation"]
    App -->|/api/feed| Reading["reading"]
    Rec -->|candidates, vectors, cards| News["news"]
    Rec -->|saves, evidence, exposure, event intake| Reading
    Rec -->|joined Story IDs| Opinions["opinions"]
    Reading --> News
    Opinions --> News
    Accounts["accounts"] -->|deletion preview| Rec
```

`news`, `reading`, `opinions` and `semantic` never import `recommendation`, and
`accounts` imports only its deletion counts. `recommendation` imports
`reading.application.reading_events` for the events,
`news.application.story_read` for the shared snapshot and to know whether a
Story exists, and `reading.application.feed` with `reading.serializers` for a page
of cards (#140). Reading composes those cards for both modes, so a Story cannot
read differently in one of them. The interfaces
that ranking reads are listed under [Signals](#signals-132).
`backend/tests/test_import_boundaries.py` enforces both directions (#127). The
event endpoint lives in `recommendation` because the preference that allows
collection lives there. Reading owns the rows it stores.

## Glossary

| Term | Meaning |
| --- | --- |
| Signal | A fact about the reader that ranking may use. The full list is below. |
| Strong signal | A saved Story or a discussion joined. |
| Reading evidence | The strongest reading event of one Story: a read over 30 seconds or a source open counts more than an open. A short read is never negative. |
| Chosen area | One of the eight areas, selected by the reader. |
| Nearest area | An internal estimate of a Story's area, used for diversity and exploration. Never sent or shown. |
| Profile | The stored, derived list of a reader's areas and Story signals. |
| Exposure | A qualified impression on `FOR_YOU_FEED` (ADR-0012 meaning). |
| Frozen order | Up to 200 Story IDs with reasons, fixed when the first page is served. |
| Current notice | The notice text whose version the server requires. |

## Signals (#132)

| Signal | Owner and source | Bound |
| --- | --- | --- |
| Chosen areas | Recommendation, `InterestSelection` | 0 to 8 |
| Saved Story | Reading, `Bookmark.created_at` | Last 90 days |
| Discussion joined | Opinions, `ACTIVE` Position, `declared_at` | Last 90 days |
| Reading evidence | Reading, `ReadingEvent` | Last 30 days |
| "Not interested" | Recommendation, `StoryDismissal` | 90 days |
| Repeated exposure | Reading, `FOR_YOU_FEED` impressions by feed session | Last 30 days |

All bounds are also limited by `signals_since`, the time of the last reset.
Every interface takes one account ID; there is no read across accounts.

**Never used:** the value of a position, Opinion text, replies, Represents me,
Perspectives, the Pulse, popularity, and `HOME_FEED` impressions. The Opinions
interface returns no value, body, revision or `changed_at`, so editing a
position cannot refresh the signal.

**Implemented** (#132):

| Interface | Returns |
| --- | --- |
| `news.application.ranking_reads.ranking_candidates` | The most recent feed-eligible Stories in Latest order: creation time, effective publication time, Source IDs, and the vector of the configured `model_key` or `None` |
| `news.application.ranking_reads.story_vectors` | The vectors of `ACTIVE` Stories for one `model_key` |
| `reading.application.ranking_signals.saved_stories` | Saved Stories and when |
| `reading.application.ranking_signals.reading_evidence` | For each Story: opened, longest read, a source opened, latest time |
| `reading.application.ranking_signals.for_you_exposures` | For each Story: in how many For you sessions its card was exposed |
| `opinions.application.ranking_signals.participated_story_ids` | Stories with an `ACTIVE` Position and when it was declared |
| `saved_stories_digest`, `reading_evidence_digest`, `participation_digest` in the same modules (#138) | One opaque digest that changes when the signal does, or `None` without any |

- A test pins the exact parameters and fields, so more data needs a decision.
- Latest and the candidates share one eligibility query and cannot differ.
- The private interfaces require `user_id` and `since`, and all but the digests
  a `limit`. The caller
  passes the later of the window above and `signals_since`. `since` compares
  when a thing happened, not when it was reported.
- Withdrawing a position and declaring again is a new declaration and has a new
  time; editing it is not.
- The effective publication time is the latest one, never in the future, or the
  creation time when unknown.

## Notice, pause and reset (#128, #131)

**Implemented.**

| State of the account | For you | Reading events | Stored data |
| --- | --- | --- | --- |
| Current notice not seen | 409 `notice_required` | 409 `notice_required` | Existing bookmarks and discussions are not used |
| Active | Served | Accepted | Used |
| Paused | 409 `personalization_paused` | 409 `personalization_paused` | Not used. Reading events expire after 30 days, the profile is deleted after 30 days of pause, and areas and dismissals keep their own limits |

- No preference row means active with the notice not yet seen.
- `personalization_paused` wins when both errors apply: a paused account needs
  the notice only when it resumes.
- Acknowledging any version other than the current one is a `validation_error`.
  A new version makes `notice_seen` false again.
- Resuming uses whatever has not expired.
- Reset runs in one transaction. It deletes areas, dismissals, the profile, all
  reading events and all `FOR_YOU_FEED` impressions, and sets `signals_since` to
  now. It keeps bookmarks, Opinions, the paused state and the notice record.
  Reading deletes its own rows through an interface that Recommendation calls.
- The impression endpoint does not take the preference lock. A For you
  impression from before the reset that arrives late does not count, because
  its `occurred_at` is older than `signals_since`, and it expires after 30 days.
  The app clears its queue on reset to avoid sending one.
- `HOME_FEED` impressions existed before this phase. They continue on Latest,
  also while paused, for 30 days, and never influence ranking. The notice says
  so.

Pause, resume, reset and event intake take the lock on the preference row
first. An event in flight therefore cannot be stored after a pause or reset
commits. Controls create the row when it is missing. Event intake does not: an
account without a row never saw the notice, so its batch is refused and nothing
is written.

### Reader controls (#131)

- `PATCH` changes state, areas and notice in one transaction, or nothing. An
  empty body, an unknown field, and an unknown or repeated area are a
  `validation_error`.
- Repeating a write keeps its first time: pausing again keeps `paused_at`, the
  same notice version keeps `notice_seen_at`, and the same Story keeps
  `dismissed_at`. Repeating a reset only moves `signals_since`.
- A dismissal counts for 90 days. Dismissing a Story again after that starts
  the 90 days again, even when the expired row was not deleted yet.
- Controls work before the notice was seen and while paused. They are explicit
  choices, not collection.
- An account may send 60 control writes a minute. Reads are not limited.

## Reading events (#128, #137)

The server side is **implemented** (#128). The app sends nothing before #137.

| Field | Rule |
| --- | --- |
| `event_id`, `reading_session_id` | UUIDs created by the app |
| `kind` | `STORY_OPENED`, `STORY_READ`, `SOURCE_OPENED` |
| `story_id` | Decimal string |
| `duration_bucket` | Only for `STORY_READ`: `UNDER_10S`, `FROM_10_TO_30S`, `FROM_30_TO_120S`, `OVER_120S`; otherwise null |
| `article_id` | Only for `SOURCE_OPENED`; otherwise null |
| `policy_version`, `occurred_at` | As in `FeedImpression` |

Limits are those of impressions: 32 KiB, 1 to 20 events, at most 24 hours old
and 5 minutes ahead, 60 batches a minute for each account. All fields are
required and unknown ones are rejected, so a batch with seconds, a URL or a user
ID fails as a whole. Accepted batches return one result for each event, in
order: `accepted`, `duplicate`, or `rejected` with `event_conflict`,
`story_not_found` or `article_not_found`. An invalid batch is a 400 whatever the
preference says; a valid one is then checked against the preference.

An Article only has to exist. It may have moved to another Story between the
reader opening it and the delivery, so its membership is not checked.

A reading session has at most one open, one read and one source open for each
Article. The app converts time to a range on the device and counts only while
the Story or its sources are focused and the app is active. Reports are client
claims: they can be forged or lost.

The app side is **implemented** (#137). The app stops the
clock after 60 seconds without a touch, so people who listen, or read long
without touching the screen, are counted short. The rules of the app are in
[`mobile/README.md`](../../mobile/README.md#reading-events).

## Interest areas (#133)

`WORLD_POLITICS`, `WAR_CONFLICT`, `CRIME_JUSTICE`, `BUSINESS_ECONOMY`,
`TECHNOLOGY`, `SCIENCE_ENVIRONMENT`, `HEALTH` and `CULTURE_SPORT`, always in this
order. An area is wrong often enough that it is never stored on a Story or
shown as its label.

**Implemented** (#133), not used by any endpoint yet:

- `recommendation/data/area_phrases.json` holds five neutral phrases for each
  area. None names a party, politician, country, publisher or stance.
- `recommendation/data/area_vectors.json` holds one vector for each area and
  `model_key`: the mean direction of its phrases. `areas_key` covers the phrases
  and the model, and a test fails when the two files do not match.
- `area_similarities` is pure. It subtracts the mean candidate from both sides,
  as in step 3 of [Ranking](#ranking-135-139).
- A model without matching vectors makes areas contribute nothing. One warning
  for each process says so, and ranking still works.
- Vectors are read once for each process. No request embeds a text.

| Area | Reference phrases |
| --- | --- |
| `WORLD_POLITICS` | World politics and international relations; National elections, voters and the formation of a new government; Parliament debates and votes on a new law; Diplomats negotiate a treaty between governments; A government minister resigns after a dispute over policy |
| `WAR_CONFLICT` | War and armed conflict; Soldiers fight along the front line of a war; An air strike or missile attack hits a city; A ceasefire is agreed between armed groups; Civilians flee the fighting and become refugees |
| `CRIME_JUSTICE` | Crime, police and the courts; Police arrest a suspect after an investigation; A jury reaches a verdict in a criminal trial; A judge sentences a person to prison; Theft, fraud or murder case under investigation |
| `BUSINESS_ECONOMY` | Business, markets and the economy; The central bank changes interest rates as inflation moves; A company reports its quarterly profit and sales; Two companies agree on a merger; Jobs, wages and unemployment figures |
| `TECHNOLOGY` | Technology, software and electronic devices; A company releases a new phone or computer; Artificial intelligence and software tools; A security flaw exposes the data of internet users; Engineers build faster computer chips and robots |
| `SCIENCE_ENVIRONMENT` | Science, nature and the environment; Researchers publish a scientific discovery; Climate change, storms and rising temperatures; Wildlife and the protection of natural habitats; A space telescope or probe studies a planet |
| `HEALTH` | Health, medicine and hospitals; Doctors test a new treatment in a clinical trial; An outbreak of an infectious disease and vaccination; Hospital waiting times and patient care; Advice on diet, sleep and mental health |
| `CULTURE_SPORT` | Culture, entertainment and sport; A team wins the final of a championship; A new film, series or album is released; An exhibition opens at an art museum; An athlete breaks a record at a tournament |

On the synthetic corpus the nearest area is right for 117 of 120 Stories, and
for at least 93% in every area. The
[corpus README](../../backend/recommendation/evaluation/corpus/README.md#interest-areas)
has the confusion table and the margins. On 176 real Stories, an earlier check
with one phrase for each area found 82%, so expect less on real news.

After changing a phrase or the model, record the vectors again from `backend/`.
Add `--check` to only compare them:

```bash
uv run --locked --group embeddings python -m recommendation.application.area_vectors
```

## Interest profile (#138)

**Implemented.** The profile is derived:
deleting it loses nothing, because the next request or sweep builds it again.

- It holds the chosen areas and at most 50 Story signals: one for each Story and
  kind, the strongest after ageing. An entry references a Story or an area,
  never a vector or a text. All signals share one half-life, so the time of the
  build never changes which ones are kept.
- `input_signature` covers `signals_since`, the areas and one digest for each
  other owner. A digest is computed in the database from the identity of every
  row that counts. Counts and latest times would not do: a late event can arrive
  while another expires. Editing a position does not change its digest.
- `profile_key` covers the builder version, the weights and the windows.
- "Not interested" and repeated exposure are not in the profile. Ranking reads
  them for each request.

| Step | What happens |
| --- | --- |
| Request | Compares the signature and the key. If either differs, or no profile exists, it builds one in memory and writes nothing. |
| Sweep, `recommendation.rebuild_profiles`, hourly | Rebuilds the profiles built longest ago first, at most 5,000 in 4 minutes. It stores entries only when they differ. |
| Reset | Deletes the profile. |
| Pause | The profile is neither read nor rebuilt, and is deleted after 30 days. |
| New notice not seen | As in a pause. A profile that nothing rebuilt for 30 days is deleted, because the reading events behind it have expired. |
| Account deletion | Deletes it in the same transaction. |

A rebuild reads the signals in one snapshot, without a lock. It then takes the
preference lock, checks the signature again and stores. A reset, a pause or an
undone signal that committed in between wins, and the rebuild stores nothing.

`recommendation.prune_expired`, also hourly, deletes those profiles and the
dismissals older than 90 days. The log of `interest_profile_sweep` carries
counts only. `overdue_count` is the number of active accounts whose profile is
missing or older than a day: above 0 for several hours, the sweep is not keeping
up or an account keeps failing. Requests stay correct in the meantime.

## Ranking (#135, #139)

1. Read the 300 most recent feed-eligible Stories, with vectors of the
   configured `model_key`. A Story without a vector stays, with no affinity.
2. Hide dismissed Stories and lower similar ones by a bounded amount.
3. Subtract the mean candidate vector when there are at least 30 candidates.
4. For each kind of signal, take the mean of the two highest similarities,
   weighted by the age of the evidence (30-day half-life). A Story is never
   compared with itself.
5. Score affinity cards with the model, or with the rule. A signal that is not
   close enough to the Story neither scores nor explains it (#160).
6. Demote a Story exposed in three or more feed sessions without a save,
   discussion or read over 30 seconds. Similar Stories are not affected.
7. Fill up to 12 affinity, 4 recent (48-hour half-life) and 4 exploration places in
   each block of 20, then apply the diversity limits.
8. Give each card one reason.

The input order never changes the result; exploration uses a seed for each
refresh. **With no signals the result is exactly Latest,** without reasons.
Dismissals alone hide Stories but do not make a page personalized.

`RECOMMENDATION_RANKER` chooses `model` (default) or `rule` (#140), and any other
value stops the server from starting. A missing or incompatible model file falls
back to the rule and is logged. `ranking_key` covers every parameter and the
weights.

### Ranking rule (#135)

**Implemented** in `recommendation/domain/ranking.py` as pure functions that
receive no account ID.

The score of an affinity card is the sum of its positive affinities, one for
each kind of signal, less the penalty for similar dismissed Stories. A kind that
does not match never cancels one that does, because a reader may have unrelated
interests.

| Parameter | Value |
| --- | --- |
| Weight of a save or a discussion joined | 1.0 |
| Weight of a read over 30 seconds or a source open | 0.7 |
| Weight of an open or a shorter read | 0.35 |
| Weight of a chosen area; it does not age | 0.8 |
| Lowest similarity to a chosen area, which must also be the area nearest to the Story | 0.10 |
| Lowest similarity to a saved, discussed or read Story | 0.15 |
| Largest penalty near a dismissed Story | 0.3 |
| Repeated exposure | From 3 sessions: no affinity or exploration place, and half the recency |
| Places in a block of 20 | `AARAE` four times |
| Cards of one nearest area in a block | At most 12 |
| Affinity cards for each interest in a block | At least 2, or `12 // interests` with more than 6 |

An *interest* is a chosen area, or the nearest area of a signal with a weight of
at least 0.7. Exploration takes Stories outside the chosen areas, from the half
that is farthest from every signal.

When two rules disagree, the area limit wins over the mix, and the mix wins over
the limit of two consecutive cards. Without an alternative, any Story is better
than a shorter page. The result counts the cards of each group and the places
another group had to fill, so the caller can log them. A card always carries the
reason of the group it came from: a recent Story that fills an affinity place
says `RECENT`.

**Close enough to be a reason (#160).** The two minimums apply to the highest
plain similarity, before weights and age: an old signal scores less, but what is
similar to it stays the same. When nothing passes, recent Stories take the
affinity places, so a reader of an area with little news gets a page close to
Latest instead of false reasons. The log counts those places in
`affinity_shortfall`.

Of the cards explained by the one area a reader chose, the share about that area,
over the eight areas:

| Stories | Cards | Before | With the minimum |
| --- | --- | --- | --- |
| Synthetic corpus | First 20 | 80 of 96 | 78 of 79 |
| Synthetic corpus | First 60 | 95 of 267 | 78 of 79 |
| 134 real Stories of 2026-12-26 | First 20 | 64 of 96 (0.67) | 59 of 73 (0.81) |
| 134 real Stories of 2026-12-26 | First 60 | 118 of 288 (0.41) | 76 of 104 (0.73) |

- The minimums were chosen on the corpus and on 176 older real Stories. The 134
  are new: they were ingested after the values were committed, and labelled from
  the titles before any similarity was computed. The target of 0.80 for the first
  20 cards was set before as well. It passed narrowly.
- One reviewer, Claude, wrote the labels, so they are one opinion about 134 Stories.
- **Areas differ.** Business had 4 of 12 right, because its phrases also attract
  board elections and product names. Health had 1 of 2, and only one of the 134
  Stories was about health. Better area phrases are separate work.
- The minimum for saved, discussed and read Stories was measured on the corpus
  only: 163 of 211 instead of 343 of 1,111 in the first 60 cards.

### Ranking model (#139)

**Implemented.** The model is the rule
with other weights for the kinds of signal: the mix, the limits, the penalty and
the demotion are the same code. It learned one number: **the affinity to read
Stories counts 0.91, against 1 for saved and discussed ones.** In the rule both
are 1. The weights of areas, long reads, source opens, dismissals and repeated
exposure have no evidence in the data. They are the rule's, listed under
`hand_set` in `recommendation/data/ranking_model.json`.

**The figures below were measured without the minimum of #160.** It does not
change the affinities the model learned from, so the weights stay.

**The model and the rule are tied.** On the held-out part, among articles of a
similar age, the difference is +0.001 (-0.001 to +0.003). On the corpus
personas every figure is equal to two decimals. The model ranks because of the
product decision, not because it is better.

**Data.** CI&T Deskdrop ([notice and licences](../licenses/deskdrop.md)): what
employees of one technology company did in 2016 and 2017 with articles shared by
colleagues. A bookmark, like or follow stands for a saved Story, a comment for a
discussion joined, and a view for a plain open, because its length is unknown.

**Method.** At each first interaction of a reader with an article, the command
rebuilds the 300 most recent articles that reader had not touched, and the
affinities of each one from earlier signals, with the code that serves readers.
A linear model learns to put the chosen article above 20 others of a similar
age. A choice that stayed a view teaches 0.35 of the others.

**Why recency is left out.** Deskdrop does not record what was on screen, and
half of the first reads happen within 14 hours of publication. A model that
scores recency fills the affinity places with the newest Stories: in a prototype
the precision of the calibration personas fell from 0.93 to 0.40. The 4 recent
places of each block already cover it.

**Held-out part.** First interactions from 2016-11-01 by 30% of the readers,
chosen by a hash. It was scored once, after the code, the weights and the
measures were committed: 802 situations of 145 readers in English, and
512 situations of 121 readers in Portuguese, which trained nothing. Intervals are
95%, resampling whole readers. *Similar age* is the chance that the chosen
article is above another one of about its age; 0.5 is chance. *In the first 10*
is among all candidates.

| Language | Order | Similar age | In the first 10 |
| --- | --- | --- | --- |
| English | Model | 0.693 (0.649 to 0.731) | 0.145 (0.116 to 0.179) |
| English | Rule | 0.692 (0.649 to 0.730) | 0.143 (0.115 to 0.179) |
| English | Recency only | 0.561 (0.529 to 0.599) | 0.908 (0.866 to 0.940) |
| English | Random | 0.494 (0.456 to 0.534) | 0.034 (0.021 to 0.049) |
| English | Model with recency | 0.653 (0.621 to 0.689) | 0.916 (0.880 to 0.946) |
| Portuguese | Model | 0.658 (0.602 to 0.712) | 0.178 (0.139 to 0.209) |
| Portuguese | Rule | 0.660 (0.604 to 0.714) | 0.178 (0.139 to 0.209) |
| Portuguese | Recency only | 0.623 (0.577 to 0.673) | 0.916 (0.872 to 0.950) |
| Portuguese | Random | 0.485 (0.434 to 0.537) | 0.033 (0.018 to 0.046) |
| Portuguese | Model with recency | 0.668 (0.614 to 0.722) | 0.924 (0.882 to 0.955) |

How to read it:

- Affinity says something real: model and rule are above chance and above
  recency among articles of a similar age.
- Among all candidates recency wins by far. That shows what was in front of
  readers at least as much as what they wanted, and the data cannot separate
  the two.
- The learned number depends on the setup: it is 1.07 when a view teaches as much
  as a save, and 0.60 without the control for age.
- An earlier check of the dataset looked at ages and event kinds of all rows,
  the held-out ones included. No order was scored on them.
- One company, one decade ago, mostly technology. Nothing here shows that Pulso
  readers are satisfied. The file `ranking_model_report.json` has every figure.

**Repeating the run.** Download and unpack the dataset outside the repository;
download the embedding model (`semantic.local_embeddings`). From `backend/`:

```bash
uv run --locked --group embeddings python -m recommendation.training.deskdrop_model \
  fit --data ~/deskdrop --cache ~/deskdrop-cache
```

The command refuses files with another SHA-256. On a development machine
(16 threads) it took 188 s to embed 2,166 English articles, once, and 7 s to
rebuild and fit 13,424 situations. The same vectors always give the same file;
weights are rounded to two decimals because vectors differ slightly between
machines. `report` instead of `fit` makes the comparison and refuses to replace
a published one: use it again only for a new model that is already committed,
and say that the held-out part was used before.

**When something changes.** Another embedding model, or another way to compute
affinities, makes the file unusable: the rule ranks until the command runs again.
A changed mix, limit or area phrase only needs the new `ranking_key` in the file.

## API and DTOs (#128, #131, #140)

| Endpoint | Input | Success | Issue |
| --- | --- | --- | --- |
| `GET /api/feed/for-you` | `cursor?`, `limit?` (20 default, 50 max) | 200 page | #140 |
| `GET /api/recommendation/preferences` | — | 200 preferences | #131 |
| `PATCH /api/recommendation/preferences` | Any of `state`, `areas` (replaces the set), `notice_version` | 200 preferences | #131 |
| `PUT /api/recommendation/dismissals/{story_id}` | Empty body | 200 dismissal; the first `dismissed_at` is kept | #131 |
| `DELETE /api/recommendation/dismissals/{story_id}` | — | 204, present or absent | #131 |
| `POST /api/recommendation/reset` | Empty body | 200 preferences | #131 |
| `POST /api/reading-events` | `{events: [...]}` | 200 one result for each event | #128 |

All require bearer authentication, use no trailing slash and answer with
`Cache-Control: private, no-store`. No GET writes a row or dispatches a task.

A For you page is `{ordering, personalized, results, next_cursor}` with
`ordering: "for_you_v1"`. A card is an unchanged StoryCard plus
`recommendation: {reason, area}`, or `null` when `personalized` is false.

| Reason | Given when |
| --- | --- |
| `INTEREST_AREA` | An affinity card whose strongest signal is a chosen area; the only reason with `area` |
| `SIMILAR_TO_SAVED`, `SIMILAR_TO_DISCUSSED`, `SIMILAR_TO_READ` | An affinity card, by its strongest kind of signal |
| `RECENT` | A card in a recent place |
| `EXPLORATION` | A card in an exploration place |

**Adding a reason or an area is a breaking change.** Installed apps reject
values they do not know, so a new one needs a new ordering name and a new
preferences contract. It is never added to `for_you_v1`.

A response never carries a score, vector, position value, Opinion text or the
Story that caused a reason.

`/api/feed` and `story_created_desc_v1` do not change: installed apps reject any
other ordering there.

### Serving (#140)

**Implemented.** The first page ranks and freezes the order. Later pages follow
it and never rank again.

- **One snapshot.** Each page is one `REPEATABLE READ, READ ONLY` transaction
  over the preference, the signals, the candidates and the cards. A page cannot
  mix two moments, and PostgreSQL refuses a write. News opens it with
  `factual_snapshot`, and its other reads join it.
- **Filling.** Each page checks eligibility again, passes over Stories that are
  unavailable, not `CURRENT` or dismissed since, and fills from the next IDs. A
  Story that was passed over does not come back in that chain. One that is still
  ahead does, if it recovers before its turn. When nothing that remains can be
  shown, `next_cursor` is null, so a chain does not end with an empty page.
- **What stays frozen.** New Stories, new signals, changed areas and another
  ranker take effect on the next refresh.
- **Dismissals.** All of the last 90 days hide their Story. The latest 50 also
  lower similar Stories.
- **Pause and notice** are checked on every page, before the cursor and before
  any signal is read.
- **Failure.** If ranking fails the answer is 5xx. Only a model that cannot be
  used falls back, to the rule.

Each refresh explores with a new random seed. With the same seed and snapshot the
response is byte-identical, also after every position value changes; a test
checks it.

### Cursor

The cursor is signed, bound to the account and page size, and expires after 24
hours. It holds the remaining IDs, one reason code for each and `ranking_key`.
The server keeps no copy. Following a chain never repeats a Story.

A cursor from before the last reset is invalid, because its order came from
deleted data. The cursor holds the `signals_since` that was read before the
signals, and every page requires the same value. The time of issue would not do:
a reset can commit between reading the signals and signing the cursor.

A reason code never changes its meaning without a new cursor version, because a
cursor may outlive a deployment.

**The cursor is not encrypted.** It shows readers their own order and reasons. A
deployment must not keep the query string of this endpoint in its access logs.
Django's development server logs whole request lines, so
`config.logging.ForYouQueryFilter` cuts it there (#142). Another server or a
proxy needs the same rule in its own configuration.

### Errors

| Status | Code | When |
| --- | --- | --- |
| 400 | `invalid_cursor` | Altered, expired, of another account or page size, or older than the last reset |
| 400 | `validation_error` | Unknown field, area, state or notice version; invalid event batch |
| 404 | `story_not_found` | Dismissing a Story that does not exist. An archived one is accepted |
| 409 | `notice_required` | The current notice was not seen |
| 409 | `personalization_paused` | The account is paused; outranks `notice_required` |
| 410 | `story_unavailable` | From the existing Story detail, when a card is opened after its Story was archived. For you pages skip such Stories |

Other errors follow the shared envelope (`not_authenticated`,
`request_too_large`, `rate_limited`, `server_error`). If ranking fails the
server answers 5xx and the app offers Latest. The order is never switched
silently.

## Database (#127, #128)

Status: the five Recommendation tables are **implemented** (#127); the Reading
rows are too (#128).

| Table | Owner | Kept |
| --- | --- | --- |
| `RecommendationPreference` | Recommendation | Until the account is deleted |
| `InterestSelection` | Recommendation | Until changed, reset or deleted with the account |
| `StoryDismissal` | Recommendation | 90 days |
| `InterestProfile`, `InterestProfileEntry` | Recommendation | Rebuilt at least daily; deleted after 30 days of pause or without a rebuild |
| `ReadingEvent` | Reading | 30 days |
| `FeedImpression` (new surface `FOR_YOU_FEED`) | Reading | 30 days |

Every account relation cascades. Story relations of private signals cascade
too, so they never block Story cleanup. No column can hold a position value, an
Opinion or Perspective reference, text, a URL or a vector; a test pins the exact
columns. Relations have no reverse accessor, so News and Accounts cannot reach
these rows through a Story or a user.

The database rejects:
- a pause time on an active preference, or a paused one without it;
- a notice version without the time it was seen, and the reverse;
- an unknown or repeated area, and a repeated dismissal;
- a profile entry without exactly one target: an `AREA` entry has an area and no
  evidence time, and a `SAVED`, `DISCUSSED` or `READ` entry has a Story and its
  evidence time;
- a base weight outside 0 (excluded) to 1.

## Retention and erasure

Beat runs `reading.prune_reading_events` and `reading.prune_feed_impressions`
every hour. Each run deletes at most 100,000 rows of its table, 1,000 for each
transaction, and the next run continues. The interval is an hour and not a day
because Beat counts it from its own start when its schedule file is lost: on a
host that restarts daily, a daily entry might never run. It also keeps an
expired row for at most about an hour. Both tasks need a running Beat and
worker. The operator command for impressions stays. Reads apply the same
limits, so an expired row stops counting even before the task deletes it.
`recommendation.prune_expired` and
`recommendation.rebuild_profiles` follow the same schedule (#138). Pruning is
not optional: the notice promises it. Deleting an account removes
all rows in the same transaction, and the preview shows their counts.

## Settings

| Setting | Planned default | Issue |
| --- | --- | --- |
| `RECOMMENDATION_NOTICE_VERSION` | 1 | #128 |
| `READING_EVENT_RETENTION_DAYS`, `READING_IMPRESSION_RETENTION_DAYS` | 30 days | #128 |
| `READING_PRUNE_INTERVAL_SECONDS` | 3600 | #128 |
| `RECOMMENDATION_DISMISSAL_RETENTION_DAYS` | 90 days | #131 |
| `RECOMMENDATION_PROFILE_RETENTION_DAYS` | 30 days, paused or not rebuilt | #138 |
| `RECOMMENDATION_SIGNAL_WINDOW_DAYS` | 90 days for saves and discussions | #138 |
| `RECOMMENDATION_MAINTENANCE_INTERVAL_SECONDS` | 3600 | #138 |
| `RECOMMENDATION_PROFILE_SWEEP_LIMIT` | 5000 | #138 |
| Candidates; frozen order | 300; 200 | #135, #140 |
| Mix for 20 cards and the other rule parameters | [Ranking rule](#ranking-rule-135); in code, not settings | #135 |
| Story signals in a profile | 50; in code, not a setting | #138 |
| `RECOMMENDATION_RANKER` | `model` | #140 |

Each issue adds its setting names and calibrated values here.

## Query budgets

Every endpoint uses a fixed number of SQL statements. A For you page uses the
same number for 1 and 50 cards, for the first page and separately for later
pages, and does not grow with the number of signals. As in Phase 5, each issue
records the measured count and tests a ceiling of measured + 2.

The controls (#131), counting the transaction itself: reading preferences takes
2 statements, changing all of them 7, dismissing 5, undoing 3 and reset 11.

A batch of reading events takes four reads (preference, Stories, Articles and
earlier events) and one insert, inside its own savepoint, for each new event.

The candidates take 6 statements including the transaction, and each other
signal interface takes 1, for 1 or 31 rows. Loading a profile takes 6 statements
when the stored one is current and 8 when it is built in memory (#138). Reading
300 candidates with their 384-value vectors took 28 ms on a development machine.

A For you page (#140), counting authentication and the transaction, for 1 and 30
cards and for few and many signals. The test pins the exact numbers:

| Page | Statements | Limit |
| --- | --- | --- |
| First, stored profile current | 23 | 25 |
| First, profile built in memory | 25 | 25 |
| Later | 12 | 15 |

With 300 candidates, 40 saves and 20 dismissals on a development machine, a
first page took 75 to 105 ms and a later one 20 to 40 ms. A page of Latest took 12
ms. A cursor with 200 IDs takes about 900 characters with IDs of today's size and
1,500 with 19-digit IDs; a test keeps it under 2,048.

Ranking 300 candidates against 50 signals and 20 dismissals took about 10 ms on
a development machine (#135). The limit is 50 ms.

## Operator runbook (#141)

**Implemented.** The commands parse arguments and print. The rules live in
`recommendation/application/integrity.py`, `inspection.py`, `profiles.py` and
`recommendation/evaluation/comparison.py`.

| Command | Purpose |
| --- | --- |
| `recommendation_integrity` | Audit profiles, retention and the ranking files; exits non-zero on errors |
| `recommendation_explain --user USERNAME [--show-content]` | Explain the order one account gets now |
| `recommendation_compare --persona NAME [--limit N] [--seed N]` | Latest, rule and model side by side on local Stories |
| `recommendation_rebuild (--user USERNAME / --all) [--apply]` | Rebuild stored profiles; a dry run by default |

No command shows a position, Opinion text, or when or for how long somebody read.

Errors of `recommendation_integrity`:

| Count | Meaning |
| --- | --- |
| `profile_entry_without_signal` | An entry outlived its bookmark, discussion, reading or chosen area |
| `profile_entry_past_its_window` | An entry rests on a signal older than its window, such as an expired event |
| `profile_entry_different_from_signal` | A profile claims to be current, and an entry is missing or has other values |
| `profile_of_account_paused_too_long` | A pause of over 30 days did not delete the profile |
| `profile_past_retention` | Nothing rebuilt the profile for 30 days and it still exists |
| `dismissal_past_retention`, `reading_event_past_retention`, `feed_impression_past_retention` | Pruning did not delete these rows |
| `unknown_area` | An area that is not one of the eight. The database refuses one, so a constraint is missing |
| `ranking_model_unusable` | The model is configured but the rule ranks instead |
| `area_vectors_missing` | No area vectors for the configured embedding model: chosen areas have no effect |

- **A day of grace.** An undone signal leaves the stored profile stale until the
  next sweep. That is normal and harmless, because a stale profile is never used.
  Its entries count as errors only when it was built over a day ago. Rows past
  their retention have the same grace. A profile that claims to be current is
  checked at once.
- `stale_profile` and `active_account_without_recent_profile` are informational.
  The second stays above 0 while Beat or the worker is not running.
- The profile of a paused account is only checked for its age, because nothing
  reads or rebuilds it.
- The audit reads 200 accounts for each snapshot and prints counts only.
- **`explain`** ranks as a request would, with a fixed seed, so exploration cards
  differ from what the reader saw. A paused account, or one that has not seen the
  notice, shows only its state: no signal is read. `--show-content` adds Story IDs,
  areas and reasons, which say what a person did. Treat that output as private.
- **`compare`** reads News tables only, so it runs on a database without accounts.
  The personas are fictional, and News must use the model their vectors were
  recorded with.
- **`rebuild`** does what the hourly sweep does. `superseded` means that the
  signals changed meanwhile; the next sweep tries again.

## Evaluation (#129, #135, #139)

| Source | Shows | Does not show |
| --- | --- | --- |
| Synthetic corpus of about 120 fictional Stories and 6 to 8 personas, split into calibration and held-out | Behaviour of the rules in CI, in all eight areas | Real preferences |
| CI&T Deskdrop, split by time and by reader; the held-out part is used once | Model, rule, recency and random on real past behaviour | Exposure, reading time, dismissals, or Pulso readers |
| Manual review of real public Stories (#142) | Visible defects | Satisfaction |

The synthetic corpus is **implemented** (#129) in
[`backend/recommendation/evaluation/corpus`](../../backend/recommendation/evaluation/corpus/README.md):
120 Stories, 15 for each area, of which 88 are ranked and 32 are older and only
serve as signals. Eight personas are split into four for calibration and four
held out. Its README holds the baseline figures of Latest, a random order and a
single mean vector. Stories a persona already signalled are left out before
scoring.

Average precision at 10 of the rule (#135):

| Personas | Latest | Random | Single mean | Affinity, raw | Affinity | Finished page |
| --- | --- | --- | --- | --- | --- | --- |
| Calibration | 0.20 | 0.24 | 0.63 | 0.90 | 0.93 | 0.61 |
| Held-out | 0.28 | 0.29 | 0.78 | 0.72 | 0.93 | 0.61 |

*Affinity* is the order before the mix and is what the single mean vector is
compared with. The finished page is lower because 8 of every 20 cards are recent
or exploration. *Raw* does not subtract the mean candidate; centring was better
on both splits. The corpus README has the figures of each persona, and says
which rule was chosen after looking at held-out personas.

These block a release: position independence, equal Story facts, the mix,
determinism, erasure, and no signals giving Latest. The comparison between
model and rule is published but does not block.

## Logging and privacy

Allowed: operation, outcome, duration, bounded counts, `ranking_key`,
`profile_key`, `areas_key`, `model_key`, whether a page is personalized, whether
the stored profile was used, the ranker used and the fallback reason. Forbidden: account, Story, Article, event and session IDs, areas,
reasons, scores and cursors.

**Open before real readers:** an interest in politics or health may be
sensitive personal data. The legal basis for collecting reading events by
default needs a legal review. As of #142 it was not done, and it blocks real
readers, not the milestone.

## Out of scope

Portuguese, search, notifications, following topics or sources, sharing data
between accounts, training on Pulso readers, and any change to Story facts, the
Pulse or Perspectives.

## Issue map

| Issue | Implements |
| --- | --- |
| #125 | This document, contracts, ADR-0019 to ADR-0021, UX boundary |
| #126 | Removal of the `news.adapters.local_embeddings` alias |
| #127 | Module, schema and import boundary |
| #128 | Reading events and automatic retention |
| #129 | Synthetic corpus and metrics |
| #130 | Mobile API boundary |
| #131 | Preferences, areas, dismissals and reset |
| #132 | Read-only signal interfaces |
| #133 | Area reference vectors |
| #134 | Notice, areas and personalization screens |
| #135 | Deterministic rule and fixed mix |
| #136 | For you and Latest modes |
| #137 | Reading events from the app |
| #138 | Stored profiles |
| #139 | Ranking model and published comparison |
| #140 | For you endpoint |
| #141 | Operator commands and integrity |
| #142 | Acceptance |
