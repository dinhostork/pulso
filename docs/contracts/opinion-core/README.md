# Phase 4 contract fixtures

These examples are proposed wire contracts for #53 and its consumers, not live
data. All identifiers in these DTOs are decimal strings. Timestamps are
RFC 3339 UTC, cursor strings are opaque or null, and errors use the shared
private envelope. For endpoint and lifecycle rules, see the
[Opinion Core design](../../architecture/opinion-core.md).

| Data | Origin |
| --- | --- |
| Opinion ID, Story ID, state, body, declared position, revision and timestamps | Opinion row; author, body, position, revision and mark count are null in tombstones. |
| Author display name | Public projection of Accounts; never username or account ID. |
| Reply count | Published Reply rows grouped by Opinion. |
| Representation count | Mark rows grouped by Opinion; viewer expiry is computed against Opinion revision. |
| Viewer flags | Authenticated viewer versus author, mark row and existence of a viewer-owned report; private to response. |
| Reply body, identity, state, revision, timestamps | Visible Reply row and safe author projection. |
| Participation state | Viewer-owned Position/Opinion and Story availability. Computed Story availability, can-publish and blocked reason; the viewer may still read and delete their own participation when archived. For a removed Opinion its author alone sees the body and latest removal metadata. |
| Page cursor and ordering | Signed keyset cursor with scope; a fixed ascending or descending versioned ordering identifier. |
| Representation and report acknowledgement | Current viewer's mutation result, plus public count where applicable; no reporter identity. |
| Me | Existing private account fields plus nullable display name. |
| Errors | Shared stable code and detail; validation includes fields, throttling adds an HTTP header. |

Verification:

```sh
python3 docs/contracts/opinion-core/check.py
```


Reply responses use the same DTO as `reply-page.json`. For the authenticated
Reply author only, `viewer.client_request_id` contains their original request
UUID. It is absent for every other viewer. This private field allows exact
send reconciliation without guessing from identical reply text.
