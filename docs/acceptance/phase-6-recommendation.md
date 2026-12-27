# Phase 6 acceptance: Recommendation

Backend and app baseline: `9151083` (merge of #141, the last feature of the
phase), plus this branch, which adds the acceptance tests, shows For you in the
app and removes its flag. The reviews used a disposable PostgreSQL/Redis stack, a
real Celery worker and the real local embedding model, with fictional accounts. No
production deployment, load test or reader satisfaction claim is made.

## What the phase does and does not show

- **The trained model did not beat the rule.** On the held-out English part of
  Deskdrop, the article a reader chose was placed above another of a similar age
  with probability 0.693 by the model and 0.692 by the rule (0.5 is chance), with
  overlapping intervals. The model
  ranks because the product decision was to ship it; the rule is its fallback.
- **Neither figure shows that readers are satisfied.** Deskdrop is what employees
  of one company read in 2016 and 2017, and the synthetic corpus has invented
  readers. The review below is one reading of one day of news.

## Automated loop

`backend/tests/recommendation/test_recommendation_loop.py` takes two accounts
through authenticated HTTP over the 120 Stories of the synthetic corpus, with
recorded vectors of the pinned model, the real area vectors and the real ranking
model: notice, areas, reading events, a bookmark, an Opinion, the profile sweep,
For you, "Not interested" and Undo, exposure, pause, resume, reset and account
deletion. `recommendation_integrity` reports 0 everywhere at the end.

- `recommendation-loop.json` in [the contract folder](../contracts/recommendation/README.md)
  is generated from those responses. The backend test fails when they change, and
  `recommendationLoop.test.tsx` runs the same loop in the app.
- The Celery smoke test reads For you over the API after a separate worker built
  the profile.
- The loop test was checked with four deliberate faults: a Story ID in the log, a
  cursor in the log, a reset that keeps reading events and a reset that keeps
  counting older signals. Each one made it fail.

## Invariant review

Checked again on the merged code.

| Invariant | Evidence |
| --- | --- |
| A position never changes the order | The loop changes the reader's position three times; For you answers the same pages, before and after a new profile. |
| A Story reads the same for everyone | The loop compares every card of For you for two accounts with Latest; only `viewer` and `recommendation` differ. |
| No signals equals Latest | A reader who skipped the areas, and one who reset, get exactly the order of Latest with no reasons. |
| Reset erases | No area, dismissal, profile, reading event or For you impression is left. Saves and Opinions stay and no longer count. An older cursor is refused. |
| Account deletion erases | No row of the account is left in any table, and the other account keeps all of its own. |
| Logs carry no private data | The loop captures every record of the `pulso` loggers: no account, Story, area, score, cursor, username or Opinion text. |

## Manual review on real Stories

300 candidates from the five configured public feeds: 176 Stories from September
2026 and those ingested on 2026-12-26 (71 published within 48 hours, 90 within
seven days). `recommendation_compare` ranked them for the eight fictional
personas. Impressions, not measurements:

- **Interests are visible.** The reader of technology, the one of science and
  nature, and the one who only chose business and culture each got a first page
  that a person would recognise as theirs, while Latest was mostly war and
  politics for all of them.
- **Rule and model are almost the same.** The first 20 cards were identical for
  six of the eight personas. The two others kept 9 and 12 of 20 places, with small
  swaps; neither order looked better.
- **The mix does its work.** Recent and exploration cards broke every page with
  something outside the interests. The recent cards are nearly the same for everyone.
- The persona with three interests got cards for each of the three.
- The persona without signals got Latest.

Defects seen:

