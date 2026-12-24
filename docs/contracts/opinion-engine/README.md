# Phase 5 contract fixtures

These examples are the wire contracts of the Opinion Engine (#85), served by
#87 and #98 and read by #89, #93 and #99. Except for
`engine-loop.json`, they are not live data. Identifiers are decimal strings,
timestamps are RFC 3339 UTC, cursors are opaque or null, and errors use the
shared private envelope. Embedded Opinions use the Phase 4 Opinion DTO
unchanged (see [Opinion Core contracts](../opinion-core/README.md)). For the
rules behind each field, see the [Opinion Engine design](../../architecture/opinion-engine.md).

| File | Shows |
| --- | --- |
| `pulse.json` | 23 participants, percentages shown, three Perspectives, two with counterpoints, viewer A in Perspective 301 |
| `pulse-viewer-b.json` | The same Pulse for another account; only `viewer` blocks differ |
| `pulse-small.json` | 7 participants: counts only, `percent` null, one Perspective |
| `pulse-updating.json` | A Story whose discussion is being refreshed: the previous generation is served as `UPDATING` |
| `pulse-empty.json` | No participants and no generation |
| `perspective.json` | Perspective detail with representatives and a mutual counterpoint, listed once |
| `perspective-viewer-b.json` | The same Perspective for another account |
| `perspective-members.json` | A member page ordered by similarity to the group |
| `engine-loop.json` | Generated, unlike the others: responses of the real services for a synthetic corpus Story and for a short discussion with a mutual counterpoint (`test_opinion_engine_loop.py`, #100). IDs are renumbered and times pinned |
| `errors.json` | `perspective_not_found`, `perspective_changed`, `generation_changed` |

| Data | Origin |
| --- | --- |
| `participant_count`, `distribution[].count` | `ACTIVE` Position rows of the Story grouped by value, counted per request |
| `distribution[].percent` | Largest-remainder integers that sum to 100; `null` below 10 participants |
| `perspectives.state`, `generated_at` | `DiscussionState.refresh_state` and the current `DiscussionGeneration` |
| Perspective `id` | `PerspectiveLineage` ID: stable across generations while the group keeps at least half its members (Jaccard ≥ 0.5) |
| `label_terms`, `label_kind` | System key terms of the Perspective; never written by a person and never a quotation |
| `member_count`, `unassigned_count` | Live counts of eligible memberships: Opinion `PUBLISHED` and membership revision equal to the Opinion revision |
| `representative(s)` | Members ranked by semantic centrality when the generation was built; never by marks, replies or recency. One that is no longer eligible is left out, not replaced, so there can be fewer than 3 or none |
| `counterpoint`, `counterpoint_of` | `PerspectiveRelation(kind=COUNTERPOINT)` of the current generation, outgoing and incoming; both ends visible. `counterpoint_of` leaves out the Perspective already in `counterpoint` |
| `viewer` | The viewer's own Position and Perspective membership; private to the response |

For each position, the listed member counts plus `unassigned_count` equal the
position's participant count whenever `more_count` is 0.

Verification (also run by `backend/tests/test_contract_examples.py`):

```sh
python3 docs/contracts/opinion-engine/check.py
```
