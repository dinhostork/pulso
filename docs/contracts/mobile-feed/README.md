# Mobile Feed contract fixtures

These repository-owned JSON examples are normative wire-shape examples for
Phase 3. They contain no runtime fallback data. Backend serializers and mobile
decoders must validate against the same files.

| Fixture                            | Coverage                                                            |
| ---------------------------------- | ------------------------------------------------------------------- |
| `feed-current.json`                | CURRENT, multi-source page and ordering                             |
| `story-current-single-source.json` | CURRENT, one source, missing optional values                        |
| `story-current-viewers.json`       | Equal factual payload for two users; only bookmark metadata differs |
| `story-updating.json`              | stale/failed fallback as UPDATING                                   |
| `story-preparing.json`             | ACTIVE with no usable generation                                    |
| `sources-page.json`                | Current-member source page, including one withheld (`null`) link   |
| `story-unavailable.json`           | 410 unavailable error                                               |
| `errors.json`                      | Product error/status shapes                                         |
| `bookmark.json`                    | Idempotent bookmark result and unavailable saved tombstone          |
| `feed-impressions.json`            | Proposed batch shape and per-event results                          |
| `reading-loop.json`                | Backend output for a recorded-corpus Story: detail, card, sources and an UPDATING detail citing an Article that left it (#52) |

`reading-loop.json` is generated, not hand-written: the backend suite
`tests/reading/test_reading_loop.py` serializes a Story built from the recorded
corpus through the real HTTP views, renumbers database IDs per kind and pins
`created_at`/`synthesized_at`, then fails if the file differs. After an
intended contract change, regenerate it with
`PULSO_WRITE_READING_LOOP_FIXTURE=1 uv run --locked pytest tests/reading/test_reading_loop.py`
from `backend/`.

The For you feed of Phase 6 reuses the StoryCard and has its own fixtures in
[`../recommendation/`](../recommendation/README.md). These files do not change.

IDs are decimal strings deliberately, including values beyond JavaScript's
safe integer range. Dates are UTC ISO-8601 strings. Fixtures may be copied into
consumer tests, but production mobile code must never display them after an API
failure.
