# Phase 6 contract fixtures

These examples are the wire contracts of Recommendation (#125). They are not
live data; every Story is fictional. Identifiers are decimal strings,
timestamps are RFC 3339 UTC, cursors are opaque or null, and errors use the
shared private envelope. A card is the Phase 3
[StoryCard](../../architecture/mobile-feed.md#storycard) unchanged, plus
`recommendation`. For the rules behind each field, see the
[Recommendation design](../../architecture/recommendation.md).

| File | Shows | Served by | Read by |
| --- | --- | --- | --- |
| `for-you.json` | First page with signals, one card for each reason. A short excerpt: it does not show the 12/4/4 mix | #140 | #130, #136 |
| `for-you-viewer-b.json` | Another account: shared Stories have equal facts, in another order and with other reasons | #140 | #130, #136 |
| `for-you-no-signals.json` | No signals: Latest order, `personalized` false and `recommendation` null | #140 | #130, #136 |
| `for-you-last-page.json` | The end of the chain started by `for-you.json`; `next_cursor` null | #140 | #130, #136 |
| `preferences.json` | A `PATCH` request that sets areas and acknowledges the notice, with its response | #131 | #130, #134 |
| `preferences-default.json` | `GET` for an account that never chose anything and has not seen the notice | #131 | #130, #134 |
| `preferences-paused.json` | `GET` while paused; the chosen areas are kept | #131 | #130, #134 |
| `dismissal.json` | `PUT` response of "Not interested" | #131 | #130, #136 |
| `reading-events.json` | A batch with the three kinds of event and one result for each | #128 | #130, #137 |
| `errors.json` | Product errors with their status | #128, #131, #140 | #130 |

| Data | Origin |
| --- | --- |
| Card facts and `viewer` | The News batch read and the Reading bookmark lookup, as in `/api/feed` |
| `personalized` | Whether the frozen order used at least one signal of the reader |
| `recommendation.reason` | The slot of the card and its strongest signal, when the order was frozen |
| `recommendation.area` | An area the reader chose, only with `INTEREST_AREA`; otherwise null. It is not a label of the Story |
| `areas`, `available_areas` | The reader's `InterestSelection` rows and the fixed list, both in the fixed order |
| `notice_version`, `notice_seen` | The current notice, and whether this account acknowledged that version |

No fixture has a score, vector, position value or Opinion text, and the check
rejects them.

Verification (also run by `backend/tests/test_contract_examples.py`):

```sh
python3 docs/contracts/recommendation/check.py
```
