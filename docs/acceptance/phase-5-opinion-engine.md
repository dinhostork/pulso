# Phase 5 acceptance: Opinion Engine

Backend baseline: `fce6fae` (merge of #97, the last feature of the phase), plus
the acceptance tests in this branch. The native run used a disposable
PostgreSQL/Redis stack, a real Celery worker and the real local embedding model,
with fictional accounts and texts. No production deployment, load-testing or
grouping-quality claim is made.

## Automated loop

`backend/tests/opinions/test_opinion_engine_loop.py` drives a corpus Story
(`kelden-four-day-week`, 45 participants) through authenticated HTTP, the
refresh task and the reads. It then edits, removes, restores, deletes and erases
Opinions. Each change is checked twice: at read time, before any refresh, and
after the refresh. `opinion_integrity` is clean at the end.

- The corpus Perspectives the engine forms get no counterpoint
  ([why](../architecture/opinion-engine.md#counterpoint-calibration)). The
  counterpoint and the tenth participant are therefore proved on a short second
  Story (`loop_scenario.py`), with vectors recorded from the real model.
- `engine-loop.json` in [the contract folder](../contracts/opinion-engine/README.md)
  is generated from those responses. The backend test compares it with the
  documented fixtures, and `engineLoop.test.tsx` renders it in the app.
- The Celery smoke test reads the Pulse and the members over the API after a
  separate worker has run the refresh.

## Invariant review

| Invariant | Evidence |
| --- | --- |
| The engine never writes Opinion text | The loop compares Opinions before and after refreshes; the refresh writes only derived tables and the discussion state. |
| Derived data is purged with the text | Deletion and account erasure in the loop; `membership_of_deleted_opinion` and `embedding_of_erased_opinion` are 0. |
| The Pulse equals a fresh count | The loop checks the distribution right after each write, before any refresh. |
| Marks are never used | The loop adds `Represents me` marks and refreshes: the Pulse figures and Perspectives do not change. |
| One account never sees another's viewer data | Cross-account test over the Pulse, Perspective and member routes; account switch on the device. |
| Engine logs carry no IDs, bodies or labels | Log capture tests; the 71 engine records of the native run were also searched, and contain only counts, keys, outcomes and durations. |

## Device matrix

Moto G17, Android 15, over Wi-Fi to a local API; controlled through adb. Build: a release APK of app
version 1.0.0 (Expo 57.0.25, React Native 0.86.3). It was built from a copy of
this branch with two differences: its own application ID, and plain HTTP
allowed, because release builds refuse HTTP and the local API has no TLS.
Moderation and inspection used the operator commands, never raw SQL.

| Step | Result |
| --- | --- |
| Three similar Opinions form a Perspective | Pass: with two, none was shown. The third was published on the phone, and the Perspective appeared with 3 Opinions and "Your Opinion is in this Perspective". |
| Percentages at the tenth participant | Pass: 9 participants showed counts and the explanatory note; the tenth brought 30, 60, 10 and 0 %. Percentages were hidden again when removals brought the count to 9. |
| Counterpoint in both directions | Pass: SUPPORT to OPPOSE and back. |
| Moderation removal hides a member at once | Pass: 4 Opinions became 3 and the text was gone before the refresh, under the "Updating" banner. |
| `perspective_changed` after a reshaping | Pass: an open three-member Perspective lost a member; the app showed "Perspective changed", and "Back to the Pulse" worked. |
| Largest font scale (2.0) | Pass: distribution, labels, counterpoint, links and the end of the member list were reachable and not cut off in the screens reviewed. |
| Network loss and recovery | Pass with the network cut for the app only: the earlier figures stayed, "Could not refresh the Pulse" appeared, and "Try refreshing again" loaded fresh data. Because packets were dropped silently, the message took 49 s (three 15 s attempts); the spinner was visible meanwhile. |
| Airplane mode | Pass: with airplane mode on and no Wi-Fi address, a refresh showed the error after 7 s over the earlier figures. With the network back, "Try refreshing again" loaded fresh data (HTTP 200). |
| Account switch clears the Pulse cache | Pass: the second account made its own Pulse request and saw no membership of the first. |
| TalkBack on the distribution, system label and counterpoint | Pass: TalkBack 17.2 spoke the four positions with counts and percentages as one item, the terms followed by "system label", and the counterpoint as a link with its position, terms, "system label" and size. A double tap opened it. The device operator confirmed the speech by ear; the text was also captured with TalkBack's speech display. |
| iOS | Not run; no iOS device or simulator was used. |

On the acceptance database `opinion_integrity`, which includes the Phase 4
checks, reported 0 for every check after the run.

## Measurements

Local development machine; indicative only.

| Measurement | Result |
| --- | --- |
| Refresh of a corpus Story (43–46 Opinions), all vectors computed | 134–174 ms |
| Same, vectors already stored | 18–19 ms |
| First refresh in a new worker, including the model load (2 Opinions) | 739 ms |
| Pulse queries: no generation / with Perspectives (ceiling) | 10 (12) / 18 (20) |
| Perspective queries (ceiling) | 16 (18) |
| Member page queries (ceiling) | 13 (15) |

Grouping figures are **synthetic** (4 Stories, 180 Opinions, 38 labelled
groups): pairwise precision 1.000, recall 0.166, singleton retention 1.000,
small-group recovery 1.000, minority retention 0.214. They say nothing about
real discussions.

## Known limitations

- Grouping, labels and the stop list are English only.
- The synthetic margins are thin and recall is low by choice: many Opinions
  that share a point stay outside a Perspective.
- Counterpoints were shown with short, closely worded texts; the corpus forms none.
- Refreshes of one Story are serialized. A very active Story is a watchpoint;
  it was not load tested.
- Going back from a counterpoint can show the cached Perspective until it is
  refreshed.
- iOS was not validated.

## Defects found

- [#118](https://github.com/dinhostork/pulso/issues/118), **fixed after the run**
  ([#120](https://github.com/dinhostork/pulso/pull/120)): a Perspective without
  label terms had a blank heading on the Pulse, also for screen readers. It did
  not occur in the native run; it was found in the code and reproduced in a test.
  The fix is covered by an automated test and was not run on the device.

## Quality gates

| Gate | Result |
| --- | --- |
| Backend suite on PostgreSQL | 2,013 passed; 10 deselected by default markers. |
| Ruff, migration drift, contract examples | Passed. |
| Mobile Jest | 558 passed. |
| ESLint, Prettier, TypeScript | Passed. |
| Real Celery / Redis smoke, Expo Doctor, web export route check | Not run locally; run by CI on the pull request. |