- **A chosen area can explain an unrelated Story** ([#160](https://github.com/dinhostork/pulso/issues/160)).
  The 12 affinity places are always filled. When there is little news about an
  area, distant Stories fill them and still say "Close to your interest in
  Health". Health was the worst: about 4 of 12 cards were about health. World
  politics, war and crime had 12 good matches of 12.
- Two reports of one event that News kept as separate Stories appear close to each
  other. This is Story grouping, followed in
  [#121](https://github.com/dinhostork/pulso/issues/121).
- Sponsored posts of one source are ranked like any other Story. News does not
  tell them apart.

Outside this phase: 1 of the 138 new Stories has no synthesis. The extractive
synthesizer refuses a title whose figure another article seems to dispute, and
both titles carry a year. The Story stays out of the feed, as designed.

## Device matrix

**No physical phone was used.** The project owner decided on 2026-12-26 to close
the phase without that run, which #142 had asked for. Everything below comes from
an Android 14 emulator, so it does not show speed, touch or speech on real
hardware.

Build: a release APK of a copy of this branch with these differences: its own
application ID, name and scheme, and plain HTTP allowed, because release builds
refuse HTTP and the local API has no TLS. Stored rows were read after the steps
that write.

| Step | Result on the emulator |
| --- | --- |
| First-use notice before any For you request | Pass, after the first fix below. |
| Choosing areas | Pass: reasons name the chosen area. |
| Skipping areas | Pass: the first cards were those of Latest. |
| Two accounts, different order | Pass: different first cards and reasons. |
| Reading events | Pass: leaving for the home screen and opening the sources each closed the reading time. |
| Save, "Not interested", Undo | Pass. |
| Opinion changes the reasons | Pass, after the first fix below: "Similar to Stories you discussed". |
| Latest and For you keep their own scroll place | Pass. |
| Pause and resume | Pass: reading a Story while paused stored nothing; the Feed showed Latest and a notice. |
| Reset | Pass: areas, reading events and For you impressions were gone; the save and the Opinions stayed; the order was that of Latest. |
| Airplane mode | Pass: the earlier cards stayed under "For you could not be refreshed", and "Try refreshing again" recovered. A start without network offered "Try again", which also recovered. |
| Account switch | Pass: the second account got its own notice and no signal of the first. |
| Largest font scale (2.0) | Pass: on the Feed, areas, Personalization and notice screens nothing was cut off and the last button was reachable. |
| TalkBack 14.2 | Pass, after the second fix below: a card is one item that starts with its reason; For you and Latest are tabs with their selected state; areas are check boxes with their state; "Undo" follows the dismissal text. Android sends two focus events for that text, so it is spoken twice. The speech was read from TalkBack's own log, not heard, and the focus was moved with keyboard shortcuts, not gestures. |
| iOS | Not run; no iOS device or simulator was used. |

On the acceptance database every error check of `recommendation_integrity`
reported 0. `active_account_without_recent_profile`, which is informational,
reported 9, because no scheduler was running to rebuild profiles.

## Measurements

Local development machine, 300 candidates, over HTTP to the development server;
indicative only. 40 requests each, one at a time.

| Request, 20 cards | Median | 95th percentile | SQL statements (ceiling) |
| --- | --- | --- | --- |
| For you, first page, profile built for the request | 104 ms | 120 ms | 25 (25) |
| For you, first page, stored profile | 92 ms | 110 ms | 23 (25) |
| For you, later page | 51 ms | 61 ms | 12 (15) |
| Latest | 45 ms | 52 ms | 10 |

The first page has no room left under its ceiling: a new signal needs a decision
about it. The cursor of this account had 766 characters (limit 4,096).

Average precision at 10 on the synthetic corpus, held-out personas: Latest 0.28,
random 0.29, single mean vector 0.78, affinity order 0.93 and finished page 0.61,
the same for the rule and the model. On Deskdrop, against articles of a similar
age: rule 0.692 (0.649 to 0.730) and model 0.693 (0.649 to 0.731). The
[design](../architecture/recommendation.md#evaluation-129-135-139) explains both.

## Known limitations

- **Blocker before real readers:** the legal basis for collecting reading events
  by default was not reviewed. An interest in politics or health may be sensitive
  personal data. This does not block the milestone.
- The For you cursor is signed, not encrypted. The development server no longer
  logs it, but any other server or proxy must be configured to leave out the query
  string of `/api/feed/for-you`.
- The path of some requests names a Story, such as
  `/api/recommendation/dismissals/{id}`, and servers log paths. The log does not
  name the account.
- The model and the area vectors work for English only. Portuguese is a later phase.
- The held-out parts of both datasets were used. A later model needs new data.
- Reading events are claims of the app and are lost if the system ends it before
  they are sent.
- Nothing was validated on a physical phone or on iOS.

## Defects found

- **The app closed when a screen was replaced after a write, fixed here.** On
  Android, "Continue" in the first-use notice and "Publish Opinion" could end the
  app with `ScreenStackFragment added into a non-stack container`
  (react-native-screens 4.26.2). The screen stopped preventing its removal and was
  replaced in the same frame. The write was already stored. The composer had the
  same code since Phase 4. The notice, areas, display name and composer screens
  now share `useDeparture()`, which waits one frame. With the fix, the notice was
  left four times, and seven Opinions were published, one edited, one deleted and
  one draft discarded, without a crash. Jest cannot reproduce the native error;
  the test checks the order of the two steps.
- **TalkBack lost its place after "Not interested", fixed here.** The focus fell on
  "Not interested" of the next card, so one more tap hid another Story. It now
  moves to the dismissal text.
- [#160](https://github.com/dinhostork/pulso/issues/160), **reduced after this
  record**: a chosen area could explain an unrelated Story. The
  [design](../architecture/recommendation.md#ranking-rule-135) has the figures
  before and after. The figures in this record are from before.

## Quality gates

| Gate | Result |
| --- | --- |
| Backend suite on PostgreSQL | 2,537 passed; `test_database.py` was run apart, because it fails under parallel workers. |
| Real Celery / Redis smoke | 7 passed. |
| Ruff, contract examples | Passed. |
| Mobile Jest | 702 passed. |
| ESLint, Prettier, TypeScript | Passed. |
| Expo Doctor, web export route check | Not run locally; run by CI on the pull request. |
